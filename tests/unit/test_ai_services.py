"""
Unit tests for AI services.

Tests the AI service layer including OpenAI, Claude, Gemini, Perplexity, and Orchestrator.
"""

import pytest
from unittest.mock import Mock, patch, AsyncMock
from datetime import datetime

from api.services.ai.base import BaseAIService, AIResponse, AIProvider
from api.services.ai.openai_service import OpenAIService
from api.services.ai.claude_service import ClaudeService
from api.services.ai.gemini_service import GeminiService
from api.services.ai.perplexity_service import PerplexityService
from api.services.ai.orchestrator import AIOrchestrator, ExecutionStrategy


pytestmark = pytest.mark.unit


class TestAIResponse:
    """Test AIResponse dataclass."""

    def test_ai_response_creation(self):
        """Test creating an AI response."""
        response = AIResponse(
            content="Test content",
            provider=AIProvider.OPENAI,
            model="gpt-4",
            tokens_used=100,
            cached=False,
            metadata={"test": "data"}
        )

        assert response.content == "Test content"
        assert response.provider == AIProvider.OPENAI
        assert response.model == "gpt-4"
        assert response.tokens_used == 100
        assert not response.cached
        assert response.metadata == {"test": "data"}


class TestOpenAIService:
    """Test OpenAI service."""

    @pytest.fixture
    def openai_service(self):
        """Create OpenAI service instance."""
        return OpenAIService()

    @pytest.mark.asyncio
    async def test_generate_response_success(self, openai_service, monkeypatch):
        """Test successful response generation."""
        mock_response = Mock()
        mock_response.choices = [Mock(message=Mock(content="Test response"))]
        mock_response.model = "gpt-4o"
        mock_response.usage = Mock(total_tokens=50)

        mock_client = AsyncMock()
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)

        monkeypatch.setattr(openai_service, "client", mock_client)

        response = await openai_service.generate_response("Test prompt", use_cache=False)

        assert response.content == "Test response"
        assert response.provider == AIProvider.OPENAI
        assert response.model == "gpt-4o"
        assert response.tokens_used == 50
        assert not response.cached

    @pytest.mark.asyncio
    async def test_generate_response_with_cache(self, openai_service, monkeypatch):
        """Test response generation with caching."""
        # Mock cache to return cached response
        cached_response = AIResponse(
            content="Cached response",
            provider=AIProvider.OPENAI,
            model="gpt-4o",
            tokens_used=0,
            cached=True
        )

        async def mock_get_cache(key):
            return cached_response

        monkeypatch.setattr(openai_service.cache, "get", mock_get_cache)

        response = await openai_service.generate_response("Test prompt", use_cache=True)

        assert response.content == "Cached response"
        assert response.cached

    @pytest.mark.asyncio
    async def test_count_tokens(self, openai_service):
        """Test token counting."""
        text = "Hello, how are you?"
        count = openai_service.count_tokens(text)

        assert isinstance(count, int)
        assert count > 0

    @pytest.mark.asyncio
    async def test_analyze_for_brands(self, openai_service, monkeypatch):
        """Test brand analysis."""
        mock_response = Mock()
        mock_response.choices = [Mock(message=Mock(content="Brand analysis result"))]
        mock_response.model = "gpt-4o"
        mock_response.usage = Mock(total_tokens=100)

        mock_client = AsyncMock()
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)

        monkeypatch.setattr(openai_service, "client", mock_client)

        response = await openai_service.analyze_for_brands(
            "Test prompt",
            "TestBrand is a product"
        )

        assert response.content == "Brand analysis result"
        assert mock_client.chat.completions.create.called


