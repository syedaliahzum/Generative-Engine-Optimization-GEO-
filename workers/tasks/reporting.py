"""
Reporting and analytics tasks for MetricAI.

Generates reports, insights, and recommendations based on tracking data.
"""

from typing import Dict, Any, List, Optional
from datetime import datetime, date, timedelta
from io import BytesIO
import json

from celery import current_task
from workers.celery_config import celery_app
from sqlalchemy import func, and_, or_
from sqlalchemy.orm import Session

from api.database import get_db_context
from api.models import (
    Product, Organization, User, PromptExecution,
    BrandMention, VisibilityMetrics, SentimentAnalysis,
    Recommendation, Competitor
)
from api.core.cache import CacheService
from api.services.ai.openai_service import OpenAIService
from shared.config import settings

import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter, A4
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch

import logging
logger = logging.getLogger(__name__)


class ReportGenerator:
    """Generate various types of reports."""

    def __init__(self):
        self.cache = CacheService()
        self.styles = getSampleStyleSheet()

    async def generate_visibility_report(
        self,
        product_id: int,
        start_date: date,
        end_date: date,
        db: Session
    ) -> Dict[str, Any]:
        """Generate visibility report for a product."""
        # Get product
        product = db.query(Product).filter(Product.id == product_id).first()
        if not product:
            raise ValueError(f"Product {product_id} not found")

        # Get metrics
        metrics = db.query(VisibilityMetrics).filter(
            VisibilityMetrics.product_id == product_id,
            VisibilityMetrics.date >= start_date,
            VisibilityMetrics.date <= end_date
        ).order_by(VisibilityMetrics.date).all()

        # Calculate aggregate statistics
        total_prompts = sum(m.total_prompts for m in metrics)
        total_mentions = sum(m.mentions_count for m in metrics)
        visibility_rate = (total_mentions / total_prompts * 100) if total_prompts > 0 else 0

        # Platform breakdown
        platform_stats = {}
        for metric in metrics:
            if metric.platform not in platform_stats:
                platform_stats[metric.platform] = {
                    "prompts": 0,
                    "mentions": 0,
                    "first_position": 0,
                    "top3": 0
                }

            platform_stats[metric.platform]["prompts"] += metric.total_prompts
            platform_stats[metric.platform]["mentions"] += metric.mentions_count
            platform_stats[metric.platform]["first_position"] += metric.first_position_count
            platform_stats[metric.platform]["top3"] += metric.top3_count

        # Sentiment analysis
        positive_total = sum(m.positive_mentions for m in metrics)
        negative_total = sum(m.negative_mentions for m in metrics)
        neutral_total = sum(m.neutral_mentions for m in metrics)

        # Trend analysis
        daily_visibility = []
        for metric in metrics:
            daily_rate = (metric.mentions_count / metric.total_prompts * 100) if metric.total_prompts > 0 else 0
            daily_visibility.append({
                "date": metric.date.isoformat(),
                "platform": metric.platform,
                "visibility": daily_rate,
                "mentions": metric.mentions_count
            })

        return {
            "product_id": product_id,
            "product_name": product.name,
            "period": {
                "start": start_date.isoformat(),
                "end": end_date.isoformat(),
                "days": (end_date - start_date).days + 1
            },
            "summary": {
                "total_prompts": total_prompts,
                "total_mentions": total_mentions,
                "visibility_rate": round(visibility_rate, 2),
                "average_daily_mentions": round(total_mentions / ((end_date - start_date).days + 1), 2)
            },
            "platform_breakdown": platform_stats,
            "sentiment": {
                "positive": positive_total,
                "negative": negative_total,
                "neutral": neutral_total,
                "sentiment_score": round((positive_total - negative_total) / (positive_total + negative_total + neutral_total) if (positive_total + negative_total + neutral_total) > 0 else 0, 2)
            },
            "daily_trend": daily_visibility,
            "generated_at": datetime.utcnow().isoformat()
        }

    def generate_pdf_report(
        self,
        report_data: Dict[str, Any],
        output_path: Optional[str] = None
    ) -> bytes:
        """Generate PDF report from data."""
        # Create PDF buffer
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter)
        story = []

        # Title
        title = Paragraph(
            f"Visibility Report: {report_data['product_name']}",
            self.styles['Title']
        )
        story.append(title)
        story.append(Spacer(1, 0.3 * inch))

        # Period
        period_text = Paragraph(
            f"Period: {report_data['period']['start']} to {report_data['period']['end']}",
            self.styles['Heading2']
        )
        story.append(period_text)
        story.append(Spacer(1, 0.2 * inch))

        # Summary section
        summary = report_data['summary']
        summary_data = [
            ['Metric', 'Value'],
            ['Total Prompts Executed', str(summary['total_prompts'])],
            ['Total Mentions', str(summary['total_mentions'])],
            ['Visibility Rate', f"{summary['visibility_rate']}%"],
            ['Avg Daily Mentions', str(summary['average_daily_mentions'])]
        ]

        summary_table = Table(summary_data, colWidths=[3 * inch, 2 * inch])
        summary_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 12),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
            ('GRID', (0, 0), (-1, -1), 1, colors.black)
        ]))
        story.append(summary_table)
        story.append(Spacer(1, 0.3 * inch))

        # Platform breakdown
        if report_data['platform_breakdown']:
            platform_header = Paragraph('Platform Performance', self.styles['Heading2'])
            story.append(platform_header)

            platform_data = [['Platform', 'Mentions', 'Visibility', 'Top 3', '#1 Position']]
            for platform, stats in report_data['platform_breakdown'].items():
                visibility = (stats['mentions'] / stats['prompts'] * 100) if stats['prompts'] > 0 else 0
                platform_data.append([
                    platform,
                    str(stats['mentions']),
                    f"{visibility:.1f}%",
                    str(stats['top3']),
                    str(stats['first_position'])
                ])

            platform_table = Table(platform_data)
            platform_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, 0), 10),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                ('BACKGROUND', (0, 1), (-1, -1), colors.lightgrey),
                ('GRID', (0, 0), (-1, -1), 1, colors.black)
            ]))
            story.append(platform_table)
            story.append(Spacer(1, 0.3 * inch))

        # Sentiment analysis
        sentiment = report_data['sentiment']
        sentiment_header = Paragraph('Sentiment Analysis', self.styles['Heading2'])
        story.append(sentiment_header)

        sentiment_data = [
            ['Sentiment', 'Count', 'Percentage'],
            ['Positive', str(sentiment['positive']), f"{sentiment['positive'] / (sentiment['positive'] + sentiment['negative'] + sentiment['neutral']) * 100:.1f}%" if (sentiment['positive'] + sentiment['negative'] + sentiment['neutral']) > 0 else "0%"],
            ['Negative', str(sentiment['negative']), f"{sentiment['negative'] / (sentiment['positive'] + sentiment['negative'] + sentiment['neutral']) * 100:.1f}%" if (sentiment['positive'] + sentiment['negative'] + sentiment['neutral']) > 0 else "0%"],
            ['Neutral', str(sentiment['neutral']), f"{sentiment['neutral'] / (sentiment['positive'] + sentiment['negative'] + sentiment['neutral']) * 100:.1f}%" if (sentiment['positive'] + sentiment['negative'] + sentiment['neutral']) > 0 else "0%"]
        ]

        sentiment_table = Table(sentiment_data, colWidths=[2 * inch, 2 * inch, 2 * inch])
        sentiment_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 10),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, 1), (-1, -1), colors.lightblue),
            ('GRID', (0, 0), (-1, -1), 1, colors.black)
        ]))
        story.append(sentiment_table)

        # Build PDF
        doc.build(story)
        pdf_bytes = buffer.getvalue()
        buffer.close()

        # Save to file if path provided
        if output_path:
            with open(output_path, 'wb') as f:
                f.write(pdf_bytes)

        return pdf_bytes


