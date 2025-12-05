"""
Scheduled tasks for MetricAI.

Periodic tasks that run automatically via Celery Beat.
"""

from typing import Dict, Any, List
from datetime import datetime, date, timedelta
from celery import group
from workers.celery_config import celery_app
from sqlalchemy import and_, func

from api.database import get_db_context
from api.models import (
    Product, Organization, Prompt, PromptExecution,
    BrandMention, VisibilityMetrics
)
from workers.tasks.tracking import track_product_visibility
from workers.tasks.reporting import generate_daily_report, generate_weekly_report
from workers.tasks.scraping import analyze_website_ai_readiness
from shared.config import settings

import logging
logger = logging.getLogger(__name__)


@celery_app.task(name="workers.tasks.scheduled.check_all_products_visibility")
def check_all_products_visibility() -> Dict[str, Any]:
    """
    Hourly task to check visibility for all active products.

    Runs lightweight checks on all platforms.
    """
    db = next(get_db_context())

    try:
        # Get all active products
        products = db.query(Product).filter(
            Product.is_active == True
        ).all()

        if not products:
            logger.info("No active products to check")
            return {"products_checked": 0}

        logger.info(f"Starting visibility check for {len(products)} products")

        # Create tasks for each product
        tasks = []
        for product in products:
            # Get a sample of active prompts (limit to 3 for hourly checks)
            prompts = db.query(Prompt).filter(
                Prompt.product_id == product.id,
                Prompt.is_active == True
            ).order_by(Prompt.priority.desc()).limit(3).all()

            if prompts:
                task = track_product_visibility.s(
                    product_id=product.id,
                    platforms=["openai", "anthropic", "google", "perplexity"],
                    prompt_ids=[p.id for p in prompts],
                    user_id=1  # System user
                )
                tasks.append(task)

        # Execute all tasks in parallel
        if tasks:
            job = group(tasks)
            result = job.apply_async()

            return {
                "products_checked": len(products),
                "tasks_created": len(tasks),
                "job_id": result.id,
                "scheduled_at": datetime.utcnow().isoformat()
            }

        return {"products_checked": 0, "message": "No active prompts found"}

    except Exception as e:
        logger.error(f"Failed to check products visibility: {str(e)}")
        raise

    finally:
        db.close()


@celery_app.task(name="workers.tasks.scheduled.generate_daily_reports")
def generate_daily_reports() -> Dict[str, Any]:
    """
    Daily task to generate reports for all products.

    Runs at midnight to generate previous day's reports.
    """
    db = next(get_db_context())

    try:
        # Get all active products
        products = db.query(Product).filter(
            Product.is_active == True
        ).all()

        logger.info(f"Generating daily reports for {len(products)} products")

        reports_generated = 0
        errors = []

        for product in products:
            try:
                # Generate report for yesterday
                report = generate_daily_report.apply_async(
                    args=[product.id],
                    kwargs={"date_override": None}  # Will use yesterday
                ).get(timeout=300)  # 5 minute timeout

                reports_generated += 1

                # TODO: Send report via email to product owners

            except Exception as e:
                logger.error(f"Failed to generate report for product {product.id}: {str(e)}")
                errors.append({
                    "product_id": product.id,
                    "product_name": product.name,
                    "error": str(e)
                })

        return {
            "reports_generated": reports_generated,
            "errors": errors,
            "generated_at": datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"Failed to generate daily reports: {str(e)}")
        raise

    finally:
        db.close()


@celery_app.task(name="workers.tasks.scheduled.run_competitive_analysis")
def run_competitive_analysis() -> Dict[str, Any]:
    """
    Weekly task to run competitive analysis for all products.

    Analyzes competitive positioning and generates insights.
    """
    db = next(get_db_context())

    try:
        # Get all organizations
        organizations = db.query(Organization).filter(
            Organization.is_active == True
        ).all()

        logger.info(f"Running competitive analysis for {len(organizations)} organizations")

        results = []

        for org in organizations:
            # Generate weekly report for organization
            try:
                report = generate_weekly_report.apply_async(
                    args=[org.id],
                    kwargs={"week_offset": 1}  # Previous week
                ).get(timeout=600)  # 10 minute timeout

                results.append({
                    "organization_id": org.id,
                    "organization_name": org.name,
                    "status": "success",
                    "summary": report.get("summary")
                })

                # Identify products needing attention
                for product in report.get("summary", {}).get("needs_attention", []):
                    # Could trigger additional analysis or alerts here
                    logger.warning(f"Product {product['product_name']} needs attention: {product['reason']}")

            except Exception as e:
                logger.error(f"Failed to analyze organization {org.id}: {str(e)}")
                results.append({
                    "organization_id": org.id,
                    "organization_name": org.name,
                    "status": "error",
                    "error": str(e)
                })

        return {
            "organizations_analyzed": len(organizations),
            "successful": sum(1 for r in results if r["status"] == "success"),
            "failed": sum(1 for r in results if r["status"] == "error"),
            "results": results,
            "completed_at": datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"Failed to run competitive analysis: {str(e)}")
        raise

    finally:
        db.close()


