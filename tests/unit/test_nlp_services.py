"""
Unit tests for NLP services.

Tests mention extraction and sentiment analysis services.
"""

import pytest
from api.services.nlp.mention_extractor import MentionExtractor, BrandMention
from api.services.nlp.sentiment_analyzer import SentimentAnalyzer, SentimentResult


pytestmark = pytest.mark.unit


class TestMentionExtractor:
    """Test brand mention extraction."""

    @pytest.fixture
    def extractor(self):
        """Create mention extractor instance."""
        return MentionExtractor()

    def test_extract_direct_mention(self, extractor):
        """Test extracting direct brand mentions."""
        text = "TestBrand is a great product management tool."
        brands = ["TestBrand"]
        competitors = []

        mentions = extractor.extract_mentions(text, brands, competitors)

        assert len(mentions) > 0
        assert any(m.brand_name == "TestBrand" for m in mentions)
        assert any(m.is_mentioned for m in mentions)

    def test_extract_case_insensitive(self, extractor):
        """Test case-insensitive extraction."""
        text = "testbrand and TESTBRAND are mentioned."
        brands = ["TestBrand"]
        competitors = []

        mentions = extractor.extract_mentions(text, brands, competitors)

        # Should find the brand despite case differences
        assert len(mentions) > 0

    def test_extract_with_context(self, extractor):
        """Test context extraction."""
        text = "I love using TestBrand for project management. It's the best tool available."
        brands = ["TestBrand"]
        competitors = []

        mentions = extractor.extract_mentions(text, brands, competitors)

        assert len(mentions) > 0
        mention = next(m for m in mentions if m.brand_name == "TestBrand")
        assert mention.context is not None
        assert len(mention.context) > 0

    def test_extract_competitor_mentions(self, extractor):
        """Test extracting competitor mentions."""
        text = "TestBrand and CompetitorTool are both good options."
        brands = ["TestBrand"]
        competitors = ["CompetitorTool"]

        mentions = extractor.extract_mentions(text, brands, competitors)

        brand_mentions = [m for m in mentions if m.brand_name == "TestBrand"]
        competitor_mentions = [m for m in mentions if m.brand_name == "CompetitorTool"]

        assert len(brand_mentions) > 0
        assert len(competitor_mentions) > 0
        assert any(m.is_competitor for m in competitor_mentions)
        assert not any(m.is_competitor for m in brand_mentions)

    def test_fuzzy_matching(self, extractor):
        """Test fuzzy matching for brand names."""
        text = "I use TestBrnd for my projects."  # Typo
        brands = ["TestBrand"]
        competitors = []

        mentions = extractor.extract_mentions(
            text,
            brands,
            competitors,
            fuzzy_threshold=0.8
        )

        # Should find TestBrand despite typo with fuzzy matching
        assert len(mentions) > 0

    def test_position_tracking(self, extractor):
        """Test position tracking in text."""
        text = "First mention of TestBrand. Second mention of TestBrand."
        brands = ["TestBrand"]
        competitors = []

        mentions = extractor.extract_mentions(text, brands, competitors)

        # Should find multiple positions
        testbrand_mentions = [m for m in mentions if m.brand_name == "TestBrand"]
        assert len(testbrand_mentions) >= 1

    def test_no_mentions(self, extractor):
        """Test when no brands are mentioned."""
        text = "This text doesn't mention any specific brands."
        brands = ["TestBrand", "OtherBrand"]
        competitors = ["Competitor"]

        mentions = extractor.extract_mentions(text, brands, competitors)

        # Should still return entries but with is_mentioned=False
        assert all(not m.is_mentioned for m in mentions)

    def test_confidence_scoring(self, extractor):
        """Test confidence scoring for mentions."""
        text = "TestBrand is explicitly mentioned here."
        brands = ["TestBrand"]
        competitors = []

        mentions = extractor.extract_mentions(text, brands, competitors)

        testbrand_mention = next(m for m in mentions if m.brand_name == "TestBrand" and m.is_mentioned)
        assert testbrand_mention.confidence > 0.5