@celery_app.task(bind=True, name="workers.tasks.reporting.generate_daily_report")
def generate_daily_report(
    self,
    product_id: int,
    date_override: Optional[str] = None
) -> Dict[str, Any]:
    """
    Generate daily visibility report for a product.

    Args:
        product_id: Product ID
        date_override: Optional date override (YYYY-MM-DD)

    Returns:
        Daily report data
    """
    db = next(get_db_context())
    generator = ReportGenerator()

    try:
        # Determine report date
        if date_override:
            report_date = datetime.strptime(date_override, "%Y-%m-%d").date()
        else:
            report_date = date.today() - timedelta(days=1)  # Yesterday

        logger.info(f"Generating daily report for product {product_id} on {report_date}")

        # Run async report generation
        async def generate():
            return await generator.generate_visibility_report(
                product_id=product_id,
                start_date=report_date,
                end_date=report_date,
                db=db
            )

        # Execute async function
        import asyncio
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        try:
            report_data = loop.run_until_complete(generate())
        finally:
            loop.close()

        # Add daily-specific insights
        product = db.query(Product).filter(Product.id == product_id).first()

        # Compare to previous day
        previous_date = report_date - timedelta(days=1)
        previous_metrics = db.query(VisibilityMetrics).filter(
            VisibilityMetrics.product_id == product_id,
            VisibilityMetrics.date == previous_date
        ).all()

        if previous_metrics:
            prev_mentions = sum(m.mentions_count for m in previous_metrics)
            curr_mentions = report_data['summary']['total_mentions']
            change = ((curr_mentions - prev_mentions) / prev_mentions * 100) if prev_mentions > 0 else 0

            report_data['daily_comparison'] = {
                "previous_mentions": prev_mentions,
                "current_mentions": curr_mentions,
                "change_percentage": round(change, 2),
                "trend": "up" if change > 0 else "down" if change < 0 else "stable"
            }

        logger.info(f"Daily report generated for product {product_id}")
        return report_data

    except Exception as e:
        logger.error(f"Failed to generate daily report: {str(e)}")
        raise

    finally:
        db.close()


