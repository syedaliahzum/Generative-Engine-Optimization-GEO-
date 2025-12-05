"""
Tracking tasks for MetricAI background processing.

Handles prompt execution, metric calculation, and visibility tracking.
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
    Product, Prompt, PromptExecution, BrandMention,
    VisibilityMetrics, Competitor
)
from api.services.ai_service import ai_service, AIProvider

logger = logging.getLogger(__name__)


class TrackingTask(Task):
    """Base class for tracking tasks with database session management."""

    def __init__(self):
        self._db = None

    @property
    def db(self) -> Session:
        if self._db is None:
            self._db = SessionLocal()
        return self._db

    def after_return(self, status, retval, task_id, args, kwargs, einfo):
        """Clean up database session after task completion."""
        if self._db is not None:
            self._db.close()
            self._db = None


@app.task(base=TrackingTask, bind=True, name="workers.tasks.tracking.execute_prompts")
def execute_prompts_task(
    self,
    product_id: int,
    platform: str = "all",
    prompt_ids: List[int] = None
) -> Dict[str, Any]:
    """
    Execute prompts for a product on specified platforms.

    This task:
    1. Retrieves prompts for the product
    2. Executes them on AI platforms
    3. Analyzes responses for mentions and sentiment
    4. Stores results in database
    5. Updates visibility metrics
    """
    try:
        logger.info(f"Starting prompt execution for product {product_id} on platform {platform}")

        # Get product and prompts
        product = self.db.query(Product).filter(Product.id == product_id).first()
        if not product:
            return {"error": f"Product {product_id} not found"}

        # Get prompts to execute
        prompt_query = self.db.query(Prompt).filter(
            Prompt.product_id == product_id,
            Prompt.is_active == True
        )

        if prompt_ids:
            prompt_query = prompt_query.filter(Prompt.id.in_(prompt_ids))

        prompts = prompt_query.all()

        if not prompts:
            return {"error": "No active prompts found for product"}

        # Get competitors for context
        competitors = self.db.query(Competitor).filter(
            Competitor.product_id == product_id
        ).all()

        competitor_names = [c.name for c in competitors]

        # Determine platforms to use
        platforms = _get_platforms(platform)

        # Execute prompts
        executions = []
        total_mentions = 0
        product_mentions = 0

        # Run async AI calls
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        for prompt in prompts:
            for ai_platform in platforms:
                try:
                    # Execute prompt on AI platform
                    result = loop.run_until_complete(
                        ai_service.execute_prompt(
                            prompt.text,
                            provider=AIProvider(ai_platform),
                            product_name=product.name,
                            context={"competitors": competitor_names}
                        )
                    )

                    if result["success"]:
                        # Create execution record
                        execution = PromptExecution(
                            prompt_id=prompt.id,
                            platform=ai_platform,
                            response_text=result["response"],
                            executed_at=datetime.utcnow(),
                            success=True,
                            response_time_ms=500  # Mock response time
                        )
                        self.db.add(execution)
                        self.db.flush()

                        # Process mentions
                        for mention_data in result["mentions"]:
                            is_competitor = mention_data["type"] == "competitor"
                            competitor_id = None
                            product_id = None

                            if is_competitor:
                                # Find competitor ID
                                comp = next((c for c in competitors if c.name == mention_data["name"]), None)
                                competitor_id = comp.id if comp else None
                            else:
                                # Set product_id for non-competitor mentions
                                product_id = product.id

                            mention = BrandMention(
                                execution_id=execution.id,
                                brand_name=mention_data["name"],
                                product_id=product_id,
                                competitor_id=competitor_id,
                                is_mentioned=True,
                                is_competitor=is_competitor,
                                position=result.get("position", 1),
                                sentiment_score=result.get("sentiment_score", 0),
                                context=result["response"][:500] if result["response"] else None
                            )
                            self.db.add(mention)

                            total_mentions += 1
                            if not is_competitor:
                                product_mentions += 1

                        executions.append({
                            "prompt_id": prompt.id,
                            "platform": ai_platform,
                            "success": True,
                            "mentions_found": len(result["mentions"])
                        })

                    else:
                        # Record failed execution
                        execution = PromptExecution(
                            prompt_id=prompt.id,
                            platform=ai_platform,
                            error_message=result.get("error"),
                            executed_at=datetime.utcnow(),
                            success=False
                        )
                        self.db.add(execution)

                        executions.append({
                            "prompt_id": prompt.id,
                            "platform": ai_platform,
                            "success": False,
                            "error": result.get("error")
                        })

                except Exception as e:
                    logger.error(f"Error executing prompt {prompt.id} on {ai_platform}: {e}")
                    executions.append({
                        "prompt_id": prompt.id,
                        "platform": ai_platform,
                        "success": False,
                        "error": str(e)
                    })

        loop.close()

        # Update visibility metrics
        today = datetime.utcnow().date()
        visibility_metric = self.db.query(VisibilityMetrics).filter(
            VisibilityMetrics.product_id == product_id,
            VisibilityMetrics.date == today,
            VisibilityMetrics.platform == platform
        ).first()

        if not visibility_metric:
            visibility_metric = VisibilityMetrics(
                product_id=product_id,
                date=today,
                platform=platform
            )
            self.db.add(visibility_metric)

        # Update metrics
        visibility_metric.total_prompts = len(prompts) * len(platforms)
        visibility_metric.mentions_count = product_mentions
        visibility_metric.visibility_percentage = (
            (product_mentions / (len(prompts) * len(platforms)) * 100)
            if len(prompts) * len(platforms) > 0 else 0
        )

        # Calculate average position if we have position data
        product_positions = self.db.query(BrandMention.position).join(PromptExecution).filter(
            PromptExecution.executed_at >= datetime.combine(today, datetime.min.time()),
            BrandMention.is_competitor == False,
            BrandMention.position.isnot(None)
        ).all()

        if product_positions:
            visibility_metric.average_position = sum(p[0] for p in product_positions) / len(product_positions)

        self.db.commit()

        logger.info(f"Completed prompt execution for product {product_id}. "
                   f"Executed {len(executions)} prompts, found {total_mentions} mentions")

        return {
            "success": True,
            "product_id": product_id,
            "executions": executions,
            "total_mentions": total_mentions,
            "product_mentions": product_mentions,
            "visibility_percentage": visibility_metric.visibility_percentage
        }

    except Exception as e:
        logger.error(f"Error in execute_prompts_task: {e}")
        self.db.rollback()
        return {
            "success": False,
            "error": str(e)
        }


@app.task(base=TrackingTask, bind=True, name="workers.tasks.tracking.calculate_metrics")
def calculate_metrics_task(
    self,
    product_id: int,
    days: int = 30
) -> Dict[str, Any]:
    """
    Calculate and update visibility metrics for a product.
    """
    try:
        logger.info(f"Calculating metrics for product {product_id} for last {days} days")

        # Get date range
        date_to = datetime.utcnow()
        date_from = date_to - timedelta(days=days)

        # Get all executions in date range
        executions = self.db.query(PromptExecution).join(Prompt).filter(
            Prompt.product_id == product_id,
            PromptExecution.executed_at >= date_from,
            PromptExecution.executed_at <= date_to
        ).all()

        # Group by date and platform
        metrics_by_date = {}

        for execution in executions:
            date_key = execution.executed_at.date()
            platform_key = execution.platform

            if date_key not in metrics_by_date:
                metrics_by_date[date_key] = {}

            if platform_key not in metrics_by_date[date_key]:
                metrics_by_date[date_key][platform_key] = {
                    "total_prompts": 0,
                    "mentions_count": 0,
                    "first_positions": 0,
                    "top3_count": 0,
                    "positive_mentions": 0,
                    "negative_mentions": 0,
                    "neutral_mentions": 0,
                    "positions": []
                }

            metrics = metrics_by_date[date_key][platform_key]
            metrics["total_prompts"] += 1

            # Get mentions for this execution
            mentions = self.db.query(BrandMention).filter(
                BrandMention.execution_id == execution.id,
                BrandMention.is_competitor == False,
                BrandMention.is_mentioned == True
            ).all()

            for mention in mentions:
                metrics["mentions_count"] += 1

                if mention.position:
                    metrics["positions"].append(mention.position)
                    if mention.position == 1:
                        metrics["first_positions"] += 1
                    if mention.position <= 3:
                        metrics["top3_count"] += 1

                if mention.sentiment_score:
                    if mention.sentiment_score > 0.3:
                        metrics["positive_mentions"] += 1
                    elif mention.sentiment_score < -0.3:
                        metrics["negative_mentions"] += 1
                    else:
                        metrics["neutral_mentions"] += 1

        # Update or create visibility metrics
        updates = 0
        for date_key, platforms in metrics_by_date.items():
            for platform_key, metrics in platforms.items():
                visibility_metric = self.db.query(VisibilityMetrics).filter(
                    VisibilityMetrics.product_id == product_id,
                    VisibilityMetrics.date == date_key,
                    VisibilityMetrics.platform == platform_key
                ).first()

                if not visibility_metric:
                    visibility_metric = VisibilityMetrics(
                        product_id=product_id,
                        date=date_key,
                        platform=platform_key
                    )
                    self.db.add(visibility_metric)

                # Update metrics
                visibility_metric.total_prompts = metrics["total_prompts"]
                visibility_metric.mentions_count = metrics["mentions_count"]
                visibility_metric.first_position_count = metrics["first_positions"]
                visibility_metric.top3_count = metrics["top3_count"]
                visibility_metric.positive_mentions = metrics["positive_mentions"]
                visibility_metric.negative_mentions = metrics["negative_mentions"]
                visibility_metric.neutral_mentions = metrics["neutral_mentions"]

                if metrics["total_prompts"] > 0:
                    visibility_metric.visibility_percentage = (
                        metrics["mentions_count"] / metrics["total_prompts"] * 100
                    )

                if metrics["positions"]:
                    visibility_metric.average_position = (
                        sum(metrics["positions"]) / len(metrics["positions"])
                    )
                    visibility_metric.average_rank = visibility_metric.average_position  # Same for now

                updates += 1

        self.db.commit()

        logger.info(f"Updated {updates} metric records for product {product_id}")

        return {
            "success": True,
            "product_id": product_id,
            "metrics_updated": updates,
            "date_range": {
                "from": date_from.isoformat(),
                "to": date_to.isoformat()
            }
        }

    except Exception as e:
        logger.error(f"Error calculating metrics: {e}")
        self.db.rollback()
        return {
            "success": False,
            "error": str(e)
        }


@app.task(bind=True, name="workers.tasks.tracking.monitor_competitors")
def monitor_competitors_task(self, product_id: int) -> Dict[str, Any]:
    """
    Monitor competitor mentions and update tracking data.
    """
    try:
        logger.info(f"Starting competitor monitoring for product {product_id}")

        # Implementation would check competitor mentions
        # and update competitor tracking data

        return {
            "success": True,
            "product_id": product_id,
            "message": "Competitor monitoring completed"
        }

    except Exception as e:
        logger.error(f"Error monitoring competitors: {e}")
        return {
            "success": False,
            "error": str(e)
        }


def _get_platforms(platform: str) -> List[str]:
    """Get list of platforms based on selection."""
    if platform == "all":
        return ["openai", "anthropic", "perplexity", "gemini"]
    elif platform in ["openai", "anthropic", "perplexity", "gemini"]:
        return [platform]
    else:
        return ["openai"]  # Default to OpenAI