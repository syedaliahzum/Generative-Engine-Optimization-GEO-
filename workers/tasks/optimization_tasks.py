"""
Optimization tasks for MetricAI background processing.

Handles recommendation generation, AI analysis, and optimization workflows.
"""

import logging
from datetime import datetime, timedelta
from typing import Dict, List, Any
import asyncio

from celery import Task
from sqlalchemy.orm import Session

from workers.celery_app import app
from api.database import SessionLocal
from api.models import (
    Product, Prompt, VisibilityMetrics, Competitor,
    UserOrganization, BrandMention, PromptExecution
)
from api.services.ai_service import ai_service, AIProvider
from api.core.cache import cache_manager

logger = logging.getLogger(__name__)


class OptimizationTask(Task):
    """Base class for optimization tasks."""

    def __init__(self):
        self._db = None

    @property
    def db(self) -> Session:
        if self._db is None:
            self._db = SessionLocal()
        return self._db

    def after_return(self, status, retval, task_id, args, kwargs, einfo):
        """Clean up database session."""
        if self._db is not None:
            self._db.close()
            self._db = None


@app.task(base=OptimizationTask, bind=True, name="workers.tasks.optimization.generate_recommendations")
def generate_recommendations_task(
    self,
    product_id: int,
    organization_id: int
) -> Dict[str, Any]:
    """
    Generate AI-powered recommendations for product optimization.

    This task:
    1. Analyzes current product performance
    2. Compares with competitors
    3. Generates AI recommendations
    4. Stores results in cache
    """
    try:
        logger.info(f"Generating recommendations for product {product_id}")

        # Get product
        product = self.db.query(Product).filter(
            Product.id == product_id,
            Product.organization_id == organization_id
        ).first()

        if not product:
            return {"error": f"Product {product_id} not found"}

        # Get recent metrics
        metrics = self.db.query(VisibilityMetrics).filter(
            VisibilityMetrics.product_id == product_id,
            VisibilityMetrics.date >= datetime.utcnow().date() - timedelta(days=30)
        ).all()

        # Calculate average visibility
        avg_visibility = 0
        if metrics:
            avg_visibility = sum(m.visibility_percentage for m in metrics) / len(metrics)

        # Get competitors
        competitors = self.db.query(Competitor).filter(
            Competitor.product_id == product_id
        ).all()

        # Prepare data for AI
        product_data = {
            "name": product.name,
            "domain": product.domain,
            "description": product.description,
            "industry": product.industry,
            "category": product.category,
            "visibility": avg_visibility
        }

        competitor_data = [
            {"name": c.name, "domain": c.domain}
            for c in competitors
        ]

        # Generate recommendations using AI
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        try:
            recommendations = loop.run_until_complete(
                ai_service.generate_recommendations(
                    product_data,
                    {"visibility_percentage": avg_visibility},
                    competitor_data
                )
            )
        finally:
            loop.close()

        # Enhance recommendations
        enhanced_recommendations = []
        for idx, rec in enumerate(recommendations, 1):
            enhanced_rec = {
                "id": f"rec_{product_id}_{datetime.utcnow().timestamp()}_{idx}",
                "product_id": product_id,
                **rec,
                "generated_at": datetime.utcnow().isoformat(),
                "status": "new",
                "ai_generated": True
            }
            enhanced_recommendations.append(enhanced_rec)

        # Store in cache
        cache_key = f"recommendations:{product_id}:all"
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(
            cache_manager.set(cache_key, enhanced_recommendations, ttl=3600)
        )
        loop.close()

        logger.info(f"Generated {len(enhanced_recommendations)} recommendations for product {product_id}")

        return {
            "success": True,
            "product_id": product_id,
            "recommendations_count": len(enhanced_recommendations),
            "recommendations": enhanced_recommendations
        }

    except Exception as e:
        logger.error(f"Error generating recommendations: {e}")
        return {
            "success": False,
            "error": str(e)
        }