@celery_app.task(bind=True, name="workers.tasks.reporting.generate_weekly_report")
def generate_weekly_report(
    self,
    organization_id: int,
    week_offset: int = 0
) -> Dict[str, Any]:
    """
    Generate weekly report for all products in an organization.

    Args:
        organization_id: Organization ID
        week_offset: Number of weeks to offset (0 = current week)

    Returns:
        Weekly report data
    """
    db = next(get_db_context())
    generator = ReportGenerator()

    try:
        # Calculate week dates
        today = date.today()
        week_start = today - timedelta(days=today.weekday() + 7 * week_offset)
        week_end = week_start + timedelta(days=6)

        logger.info(f"Generating weekly report for org {organization_id}: {week_start} to {week_end}")

        # Get all products
        products = db.query(Product).filter(
            Product.organization_id == organization_id,
            Product.is_active == True
        ).all()

        organization_report = {
            "organization_id": organization_id,
            "week": {
                "start": week_start.isoformat(),
                "end": week_end.isoformat(),
                "number": week_start.isocalendar()[1]
            },
            "products": [],
            "summary": {
                "total_products": len(products),
                "total_mentions": 0,
                "average_visibility": 0,
                "top_performer": None,
                "needs_attention": []
            }
        }

        visibility_scores = []

        # Generate report for each product
        async def generate_all():
            reports = []
            for product in products:
                report = await generator.generate_visibility_report(
                    product_id=product.id,
                    start_date=week_start,
                    end_date=week_end,
                    db=db
                )
                reports.append(report)
            return reports

        # Execute async function
        import asyncio
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        try:
            product_reports = loop.run_until_complete(generate_all())
        finally:
            loop.close()

        # Process reports
        for report in product_reports:
            organization_report["products"].append({
                "id": report["product_id"],
                "name": report["product_name"],
                "visibility_rate": report["summary"]["visibility_rate"],
                "mentions": report["summary"]["total_mentions"],
                "sentiment_score": report["sentiment"]["sentiment_score"]
            })

            organization_report["summary"]["total_mentions"] += report["summary"]["total_mentions"]
            visibility_scores.append(report["summary"]["visibility_rate"])

            # Check if needs attention (low visibility)
            if report["summary"]["visibility_rate"] < 10:
                organization_report["summary"]["needs_attention"].append({
                    "product_name": report["product_name"],
                    "visibility": report["summary"]["visibility_rate"],
                    "reason": "Low visibility"
                })

        # Calculate averages and identify top performer
        if visibility_scores:
            organization_report["summary"]["average_visibility"] = round(
                sum(visibility_scores) / len(visibility_scores), 2
            )

            # Find top performer
            top_product = max(product_reports, key=lambda x: x["summary"]["visibility_rate"])
            organization_report["summary"]["top_performer"] = {
                "name": top_product["product_name"],
                "visibility": top_product["summary"]["visibility_rate"]
            }

        logger.info(f"Weekly report generated for organization {organization_id}")
        return organization_report

    except Exception as e:
        logger.error(f"Failed to generate weekly report: {str(e)}")
        raise

    finally:
        db.close()