@celery_app.task(name="workers.tasks.scheduled.cleanup_old_data")
def cleanup_old_data() -> Dict[str, Any]:
    """
    Daily task to clean up old data.

    Removes old executions, metrics, and temporary data.
    """
    db = next(get_db_context())

    try:
        # Define retention periods
        execution_retention_days = settings.DATA_RETENTION_DAYS or 90
        metrics_retention_days = settings.METRICS_RETENTION_DAYS or 180

        cutoff_executions = datetime.utcnow() - timedelta(days=execution_retention_days)
        cutoff_metrics = date.today() - timedelta(days=metrics_retention_days)

        logger.info(f"Cleaning up data older than {execution_retention_days} days for executions, {metrics_retention_days} days for metrics")

        # Delete old prompt executions
        executions_deleted = db.query(PromptExecution).filter(
            PromptExecution.executed_at < cutoff_executions
        ).delete()

        # Delete old visibility metrics (keep aggregated data)
        metrics_deleted = db.query(VisibilityMetrics).filter(
            VisibilityMetrics.date < cutoff_metrics
        ).delete()

        # Delete orphaned brand mentions
        orphaned_mentions = db.query(BrandMention).filter(
            ~BrandMention.prompt_execution_id.in_(
                db.query(PromptExecution.id)
            )
        ).delete(synchronize_session=False)

        db.commit()

        cleanup_summary = {
            "executions_deleted": executions_deleted,
            "metrics_deleted": metrics_deleted,
            "orphaned_mentions_deleted": orphaned_mentions,
            "cleanup_completed_at": datetime.utcnow().isoformat()
        }

        logger.info(f"Data cleanup completed: {cleanup_summary}")

        return cleanup_summary

    except Exception as e:
        db.rollback()
        logger.error(f"Failed to cleanup old data: {str(e)}")
        raise

    finally:
        db.close()


@celery_app.task(name="workers.tasks.scheduled.update_ai_readiness")
def update_ai_readiness() -> Dict[str, Any]:
    """
    Weekly task to update AI readiness scores for all products.

    Re-analyzes product websites for AI optimization.
    """
    db = next(get_db_context())

    try:
        # Get all products with websites
        products = db.query(Product).filter(
            Product.is_active == True,
            Product.website_url.isnot(None)
        ).all()

        logger.info(f"Updating AI readiness for {len(products)} products")

        results = []

        for product in products:
            try:
                # Analyze website AI readiness
                readiness = analyze_website_ai_readiness.apply_async(
                    args=[product.id],
                    kwargs={"force_refresh": True}
                ).get(timeout=120)  # 2 minute timeout

                results.append({
                    "product_id": product.id,
                    "product_name": product.name,
                    "readiness_score": readiness.get("overall_score"),
                    "readiness_level": readiness.get("readiness_level")
                })

                # Alert if readiness is poor
                if readiness.get("readiness_level") == "poor":
                    logger.warning(f"Product {product.name} has poor AI readiness: {readiness.get('overall_score')}%")

            except Exception as e:
                logger.error(f"Failed to analyze product {product.id}: {str(e)}")
                results.append({
                    "product_id": product.id,
                    "product_name": product.name,
                    "error": str(e)
                })

        return {
            "products_analyzed": len(products),
            "results": results,
            "completed_at": datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"Failed to update AI readiness: {str(e)}")
        raise

    finally:
        db.close()