@app.task(base=OptimizationTask, bind=True, name="workers.tasks.optimization.assess_ai_readiness")
def assess_ai_readiness_task(
    self,
    product_id: int,
    deep_analysis: bool = False
) -> Dict[str, Any]:
    """
    Assess product's AI platform readiness.
    """
    try:
        logger.info(f"Assessing AI readiness for product {product_id}")

        product = self.db.query(Product).filter(Product.id == product_id).first()
        if not product:
            return {"error": f"Product {product_id} not found"}

        # Assess various aspects
        scores = {
            "content_quality": _assess_content(product, self.db),
            "technical_setup": _assess_technical(product),
            "data_coverage": _assess_data_coverage(product, self.db),
            "competitor_analysis": _assess_competitors(product, self.db),
            "visibility_performance": _assess_visibility(product, self.db)
        }

        overall_score = sum(scores.values()) / len(scores)

        # Generate improvement suggestions
        improvements = []
        for aspect, score in scores.items():
            if score < 60:
                improvements.append({
                    "aspect": aspect,
                    "current_score": score,
                    "improvement": _get_improvement_suggestion(aspect),
                    "priority": "high" if score < 40 else "medium"
                })

        result = {
            "success": True,
            "product_id": product_id,
            "overall_score": round(overall_score, 1),
            "readiness_level": _get_readiness_level(overall_score),
            "scores": scores,
            "improvements": improvements,
            "assessed_at": datetime.utcnow().isoformat()
        }

        # Cache result
        cache_key = f"ai_readiness:{product_id}"
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(cache_manager.set(cache_key, result, ttl=7200))
        loop.close()

        return result

    except Exception as e:
        logger.error(f"Error assessing AI readiness: {e}")
        return {
            "success": False,
            "error": str(e)
        }


@app.task(base=OptimizationTask, bind=True, name="workers.tasks.optimization.analyze_content_gaps")
def analyze_content_gaps_task(
    self,
    product_id: int,
    include_competitors: bool = True
) -> Dict[str, Any]:
    """
    Analyze content gaps for optimization opportunities.
    """
    try:
        logger.info(f"Analyzing content gaps for product {product_id}")

        product = self.db.query(Product).filter(Product.id == product_id).first()
        if not product:
            return {"error": f"Product {product_id} not found"}

        # Analyze product content
        product_content = {
            "name": product.name,
            "description": product.description,
            "topics": _extract_topics(product.description) if product.description else []
        }

        # Get competitor content
        competitor_contents = []
        if include_competitors:
            competitors = self.db.query(Competitor).filter(
                Competitor.product_id == product_id
            ).all()

            for comp in competitors:
                competitor_contents.append({
                    "name": comp.name,
                    "description": comp.description,
                    "topics": _extract_topics(comp.description) if comp.description else []
                })

        # Use AI to analyze gaps
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        try:
            gap_analysis = loop.run_until_complete(
                ai_service.analyze_content_gaps(
                    product_content,
                    competitor_contents
                )
            )
        finally:
            loop.close()

        # Add metadata
        gap_analysis["product_id"] = product_id
        gap_analysis["competitors_analyzed"] = len(competitor_contents)
        gap_analysis["analyzed_at"] = datetime.utcnow().isoformat()

        # Cache result
        cache_key = f"content_gaps:{product_id}"
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(cache_manager.set(cache_key, gap_analysis, ttl=3600))
        loop.close()

        logger.info(f"Completed content gap analysis for product {product_id}")

        return {
            "success": True,
            **gap_analysis
        }

    except Exception as e:
        logger.error(f"Error analyzing content gaps: {e}")
        return {
            "success": False,
            "error": str(e)
        }


