"""
Optimization tasks for MetricAI.

Handles AI readiness assessments, recommendation generation, and optimization analysis.
"""

import asyncio
from typing import Dict, Any, List
from datetime import datetime, timedelta
from celery import current_task

from workers.celery_config import celery_app
from api.database import get_db_context
from api.models import (
    Product, Prompt, PromptExecution, BrandMention,
    VisibilityMetrics, Recommendation, AIReadinessResult, Competitor
)
from api.services.ai.orchestrator import AIOrchestrator
from shared.config import settings

import logging
logger = logging.getLogger(__name__)


@celery_app.task(bind=True, name="workers.tasks.optimization.generate_product_recommendations")
def generate_product_recommendations(
    self,
    product_id: int,
    user_id: int
) -> Dict[str, Any]:
    """
    Generate optimization recommendations for a product.

    Analyzes performance data and creates actionable recommendations.

    Args:
        product_id: Product to analyze
        user_id: User requesting recommendations

    Returns:
        Generated recommendations summary
    """
    logger.info(f"Generating recommendations for product {product_id}")

    db = next(get_db_context())

    try:
        # Get product
        product = db.query(Product).filter(Product.id == product_id).first()
        if not product:
            raise ValueError(f"Product {product_id} not found")

        # Analyze last 30 days
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=30)

        # Get execution data
        executions = db.query(PromptExecution).join(Prompt).filter(
            Prompt.product_id == product_id,
            PromptExecution.executed_at >= start_date
        ).all()

        if not executions:
            logger.warning(f"No execution data found for product {product_id}")
            return {
                "product_id": product_id,
                "recommendations_created": 0,
                "message": "Not enough data to generate recommendations"
            }

        recommendations_created = []

        # 1. Platform-specific recommendations
        platform_performance = {}
        for execution in executions:
            platform = execution.platform
            if platform not in platform_performance:
                platform_performance[platform] = {"total": 0, "mentions": 0}

            platform_performance[platform]["total"] += 1

            mentions = db.query(BrandMention).filter(
                BrandMention.prompt_execution_id == execution.id,
                BrandMention.is_mentioned == True,
                BrandMention.is_competitor == False
            ).count()

            platform_performance[platform]["mentions"] += mentions

        # Create recommendations for low-performing platforms
        for platform, data in platform_performance.items():
            visibility = (data["mentions"] / data["total"] * 100) if data["total"] > 0 else 0

            if visibility < 30:
                rec = Recommendation(
                    product_id=product_id,
                    title=f"Improve visibility on {platform}",
                    description=f"Your product appears in only {visibility:.1f}% of queries on {platform}. "
                                f"Consider creating platform-specific content and optimizing your presence.",
                    category="visibility",
                    priority="high" if visibility < 15 else "medium",
                    impact_score=8 if visibility < 15 else 6,
                    implementation_effort="medium",
                    status="pending",
                    data={
                        "platform": platform,
                        "current_visibility": visibility,
                        "target_visibility": 60,
                        "suggested_actions": [
                            f"Create {platform}-optimized content",
                            "Increase brand mentions in relevant contexts",
                            "Build authority in your domain"
                        ]
                    }
                )
                db.add(rec)
                recommendations_created.append(rec.title)

        # 2. Prompt performance recommendations
        from sqlalchemy import func

        prompt_stats = db.query(
            Prompt.id,
            Prompt.name,
            Prompt.category,
            func.count(PromptExecution.id).label("executions"),
            func.count(BrandMention.id).label("mentions")
        ).join(PromptExecution).outerjoin(
            BrandMention,
            (BrandMention.prompt_execution_id == PromptExecution.id) &
            (BrandMention.is_competitor == False) &
            (BrandMention.is_mentioned == True)
        ).filter(
            Prompt.product_id == product_id,
            PromptExecution.executed_at >= start_date
        ).group_by(Prompt.id, Prompt.name, Prompt.category).all()

        for prompt_stat in prompt_stats:
            if prompt_stat.executions > 5:
                success_rate = (prompt_stat.mentions / prompt_stat.executions * 100) if prompt_stat.executions > 0 else 0

                if success_rate < 20:
                    rec = Recommendation(
                        product_id=product_id,
                        title=f"Optimize low-performing prompt: {prompt_stat.name}",
                        description=f"This prompt has a {success_rate:.1f}% success rate. "
                                    f"Consider revising the prompt to better highlight your product's strengths.",
                        category="content",
                        priority="medium",
                        impact_score=5,
                        implementation_effort="low",
                        status="pending",
                        data={
                            "prompt_id": prompt_stat.id,
                            "prompt_name": prompt_stat.name,
                            "category": prompt_stat.category,
                            "current_success_rate": success_rate,
                            "suggested_actions": [
                                "Add specific use cases",
                                "Include unique features",
                                "Emphasize competitive advantages"
                            ]
                        }
                    )
                    db.add(rec)
                    recommendations_created.append(rec.title)

        # 3. Competitor analysis recommendations
        competitor_data = db.query(
            Competitor.name,
            func.count(BrandMention.id).label("mentions")
        ).join(BrandMention).join(PromptExecution).join(Prompt).filter(
            Prompt.product_id == product_id,
            BrandMention.is_competitor == True,
            BrandMention.is_mentioned == True,
            PromptExecution.executed_at >= start_date
        ).group_by(Competitor.id, Competitor.name).order_by(func.count(BrandMention.id).desc()).limit(3).all()

        product_mentions = db.query(BrandMention).join(PromptExecution).join(Prompt).filter(
            Prompt.product_id == product_id,
            BrandMention.is_competitor == False,
            BrandMention.is_mentioned == True,
            PromptExecution.executed_at >= start_date
        ).count()

        if competitor_data and product_mentions > 0:
            top_competitor = competitor_data[0]
            if top_competitor.mentions > product_mentions:
                diff_percentage = ((top_competitor.mentions - product_mentions) / product_mentions * 100)

                rec = Recommendation(
                    product_id=product_id,
                    title=f"Competitive positioning against {top_competitor.name}",
                    description=f"{top_competitor.name} appears {diff_percentage:.0f}% more often than your product. "
                                f"Analyze their strategy and differentiate your positioning.",
                    category="competitive",
                    priority="high",
                    impact_score=9,
                    implementation_effort="high",
                    status="pending",
                    data={
                        "competitor": top_competitor.name,
                        "visibility_gap": diff_percentage,
                        "suggested_actions": [
                            f"Research why {top_competitor.name} is mentioned more",
                            "Identify unique differentiators",
                            "Create comparison content",
                            "Strengthen your unique value proposition"
                        ]
                    }
                )
                db.add(rec)
                recommendations_created.append(rec.title)

        # 4. Sentiment improvement recommendations
        negative_mentions = db.query(BrandMention).join(PromptExecution).join(Prompt).filter(
            Prompt.product_id == product_id,
            BrandMention.is_competitor == False,
            BrandMention.is_mentioned == True,
            BrandMention.sentiment_score < 0.3,
            PromptExecution.executed_at >= start_date
        ).count()

        total_mentions = db.query(BrandMention).join(PromptExecution).join(Prompt).filter(
            Prompt.product_id == product_id,
            BrandMention.is_competitor == False,
            BrandMention.is_mentioned == True,
            PromptExecution.executed_at >= start_date
        ).count()

        if total_mentions > 10:
            negative_percentage = (negative_mentions / total_mentions * 100)
            if negative_percentage > 20:
                rec = Recommendation(
                    product_id=product_id,
                    title="Address negative sentiment",
                    description=f"{negative_percentage:.1f}% of mentions have negative or neutral sentiment. "
                                f"Review common concerns and improve messaging.",
                    category="sentiment",
                    priority="high",
                    impact_score=8,
                    implementation_effort="medium",
                    status="pending",
                    data={
                        "negative_percentage": negative_percentage,
                        "total_mentions": total_mentions,
                        "suggested_actions": [
                            "Review negative sentiment contexts",
                            "Address common pain points",
                            "Highlight positive reviews and testimonials",
                            "Improve customer support visibility"
                        ]
                    }
                )
                db.add(rec)
                recommendations_created.append(rec.title)

        # 5. Content gap recommendations
        covered_categories = db.query(Prompt.category).filter(
            Prompt.product_id == product_id,
            Prompt.is_active == True
        ).distinct().all()

        covered = [c[0] for c in covered_categories if c[0]]
        recommended_categories = [
            "features", "use_cases", "comparison", "pricing",
            "alternatives", "benefits", "implementation"
        ]

        missing_categories = [cat for cat in recommended_categories if cat not in covered]

        if missing_categories:
            rec = Recommendation(
                product_id=product_id,
                title="Fill content gaps",
                description=f"You're missing prompts in {len(missing_categories)} important categories. "
                            f"Create content for: {', '.join(missing_categories[:3])}.",
                category="content",
                priority="medium",
                impact_score=6,
                implementation_effort="medium",
                status="pending",
                data={
                    "missing_categories": missing_categories,
                    "suggested_actions": [
                        f"Create prompts for {cat} category"
                        for cat in missing_categories[:5]
                    ]
                }
            )
            db.add(rec)
            recommendations_created.append(rec.title)

        # Commit all recommendations
        db.commit()

        logger.info(f"Generated {len(recommendations_created)} recommendations for product {product_id}")

        return {
            "product_id": product_id,
            "product_name": product.name,
            "recommendations_created": len(recommendations_created),
            "recommendations": recommendations_created,
            "completed_at": datetime.utcnow().isoformat()
        }

    except Exception as e:
        db.rollback()
        logger.error(f"Failed to generate recommendations for product {product_id}: {str(e)}")
        raise

    finally:
        db.close()