@celery_app.task(name="workers.tasks.scheduled.send_alerts")
def send_alerts() -> Dict[str, Any]:
    """
    Hourly task to check for and send alerts.

    Monitors for significant changes and threshold breaches.
    """
    db = next(get_db_context())

    try:
        alerts_sent = []

        # Check for visibility drops (>20% decrease from yesterday)
        yesterday = date.today() - timedelta(days=1)
        day_before = yesterday - timedelta(days=1)

        # Get products with significant visibility drops
        products = db.query(Product).filter(Product.is_active == True).all()

        for product in products:
            # Get visibility for last 2 days
            yesterday_metrics = db.query(VisibilityMetrics).filter(
                VisibilityMetrics.product_id == product.id,
                VisibilityMetrics.date == yesterday
            ).all()

            day_before_metrics = db.query(VisibilityMetrics).filter(
                VisibilityMetrics.product_id == product.id,
                VisibilityMetrics.date == day_before
            ).all()

            if yesterday_metrics and day_before_metrics:
                yesterday_mentions = sum(m.mentions_count for m in yesterday_metrics)
                yesterday_prompts = sum(m.total_prompts for m in yesterday_metrics)
                day_before_mentions = sum(m.mentions_count for m in day_before_metrics)
                day_before_prompts = sum(m.total_prompts for m in day_before_metrics)

                if yesterday_prompts > 0 and day_before_prompts > 0:
                    yesterday_visibility = yesterday_mentions / yesterday_prompts
                    day_before_visibility = day_before_mentions / day_before_prompts

                    if day_before_visibility > 0:
                        change = ((yesterday_visibility - day_before_visibility) / day_before_visibility) * 100

                        if change < -20:  # More than 20% drop
                            alert = {
                                "type": "visibility_drop",
                                "product_id": product.id,
                                "product_name": product.name,
                                "change_percentage": round(change, 2),
                                "yesterday_visibility": round(yesterday_visibility * 100, 2),
                                "day_before_visibility": round(day_before_visibility * 100, 2)
                            }
                            alerts_sent.append(alert)

                            logger.warning(f"Visibility drop alert for {product.name}: {change:.2f}%")

                            # TODO: Send actual alert (email, Slack, etc.)

        # Check for negative sentiment spikes
        recent_executions = db.query(PromptExecution).filter(
            PromptExecution.executed_at >= datetime.utcnow() - timedelta(hours=1)
        ).all()

        for execution in recent_executions:
            mentions = db.query(BrandMention).filter(
                BrandMention.prompt_execution_id == execution.id,
                BrandMention.sentiment_score < -0.5  # Strong negative sentiment
            ).all()

            if len(mentions) >= 3:  # Multiple negative mentions
                alert = {
                    "type": "negative_sentiment",
                    "prompt_id": execution.prompt_id,
                    "platform": execution.platform,
                    "negative_mentions": len(mentions),
                    "avg_sentiment": sum(m.sentiment_score for m in mentions) / len(mentions)
                }
                alerts_sent.append(alert)

                logger.warning(f"Negative sentiment alert on {execution.platform}: {len(mentions)} negative mentions")

        return {
            "alerts_sent": len(alerts_sent),
            "alerts": alerts_sent,
            "checked_at": datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"Failed to send alerts: {str(e)}")
        raise

    finally:
        db.close()


@celery_app.task(name="workers.tasks.scheduled.optimize_prompts")
def optimize_prompts() -> Dict[str, Any]:
    """
    Weekly task to analyze and optimize prompt performance.

    Identifies underperforming prompts and suggests improvements.
    """
    from sqlalchemy import Integer
    from api.services.ai.openai_service import OpenAIService
    import json
    import asyncio

    db = next(get_db_context())

    try:
        # Get prompts with poor performance
        one_week_ago = datetime.utcnow() - timedelta(days=7)

        # Find prompts with low mention rates
        prompt_stats = db.query(
            Prompt.id,
            Prompt.name,
            Prompt.template,
            func.count(PromptExecution.id).label("executions"),
            func.sum(
                func.cast(BrandMention.is_mentioned, Integer)
            ).label("mentions")
        ).join(PromptExecution).outerjoin(BrandMention).filter(
            PromptExecution.executed_at >= one_week_ago,
            Prompt.is_active == True
        ).group_by(Prompt.id).all()

        optimizations = []
        openai_service = OpenAIService()

        for stat in prompt_stats:
            if stat.executions > 0:
                mention_rate = (stat.mentions or 0) / stat.executions

                if mention_rate < 0.2:  # Less than 20% mention rate
                    # Use AI to suggest improvements
                    optimization_prompt = f"""
                    Analyze this prompt template that has low brand mention rate ({mention_rate*100:.1f}%):

                    Prompt: {stat.template}

                    Suggest 3 improvements to increase brand visibility in AI responses.
                    Format as JSON with: original, improved_versions[], reasoning
                    """

                    # Run async OpenAI call
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)

                    try:
                        response = loop.run_until_complete(
                            openai_service.generate_completion(optimization_prompt, max_tokens=500)
                        )

                        suggestions = json.loads(response["content"])

                        optimizations.append({
                            "prompt_id": stat.id,
                            "prompt_name": stat.name,
                            "current_mention_rate": round(mention_rate * 100, 2),
                            "suggestions": suggestions
                        })

                    except Exception as e:
                        logger.error(f"Failed to optimize prompt {stat.id}: {str(e)}")

                    finally:
                        loop.close()

        return {
            "prompts_analyzed": len(prompt_stats),
            "prompts_optimized": len(optimizations),
            "optimizations": optimizations,
            "completed_at": datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"Failed to optimize prompts: {str(e)}")
        raise

    finally:
        db.close()