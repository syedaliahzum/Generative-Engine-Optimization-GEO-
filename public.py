"""
Public API schemas for MetricAI.

Schemas for unauthenticated/anonymous user endpoints.
"""

from typing import Optional, List, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field, validator


class PublicAnalysisRequest(BaseModel):
    """Request to analyze a domain (public endpoint)."""

    domain: str = Field(..., description="Domain to analyze (e.g., openai.com)")

    @validator("domain")
    def validate_domain(cls, v):
        """Validate domain format."""
        # Remove protocol if present
        v = v.replace("https://", "").replace("http://", "")
        # Remove trailing slash
        v = v.rstrip("/")
        # Basic validation
        if not v or "." not in v:
            raise ValueError("Invalid domain format")
        return v.lower()


class PublicAnalysisResponse(BaseModel):
    """Response from starting domain analysis."""

    analysis_id: int = Field(..., description="Unique analysis ID")
    task_id: str = Field(..., description="Celery task ID for tracking")
    status: str = Field(..., description="Analysis status (processing, completed, failed)")
    is_authenticated: bool = Field(..., description="Whether request was authenticated")
    message: Optional[str] = Field(None, description="Status message")


class PlatformScore(BaseModel):
    """Platform-specific visibility score."""

    platform: str
    score: float = Field(..., description="Visibility percentage (0-100)")
    mentions: int = Field(..., description="Number of times mentioned")
    details: Optional[Dict[str, Any]] = Field(None, description="Detailed metrics (hidden for anonymous)")


class RecommendationItem(BaseModel):
    """Recommendation item (may be locked)."""

    id: int
    title: str
    category: str
    priority: str
    description: str = Field(..., description="Full description or '🔒 Sign up to view'")
    implementation_details: Optional[str] = Field(None, description="Implementation steps (locked for free)")
    is_locked: bool = Field(..., description="Whether this is locked for current user")
    impact_score: Optional[float] = None
    effort_score: Optional[float] = None


class RecommendationsSummary(BaseModel):
    """Summary of recommendations with tier-based access."""

    total: int = Field(..., description="Total number of recommendations")
    categories: List[str] = Field(..., description="Available categories")
    items: List[RecommendationItem] = Field(..., description="Recommendation items (limited for free/anonymous)")


class UpgradePrompt(BaseModel):
    """Prompt to upgrade or sign up."""

    show: bool = Field(..., description="Whether to show upgrade prompt")
    message: str = Field(..., description="Upgrade message")
    cta: Optional[str] = Field("Sign up for free", description="Call to action text")


class PublicAnalysisResult(BaseModel):
    """Results from domain analysis with tier-based filtering."""

    analysis_id: int
    domain: str
    status: str = Field(..., description="completed, processing, failed")

    # Always visible
    visibility_score: float = Field(..., description="Overall visibility score (0-100)")
    platform_scores: List[PlatformScore] = Field(..., description="Per-platform scores")

    # Recommendations (partial for anonymous/free)
    recommendations: RecommendationsSummary

    # Hidden for anonymous, limited for free
    competitors: Optional[Dict[str, Any]] = Field(
        None,
        description="Competitor comparison (hidden for anonymous)"
    )

    # Metadata
    analyzed_at: Optional[datetime] = None
    platforms_analyzed: List[str] = Field(default_factory=list)

    # Upgrade prompt
    upgrade_prompt: UpgradePrompt

    class Config:
        json_schema_extra = {
            "example": {
                "analysis_id": 123,
                "domain": "openai.com",
                "status": "completed",
                "visibility_score": 78.5,
                "platform_scores": [
                    {
                        "platform": "openai",
                        "score": 85.0,
                        "mentions": 12,
                        "details": None
                    }
                ],
                "recommendations": {
                    "total": 8,
                    "categories": ["seo", "content", "technical"],
                    "items": []
                },
                "competitors": None,
                "platforms_analyzed": ["openai", "perplexity"],
                "upgrade_prompt": {
                    "show": True,
                    "message": "Sign up to see 8 detailed recommendations and competitor analysis",
                    "cta": "Sign up for free"
                }
            }
        }


class AnonymousRateLimitStatus(BaseModel):
    """Rate limit status for anonymous users."""

    remaining_today: int = Field(..., description="Remaining checks today")
    limit: int = Field(..., description="Daily limit")
    reset_at: datetime = Field(..., description="When the limit resets")