@celery_app.task(bind=True, name="workers.tasks.reporting.generate_competitive_analysis")
def generate_competitive_analysis(
    self,
    product_id: int,
    days: int = 30
) -> Dict[str, Any]:
    """
    Generate competitive analysis report.

    Args:
        product_id: Product ID
        days: Number of days to analyze

    Returns:
        Competitive analysis data
    """
    db = next(get_db_context())

    try:
        # Get product and competitors
        product = db.query(Product).filter(Product.id == product_id).first()
        if not product:
            raise ValueError(f"Product {product_id} not found")

        competitors = product.competitors
        if not competitors:
            return {
                "product_id": product_id,
                "product_name": product.name,
                "message": "No competitors configured for analysis"
            }

        # Date range
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)

        # Analyze product performance
        product_mentions = db.query(
            func.count(BrandMention.id).label("count"),
            func.avg(BrandMention.sentiment_score).label("avg_sentiment"),
            func.avg(BrandMention.position).label("avg_position")
        ).join(PromptExecution).filter(
            BrandMention.brand_name == product.name,
            BrandMention.is_competitor == False,
            BrandMention.is_mentioned == True,
            PromptExecution.executed_at >= start_date
        ).first()

        analysis = {
            "product_id": product_id,
            "product_name": product.name,
            "period_days": days,
            "product_performance": {
                "mentions": product_mentions.count if product_mentions else 0,
                "avg_sentiment": float(product_mentions.avg_sentiment) if product_mentions and product_mentions.avg_sentiment else 0,
                "avg_position": float(product_mentions.avg_position) if product_mentions and product_mentions.avg_position else None
            },
            "competitors": [],
            "market_position": None,
            "recommendations": []
        }

        # Analyze each competitor
        competitor_mentions_total = 0
        for competitor in competitors:
            comp_mentions = db.query(
                func.count(BrandMention.id).label("count"),
                func.avg(BrandMention.sentiment_score).label("avg_sentiment"),
                func.avg(BrandMention.position).label("avg_position")
            ).join(PromptExecution).filter(
                BrandMention.competitor_id == competitor.id,
                BrandMention.is_mentioned == True,
                PromptExecution.executed_at >= start_date
            ).first()

            comp_data = {
                "id": competitor.id,
                "name": competitor.name,
                "mentions": comp_mentions.count if comp_mentions else 0,
                "avg_sentiment": float(comp_mentions.avg_sentiment) if comp_mentions and comp_mentions.avg_sentiment else 0,
                "avg_position": float(comp_mentions.avg_position) if comp_mentions and comp_mentions.avg_position else None
            }
            analysis["competitors"].append(comp_data)
            competitor_mentions_total += comp_data["mentions"]

        # Calculate market position
        total_market_mentions = analysis["product_performance"]["mentions"] + competitor_mentions_total
        if total_market_mentions > 0:
            market_share = (analysis["product_performance"]["mentions"] / total_market_mentions) * 100
            analysis["market_position"] = {
                "share_of_voice": round(market_share, 2),
                "rank": 1 + sum(
                    1 for c in analysis["competitors"]
                    if c["mentions"] > analysis["product_performance"]["mentions"]
                ),
                "total_competitors": len(competitors)
            }

            # Generate recommendations
            if market_share < 20:
                analysis["recommendations"].append({
                    "priority": "high",
                    "category": "visibility",
                    "message": "Your share of voice is below 20%. Consider increasing content and prompt optimization."
                })

            # Check sentiment
            if analysis["product_performance"]["avg_sentiment"] < 0:
                analysis["recommendations"].append({
                    "priority": "high",
                    "category": "sentiment",
                    "message": "Negative average sentiment detected. Review product messaging and address concerns."
                })

            # Position analysis
            if analysis["product_performance"]["avg_position"] and analysis["product_performance"]["avg_position"] > 3:
                analysis["recommendations"].append({
                    "priority": "medium",
                    "category": "ranking",
                    "message": "Average position is below top 3. Optimize content for better AI visibility."
                })

        logger.info(f"Competitive analysis generated for product {product_id}")
        return analysis

    except Exception as e:
        logger.error(f"Failed to generate competitive analysis: {str(e)}")
        raise

    finally:
        db.close()


