"""
Pytest fixtures and configuration for MetricAI tests.

Provides reusable fixtures for testing API endpoints, services, and workers.
"""

import asyncio
import os
from typing import Generator, AsyncGenerator
from datetime import datetime, date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from api.main import app
from api.database import Base, get_db
from api.models import User, Organization, UserOrganization, Product, Prompt, Competitor
from api.auth.password import pwd_context
from api.auth.jwt_handler import jwt_handler
from shared.config import settings

# Use in-memory SQLite for tests
TEST_DATABASE_URL = "sqlite:///:memory:"


@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="function")
def db_engine():
    """Create a test database engine."""
    engine = create_engine(
        TEST_DATABASE_URL,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture(scope="function")
def db_session(db_engine) -> Generator[Session, None, None]:
    """Create a test database session."""
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="function")
def client(db_session) -> Generator[TestClient, None, None]:
    """Create a test client with database override."""
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def test_organization(db_session) -> Organization:
    """Create a test organization."""
    org = Organization(
        name="Test Organization",
        plan="trial",
        is_active=True,
        settings={"notifications_enabled": True}
    )
    db_session.add(org)
    db_session.commit()
    db_session.refresh(org)
    return org


@pytest.fixture
def test_user(db_session, test_organization) -> User:
    """Create a test user."""
    user = User(
        email="test@example.com",
        hashed_password=pwd_context.hash("testpassword123"),
        full_name="Test User",
        is_active=True,
        is_superuser=False
    )
    db_session.add(user)
    db_session.flush()

    # Link user to organization
    user_org = UserOrganization(
        user_id=user.id,
        organization_id=test_organization.id,
        role="admin",
        is_active=True
    )
    db_session.add(user_org)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def test_user_token(test_user, test_organization) -> str:
    """Create a JWT token for test user."""
    token_pair = jwt_handler.create_token_pair(
        user_id=test_user.id,
        email=test_user.email,
        organization_id=test_organization.id
    )
    return token_pair.access_token


@pytest.fixture
def auth_headers(test_user_token) -> dict:
    """Create authorization headers with JWT token."""
    return {"Authorization": f"Bearer {test_user_token}"}


@pytest.fixture
def test_product(db_session, test_organization, test_user) -> Product:
    """Create a test product."""
    product = Product(
        organization_id=test_organization.id,
        name="Test Product",
        description="A test product for testing",
        website_url="https://example.com",
        is_active=True,
        settings={"tracking_enabled": True},
        created_by=test_user.id
    )
    db_session.add(product)
    db_session.commit()
    db_session.refresh(product)
    return product


@pytest.fixture
def test_competitor(db_session, test_organization) -> Competitor:
    """Create a test competitor."""
    competitor = Competitor(
        organization_id=test_organization.id,
        name="Test Competitor",
        website_url="https://competitor.com",
        is_active=True
    )
    db_session.add(competitor)
    db_session.commit()
    db_session.refresh(competitor)
    return competitor


@pytest.fixture
def test_prompt(db_session, test_product, test_user) -> Prompt:
    """Create a test prompt."""
    prompt = Prompt(
        product_id=test_product.id,
        name="Test Prompt",
        template="What are the features of {product_name}?",
        category="features",
        is_active=True,
        priority=5,
        created_by=test_user.id
    )
    db_session.add(prompt)
    db_session.commit()
    db_session.refresh(prompt)
    return prompt


@pytest.fixture
def mock_ai_response():
    """Mock AI service response."""
    return {
        "content": "Test AI response content",
        "model": "test-model",
        "tokens": 100,
        "cached": False
    }


@pytest.fixture
def mock_openai_service(monkeypatch, mock_ai_response):
    """Mock OpenAI service."""
    async def mock_generate(*args, **kwargs):
        return mock_ai_response

    from api.services.ai import openai_service
    monkeypatch.setattr(openai_service.OpenAIService, "generate_response", mock_generate)


@pytest.fixture
def mock_cache_service(monkeypatch):
    """Mock cache service for testing."""
    cache_data = {}

    async def mock_get(key):
        return cache_data.get(key)

    async def mock_set(key, value, ttl=None):
        cache_data[key] = value

    async def mock_delete(key):
        cache_data.pop(key, None)

    from api.core import cache
    monkeypatch.setattr(cache.CacheService, "get", mock_get)
    monkeypatch.setattr(cache.CacheService, "set", mock_set)
    monkeypatch.setattr(cache.CacheService, "delete", mock_delete)


# Test data factories

def create_test_user_data(email="test@example.com", **kwargs):
    """Create test user data."""
    return {
        "email": email,
        "password": "TestPassword123!",
        "full_name": "Test User",
        "organization_name": "Test Org",
        **kwargs
    }


def create_test_product_data(name="Test Product", **kwargs):
    """Create test product data."""
    return {
        "name": name,
        "description": "Test product description",
        "website_url": "https://example.com",
        "is_active": True,
        **kwargs
    }


def create_test_prompt_data(template="What is {product_name}?", **kwargs):
    """Create test prompt data."""
    return {
        "name": "Test Prompt",
        "template": template,
        "category": "general",
        "is_active": True,
        "priority": 5,
        **kwargs
    }


# Export test data factories
__all__ = [
    "client",
    "db_session",
    "test_user",
    "test_user_token",
    "auth_headers",
    "test_organization",
    "test_product",
    "test_competitor",
    "test_prompt",
    "mock_ai_response",
    "mock_openai_service",
    "mock_cache_service",
    "create_test_user_data",
    "create_test_product_data",
    "create_test_prompt_data",
]