@celery_app.task(bind=True, name="workers.tasks.optimization.assess_ai_readiness")
def assess_ai_readiness(
    self,
    product_id: int,
    user_id: int
) -> Dict[str, Any]:
    """
    Assess product's AI readiness using website analysis.

    Uses Playwright to scrape and analyze the product website.

    Args:
        product_id: Product to assess
        user_id: User requesting assessment

    Returns:
        AI readiness assessment results
    """
    logger.info(f"Starting AI readiness assessment for product {product_id}")

    db = next(get_db_context())

    try:
        # Get product
        product = db.query(Product).filter(Product.id == product_id).first()
        if not product:
            raise ValueError(f"Product {product_id} not found")

        if not product.website_url:
            raise ValueError(f"Product {product_id} has no website URL configured")

        # Update progress
        if current_task:
            current_task.update_state(
                state="PROGRESS",
                meta={"current": 1, "total": 4, "status": "Fetching website content"}
            )

        # Scrape website using Playwright
        from playwright.sync_api import sync_playwright

        website_data = {}

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()

            try:
                # Navigate to website
                page.goto(product.website_url, wait_until="networkidle", timeout=30000)

                # Extract content
                website_data = {
                    "title": page.title(),
                    "description": page.locator('meta[name="description"]').get_attribute("content") or "",
                    "h1": page.locator("h1").all_inner_texts(),
                    "h2": page.locator("h2").all_inner_texts()[:5],  # First 5 H2s
                    "paragraphs": page.locator("p").all_inner_texts()[:10],  # First 10 paragraphs
                    "has_schema": bool(page.locator('script[type="application/ld+json"]').count()),
                    "meta_keywords": page.locator('meta[name="keywords"]').get_attribute("content") or "",
                    "og_title": page.locator('meta[property="og:title"]').get_attribute("content") or "",
                    "og_description": page.locator('meta[property="og:description"]').get_attribute("content") or ""
                }

            finally:
                browser.close()

        # Update progress
        if current_task:
            current_task.update_state(
                state="PROGRESS",
                meta={"current": 2, "total": 4, "status": "Analyzing content"}
            )

        # Analyze content quality
        content_score = 0
        content_findings = []
        content_strengths = []
        content_weaknesses = []

        # Check metadata
        if website_data["title"]:
            content_score += 15
            content_strengths.append("Has page title")
        else:
            content_weaknesses.append("Missing page title")

        if website_data["description"]:
            content_score += 15
            content_strengths.append("Has meta description")
        else:
            content_weaknesses.append("Missing meta description")

        # Check structured data
        if website_data["has_schema"]:
            content_score += 20
            content_strengths.append("Has structured data (Schema.org)")
        else:
            content_weaknesses.append("Missing structured data")
            content_findings.append("Add Schema.org markup to help AI understand your content")

        # Check headings
        if website_data["h1"]:
            content_score += 15
            content_strengths.append("Has H1 headings")
        else:
            content_weaknesses.append("Missing H1 headings")

        if len(website_data["h2"]) >= 3:
            content_score += 10
            content_strengths.append("Good heading structure")
        else:
            content_findings.append("Add more H2 headings for better content structure")

        # Check content depth
        total_text = " ".join(website_data["paragraphs"])
        word_count = len(total_text.split())

        if word_count > 300:
            content_score += 25
            content_strengths.append(f"Good content depth ({word_count} words)")
        elif word_count > 150:
            content_score += 15
            content_findings.append("Consider adding more detailed content")
        else:
            content_weaknesses.append("Insufficient content depth")
            content_findings.append("Add more detailed descriptions and use cases")

        # Update progress
        if current_task:
            current_task.update_state(
                state="PROGRESS",
                meta={"current": 3, "total": 4, "status": "Evaluating technical aspects"}
            )

        # Technical score
        technical_score = 0
        technical_findings = []
        technical_strengths = []
        technical_weaknesses = []

        # OpenGraph tags
        if website_data["og_title"] and website_data["og_description"]:
            technical_score += 30
            technical_strengths.append("Has OpenGraph metadata")
        else:
            technical_weaknesses.append("Missing OpenGraph metadata")
            technical_findings.append("Add OpenGraph tags for better social sharing")

        # Assume HTTPS if URL starts with https
        if product.website_url.startswith("https://"):
            technical_score += 20
            technical_strengths.append("Uses HTTPS")
        else:
            technical_weaknesses.append("Not using HTTPS")

        # Mobile-friendly (assumed for now)
        technical_score += 25
        technical_strengths.append("Assumed mobile-friendly")

        # Performance (assumed good for now)
        technical_score += 25
        technical_strengths.append("Assumed good performance")

        # Authority score (based on online presence)
        authority_score = 50  # Base score
        authority_findings = []
        authority_strengths = []
        authority_weaknesses = []

        # Check if product is mentioned in AI responses
        recent_mentions = db.query(BrandMention).join(PromptExecution).join(Prompt).filter(
            Prompt.product_id == product_id,
            BrandMention.is_competitor == False,
            BrandMention.is_mentioned == True,
            PromptExecution.executed_at >= datetime.utcnow() - timedelta(days=30)
        ).count()

        if recent_mentions > 20:
            authority_score += 30
            authority_strengths.append(f"Good AI platform presence ({recent_mentions} mentions)")
        elif recent_mentions > 10:
            authority_score += 15
            authority_findings.append("Moderate AI platform presence - continue building")
        else:
            authority_weaknesses.append("Low AI platform presence")
            authority_findings.append("Increase mentions through content and backlinks")

        # Sentiment analysis
        positive_mentions = db.query(BrandMention).join(PromptExecution).join(Prompt).filter(
            Prompt.product_id == product_id,
            BrandMention.is_competitor == False,
            BrandMention.is_mentioned == True,
            BrandMention.sentiment_score > 0.5,
            PromptExecution.executed_at >= datetime.utcnow() - timedelta(days=30)
        ).count()

        if positive_mentions > 10:
            authority_score += 20
            authority_strengths.append("Positive sentiment in AI responses")
        else:
            authority_findings.append("Work on building positive sentiment")

        # Calculate overall score
        overall_score = (content_score + technical_score + authority_score) / 3

        # Compile action items
        action_items = []

        # Priority action items from weaknesses
        if content_weaknesses:
            action_items.extend([
                {"priority": "high", "action": weakness}
                for weakness in content_weaknesses[:3]
            ])

        if technical_weaknesses:
            action_items.extend([
                {"priority": "high", "action": weakness}
                for weakness in technical_weaknesses[:2]
            ])

        # Add findings as medium priority
        action_items.extend([
            {"priority": "medium", "action": finding}
            for finding in (content_findings + technical_findings + authority_findings)[:5]
        ])

        # Update progress
        if current_task:
            current_task.update_state(
                state="PROGRESS",
                meta={"current": 4, "total": 4, "status": "Saving results"}
            )

        # Create AI readiness result
        readiness = AIReadinessResult(
            product_id=product_id,
            overall_score=round(overall_score, 2),
            content_score=content_score,
            technical_score=technical_score,
            authority_score=authority_score,
            findings={
                "content": content_findings,
                "technical": technical_findings,
                "authority": authority_findings
            },
            strengths={
                "content": content_strengths,
                "technical": technical_strengths,
                "authority": authority_strengths
            },
            weaknesses={
                "content": content_weaknesses,
                "technical": technical_weaknesses,
                "authority": authority_weaknesses
            },
            action_items=action_items,
            assessed_at=datetime.utcnow()
        )
        db.add(readiness)
        db.commit()
        db.refresh(readiness)

        logger.info(f"AI readiness assessment completed for product {product_id}: {overall_score:.1f}/100")

        return {
            "product_id": product_id,
            "product_name": product.name,
            "overall_score": overall_score,
            "content_score": content_score,
            "technical_score": technical_score,
            "authority_score": authority_score,
            "assessment_id": readiness.id,
            "completed_at": datetime.utcnow().isoformat()
        }

    except Exception as e:
        db.rollback()
        logger.error(f"AI readiness assessment failed for product {product_id}: {str(e)}")
        raise

    finally:
        db.close()