@celery_app.task(bind=True, name="workers.tasks.reporting.generate_insights")
def generate_insights(
    self,
    product_id: int
) -> Dict[str, Any]:
    """
    Generate AI-powered insights and recommendations.

    Args:
        product_id: Product ID

    Returns:
        Insights and recommendations
    """
    db = next(get_db_context())

    try:
        # Get recent performance data
        end_date = date.today()
        start_date = end_date - timedelta(days=30)

        metrics = db.query(VisibilityMetrics).filter(
            VisibilityMetrics.product_id == product_id,
            VisibilityMetrics.date >= start_date
        ).all()

        if not metrics:
            return {
                "product_id": product_id,
                "message": "Insufficient data for insights generation"
            }

        # Prepare data for AI analysis
        performance_data = {
            "total_mentions": sum(m.mentions_count for m in metrics),
            "total_prompts": sum(m.total_prompts for m in metrics),
            "visibility_trend": [],
            "platform_performance": {},
            "sentiment_breakdown": {
                "positive": sum(m.positive_mentions for m in metrics),
                "negative": sum(m.negative_mentions for m in metrics),
                "neutral": sum(m.neutral_mentions for m in metrics)
            }
        }

        # Calculate daily visibility trend
        for metric in sorted(metrics, key=lambda x: x.date):
            visibility = (metric.mentions_count / metric.total_prompts * 100) if metric.total_prompts > 0 else 0
            performance_data["visibility_trend"].append({
                "date": metric.date.isoformat(),
                "visibility": visibility
            })

        # Use OpenAI to generate insights
        openai_service = OpenAIService()

        prompt = f"""
        Analyze the following brand visibility performance data and provide actionable insights:

        Performance Data:
        {json.dumps(performance_data, indent=2)}

        Please provide:
        1. Key performance trends (improving, declining, stable)
        2. Platform-specific recommendations
        3. Sentiment analysis insights
        4. 3-5 specific action items to improve visibility
        5. Competitive positioning suggestions

        Format as JSON with sections: trends, recommendations, action_items
        """

        # Run async OpenAI call
        import asyncio
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        try:
            ai_response = loop.run_until_complete(
                openai_service.generate_completion(prompt, max_tokens=1000)
            )
        finally:
            loop.close()

        # Parse AI insights
        try:
            insights = json.loads(ai_response["content"])
        except:
            insights = {
                "raw_insights": ai_response["content"],
                "parsing_error": "Could not parse AI response as JSON"
            }

        # Store recommendations in database
        product = db.query(Product).filter(Product.id == product_id).first()
        if product and isinstance(insights, dict) and "action_items" in insights:
            for item in insights.get("action_items", [])[:5]:
                recommendation = Recommendation(
                    product_id=product_id,
                    category="ai_generated",
                    priority="medium",
                    title=item.get("title", "Recommendation"),
                    description=item.get("description", ""),
                    impact_score=item.get("impact_score", 5),
                    is_active=True
                )
                db.add(recommendation)
            db.commit()

        logger.info(f"Insights generated for product {product_id}")

        return {
            "product_id": product_id,
            "period": {
                "start": start_date.isoformat(),
                "end": end_date.isoformat()
            },
            "performance_summary": performance_data,
            "ai_insights": insights,
            "generated_at": datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"Failed to generate insights: {str(e)}")
        raise

    finally:
        db.close()