@app.task(bind=True, name="workers.tasks.optimization.generate_insights")
def generate_insights_task(
    self,
    product_id: int,
    timeframe_days: int = 30
) -> Dict[str, Any]:
    """
    Generate data-driven insights for product optimization.
    """
    try:
        logger.info(f"Generating insights for product {product_id}")

        # This would analyze trends and generate insights
        # Implementation simplified for demonstration

        insights = [
            {
                "type": "trend",
                "title": "Visibility Trend",
                "description": "Your visibility has improved over the past period",
                "severity": "info"
            },
            {
                "type": "opportunity",
                "title": "Content Opportunity",
                "description": "Adding comparison content could improve visibility",
                "severity": "medium"
            }
        ]

        return {
            "success": True,
            "product_id": product_id,
            "insights": insights,
            "generated_at": datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"Error generating insights: {e}")
        return {
            "success": False,
            "error": str(e)
        }


# Helper functions

def _assess_content(product, db: Session) -> float:
    """Assess content quality score."""
    score = 40.0

    if product.description:
        if len(product.description) > 100:
            score += 20
        if len(product.description) > 500:
            score += 15

    # Check for prompts
    prompt_count = db.query(Prompt).filter(
        Prompt.product_id == product.id,
        Prompt.is_active == True
    ).count()

    if prompt_count > 5:
        score += 15
    if prompt_count > 20:
        score += 10

    return min(100, score)


def _assess_technical(product) -> float:
    """Assess technical setup."""
    score = 50.0

    if product.website_url:
        score += 30

    if product.settings:
        if product.settings.get("api_documented"):
            score += 10
        if product.settings.get("structured_data"):
            score += 10

    return min(100, score)


def _assess_data_coverage(product, db: Session) -> float:
    """Assess data coverage."""
    score = 30.0

    # Check metrics
    metrics_count = db.query(VisibilityMetrics).filter(
        VisibilityMetrics.product_id == product.id
    ).count()

    if metrics_count > 0:
        score += 20
    if metrics_count > 30:
        score += 20

    # Check executions
    exec_count = db.query(PromptExecution).join(Prompt).filter(
        Prompt.product_id == product.id
    ).count()

    if exec_count > 10:
        score += 15
    if exec_count > 100:
        score += 15

    return min(100, score)


def _assess_competitors(product, db: Session) -> float:
    """Assess competitor coverage."""
    score = 40.0

    comp_count = db.query(Competitor).filter(
        Competitor.product_id == product.id
    ).count()

    if comp_count > 0:
        score += 30
    if comp_count >= 3:
        score += 20
    if comp_count >= 5:
        score += 10

    return min(100, score)


def _assess_visibility(product, db: Session) -> float:
    """Assess visibility performance."""
    score = 30.0

    recent_metrics = db.query(VisibilityMetrics).filter(
        VisibilityMetrics.product_id == product.id,
        VisibilityMetrics.date >= datetime.utcnow().date() - timedelta(days=30)
    ).all()

    if recent_metrics:
        avg_visibility = sum(m.visibility_percentage for m in recent_metrics) / len(recent_metrics)
        if avg_visibility > 0:
            score += 20
        if avg_visibility > 20:
            score += 25
        if avg_visibility > 50:
            score += 25

    return min(100, score)


def _get_readiness_level(score: float) -> str:
    """Get readiness level from score."""
    if score >= 80:
        return "excellent"
    elif score >= 60:
        return "good"
    elif score >= 40:
        return "fair"
    else:
        return "needs_improvement"


def _get_improvement_suggestion(aspect: str) -> str:
    """Get improvement suggestion for aspect."""
    suggestions = {
        "content_quality": "Enhance product descriptions and add more prompts",
        "technical_setup": "Add website URL and implement structured data",
        "data_coverage": "Increase tracking frequency and collect more metrics",
        "competitor_analysis": "Add more competitor profiles for better analysis",
        "visibility_performance": "Implement optimization strategies to improve visibility"
    }
    return suggestions.get(aspect, "Review and improve this aspect")


def _extract_topics(text: str) -> List[str]:
    """Extract topics from text."""
    if not text:
        return []

    keywords = [
        "features", "pricing", "integration", "api", "performance",
        "security", "support", "documentation", "benefits", "use cases"
    ]

    topics = []
    text_lower = text.lower()

    for keyword in keywords:
        if keyword in text_lower:
            topics.append(keyword)

    return topics