class TestClaudeService:
    """Test Claude service."""

    @pytest.fixture
    def claude_service(self):
        """Create Claude service instance."""
        return ClaudeService()

    @pytest.mark.asyncio
    async def test_generate_response_success(self, claude_service, monkeypatch):
        """Test successful response generation."""
        mock_response = Mock()
        mock_response.content = [Mock(text="Claude response")]
        mock_response.model = "claude-sonnet-4"
        mock_response.usage = Mock(input_tokens=20, output_tokens=30)

        mock_client = AsyncMock()
        mock_client.messages.create = AsyncMock(return_value=mock_response)

        monkeypatch.setattr(claude_service, "client", mock_client)

        response = await claude_service.generate_response("Test prompt", use_cache=False)

        assert response.content == "Claude response"
        assert response.provider == AIProvider.ANTHROPIC
        assert response.model == "claude-sonnet-4"
        assert response.tokens_used == 50  # 20 + 30


class TestGeminiService:
    """Test Gemini service."""

    @pytest.fixture
    def gemini_service(self):
        """Create Gemini service instance."""
        return GeminiService()

    @pytest.mark.asyncio
    async def test_generate_response_success(self, gemini_service, monkeypatch):
        """Test successful response generation."""
        mock_response = Mock()
        mock_response.text = "Gemini response"

        mock_model = AsyncMock()
        mock_model.generate_content_async = AsyncMock(return_value=mock_response)

        monkeypatch.setattr(gemini_service, "model", mock_model)

        response = await gemini_service.generate_response("Test prompt", use_cache=False)

        assert response.content == "Gemini response"
        assert response.provider == AIProvider.GOOGLE


class TestPerplexityService:
    """Test Perplexity service."""

    @pytest.fixture
    def perplexity_service(self):
        """Create Perplexity service instance."""
        return PerplexityService()

    @pytest.mark.asyncio
    async def test_search_for_brands(self, perplexity_service, monkeypatch):
        """Test web search for brands."""
        mock_response = Mock()
        mock_response.choices = [Mock(message=Mock(content="Search results with brands"))]
        mock_response.model = "pplx-7b-online"
        mock_response.usage = Mock(total_tokens=150)

        mock_client = AsyncMock()
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)

        monkeypatch.setattr(perplexity_service, "client", mock_client)

        response = await perplexity_service.search_for_brands(
            "Best project management tools",
            ["Brand1", "Brand2"],
            ["Competitor1"]
        )

        assert response.content == "Search results with brands"
        assert response.provider == AIProvider.PERPLEXITY
        assert mock_client.chat.completions.create.called

    @pytest.mark.asyncio
    async def test_multi_query_research(self, perplexity_service, monkeypatch):
        """Test multi-query research."""
        mock_response = Mock()
        mock_response.choices = [Mock(message=Mock(content="Research result"))]
        mock_response.model = "pplx-7b-online"
        mock_response.usage = Mock(total_tokens=100)

        mock_client = AsyncMock()
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)

        monkeypatch.setattr(perplexity_service, "client", mock_client)

        queries = ["Query 1", "Query 2"]
        results = await perplexity_service.multi_query_research(queries)

        assert len(results) == 2
        assert all(r.content == "Research result" for r in results)