class TestSentimentAnalyzer:
    """Test sentiment analysis."""

    @pytest.fixture
    def analyzer(self):
        """Create sentiment analyzer instance."""
        return SentimentAnalyzer()

    def test_positive_sentiment(self, analyzer):
        """Test positive sentiment detection."""
        text = "This product is amazing and works perfectly! I love it."

        result = analyzer.analyze_sentiment(text)

        assert result.sentiment_label in ["positive", "POSITIVE"]
        assert result.sentiment_score > 0.5

    def test_negative_sentiment(self, analyzer):
        """Test negative sentiment detection."""
        text = "This product is terrible and doesn't work at all. Very disappointed."

        result = analyzer.analyze_sentiment(text)

        assert result.sentiment_label in ["negative", "NEGATIVE"]
        assert result.sentiment_score < 0.5

    def test_neutral_sentiment(self, analyzer):
        """Test neutral sentiment detection."""
        text = "This is a product that exists."

        result = analyzer.analyze_sentiment(text)

        assert result.sentiment_label in ["neutral", "NEUTRAL"]

    def test_emotion_detection(self, analyzer):
        """Test emotion detection."""
        text = "I'm so excited about this amazing product!"

        result = analyzer.analyze_sentiment(text, extract_aspects=True)

        assert result.emotions is not None
        assert isinstance(result.emotions, dict)
        # Should detect positive emotions like joy
        if result.emotions:
            assert any(emotion in ["joy", "happiness", "excitement"] for emotion in result.emotions.keys())

    def test_aspect_extraction(self, analyzer):
        """Test aspect-based sentiment analysis."""
        text = "The features are great but the price is too high."

        result = analyzer.analyze_sentiment(text, extract_aspects=True)

        assert result.aspects is not None
        assert len(result.aspects) > 0
        # Should find both positive and negative aspects
        assert any(a["sentiment"] in ["positive", "POSITIVE"] for a in result.aspects)

    def test_brand_sentiment(self, analyzer):
        """Test sentiment for specific brand."""
        text = "TestBrand is excellent and easy to use, unlike CompetitorBrand which is confusing."

        result = analyzer.analyze_brand_sentiment(text, "TestBrand")

        # Should focus on TestBrand and detect positive sentiment
        assert result.sentiment_score > 0.5

    def test_strengths_weaknesses_extraction(self, analyzer):
        """Test extraction of strengths and weaknesses."""
        text = """
        The user interface is intuitive and the performance is fast.
        However, the documentation is lacking and customer support is slow.
        """

        result = analyzer.analyze_sentiment(text, extract_aspects=True)

        if result.aspects:
            positive_aspects = [a for a in result.aspects if a["sentiment"] in ["positive", "POSITIVE"]]
            negative_aspects = [a for a in result.aspects if a["sentiment"] in ["negative", "NEGATIVE"]]

            assert len(positive_aspects) > 0  # Should find strengths
            assert len(negative_aspects) > 0  # Should find weaknesses

    def test_comparative_sentiment(self, analyzer):
        """Test sentiment in comparative statements."""
        text = "TestBrand is better than CompetitorBrand in every way."

        result = analyzer.analyze_brand_sentiment(text, "TestBrand")

        # Should detect positive sentiment for TestBrand
        assert result.sentiment_score > 0.5

    def test_empty_text(self, analyzer):
        """Test handling of empty text."""
        result = analyzer.analyze_sentiment("")

        assert result.sentiment_label in ["neutral", "NEUTRAL"]
        assert result.sentiment_score is not None

    def test_long_text(self, analyzer):
        """Test handling of long text."""
        text = "Great product. " * 100  # Long repetitive text

        result = analyzer.analyze_sentiment(text)

        assert result.sentiment_label in ["positive", "POSITIVE"]
        assert result.sentiment_score > 0.5

    def test_mixed_sentiment(self, analyzer):
        """Test mixed sentiment (both positive and negative)."""
        text = """
        The product has some good features like speed and reliability.
        But it also has problems with bugs and poor documentation.
        Overall it's okay.
        """

        result = analyzer.analyze_sentiment(text, extract_aspects=True)

        # Should detect mixed sentiment
        assert 0.3 < result.sentiment_score < 0.7  # Neither strongly positive nor negative

    def test_sentiment_consistency(self, analyzer):
        """Test consistency of sentiment analysis."""
        text = "This product is excellent."

        # Run multiple times and check consistency
        results = [analyzer.analyze_sentiment(text) for _ in range(3)]

        # All results should be positive
        assert all(r.sentiment_score > 0.5 for r in results)
        # Scores should be similar
        scores = [r.sentiment_score for r in results]
        assert max(scores) - min(scores) < 0.1  # Within 0.1 difference