class TestAIOrchestrator:
    """Test AI Orchestrator."""

    @pytest.fixture
    def orchestrator(self):
        """Create orchestrator instance."""
        return AIOrchestrator()

    @pytest.mark.asyncio
    async def test_execute_on_all_platforms_parallel(self, orchestrator, monkeypatch):
        """Test parallel execution on all platforms."""
        # Mock all services to return responses
        mock_response = AIResponse(
            content="Test response",
            provider=AIProvider.OPENAI,
            model="test-model",
            tokens_used=50,
            cached=False
        )

        async def mock_generate(*args, **kwargs):
            return mock_response

        for service_name in ["openai", "claude", "gemini", "perplexity"]:
            service = getattr(orchestrator, f"{service_name}_service")
            monkeypatch.setattr(service, "generate_response", mock_generate)

        results = await orchestrator.execute_on_all_platforms(
            "Test prompt",
            strategy=ExecutionStrategy.PARALLEL
        )

        assert len(results) == 4
        assert all(r["status"] == "success" for r in results)
        assert all(r["response"].content == "Test response" for r in results)

    @pytest.mark.asyncio
    async def test_execute_fastest_strategy(self, orchestrator, monkeypatch):
        """Test fastest execution strategy."""
        mock_response = AIResponse(
            content="Fastest response",
            provider=AIProvider.OPENAI,
            model="test-model",
            tokens_used=50,
            cached=False
        )

        async def mock_generate(*args, **kwargs):
            return mock_response

        monkeypatch.setattr(orchestrator.openai_service, "generate_response", mock_generate)

        results = await orchestrator.execute_on_all_platforms(
            "Test prompt",
            strategy=ExecutionStrategy.FASTEST,
            platforms=[AIProvider.OPENAI]
        )

        assert results["provider"] == AIProvider.OPENAI
        assert results["response"].content == "Fastest response"

    @pytest.mark.asyncio
    async def test_analyze_brand_visibility(self, orchestrator, monkeypatch):
        """Test brand visibility analysis."""
        mock_response = AIResponse(
            content="Brand visibility analysis with TestBrand mentioned",
            provider=AIProvider.OPENAI,
            model="test-model",
            tokens_used=100,
            cached=False
        )

        async def mock_generate(*args, **kwargs):
            return mock_response

        for service_name in ["openai", "claude", "gemini", "perplexity"]:
            service = getattr(orchestrator, f"{service_name}_service")
            monkeypatch.setattr(service, "generate_response", mock_generate)

        results = await orchestrator.analyze_brand_visibility(
            "What are the best tools?",
            ["TestBrand"],
            ["Competitor"]
        )

        assert len(results) == 4
        assert all(r["status"] == "success" for r in results)

    @pytest.mark.asyncio
    async def test_get_service_health(self, orchestrator):
        """Test service health check."""
        health = await orchestrator.get_service_health()

        assert "openai" in health
        assert "claude" in health
        assert "gemini" in health
        assert "perplexity" in health
        assert all(isinstance(status, bool) for status in health.values())

    @pytest.mark.asyncio
    async def test_failover_strategy(self, orchestrator, monkeypatch):
        """Test failover execution strategy."""
        # First service fails, second succeeds
        call_count = 0

        async def mock_generate(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise Exception("Service failed")
            return AIResponse(
                content="Failover response",
                provider=AIProvider.ANTHROPIC,
                model="test-model",
                tokens_used=50,
                cached=False
            )

        for service_name in ["openai", "claude"]:
            service = getattr(orchestrator, f"{service_name}_service")
            monkeypatch.setattr(service, "generate_response", mock_generate)

        result = await orchestrator.execute_on_all_platforms(
            "Test prompt",
            strategy=ExecutionStrategy.FAILOVER,
            platforms=[AIProvider.OPENAI, AIProvider.ANTHROPIC]
        )

        assert result["provider"] == AIProvider.ANTHROPIC
        assert result["response"].content == "Failover response"

    @pytest.mark.asyncio
    async def test_metrics_collection(self, orchestrator, monkeypatch):
        """Test metrics collection."""
        mock_response = AIResponse(
            content="Test response",
            provider=AIProvider.OPENAI,
            model="test-model",
            tokens_used=50,
            cached=False
        )

        async def mock_generate(*args, **kwargs):
            return mock_response

        monkeypatch.setattr(orchestrator.openai_service, "generate_response", mock_generate)

        # Execute multiple requests
        for _ in range(5):
            await orchestrator.execute_on_all_platforms(
                "Test prompt",
                platforms=[AIProvider.OPENAI]
            )

        metrics = orchestrator.get_metrics()

        assert "openai" in metrics
        assert metrics["openai"]["total_requests"] == 5
        assert metrics["openai"]["success_count"] == 5
        assert metrics["openai"]["success_rate"] == 100.0
