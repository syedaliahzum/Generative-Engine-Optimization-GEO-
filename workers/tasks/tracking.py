"""
Tracking tasks for MetricAI.

Handles visibility tracking across AI platforms using official APIs.
"""

import asyncio
from typing import List, Dict, Any, Optional
from datetime import datetime, date
from celery import current_task
from celery.exceptions import SoftTimeLimitExceeded
from workers.celery_config import celery_app
from sqlalchemy.orm import Session

from api.database import get_db_context
from api.models import (
    Product, Prompt, PromptExecution, BrandMention,
    VisibilityMetrics, SentimentAnalysis, Competitor
)
from api.services.ai.web_augmented_orchestrator import WebAugmentedOrchestrator, get_web_augmented_orchestrator
from api.services.ai.base import AIProvider
from api.services.nlp.mention_extractor import MentionExtractor
from api.services.nlp.sentiment_analyzer import SentimentAnalyzer
from api.core.cache import CacheService
from shared.config import settings

import logging
logger = logging.getLogger(__name__)

def get_db():
    """Helper to get database session from context manager"""
    return get_db_context().__enter__()


@celery_app.task(
    bind=True,
    name="workers.tasks.tracking.track_product_visibility",
    time_limit=600,  # Hard timeout: 10 minutes (kills the task)
    soft_time_limit=540,  # Soft timeout: 9 minutes (raises exception for graceful cleanup)
    max_retries=0  # Don't auto-retry on failure
)
def track_product_visibility(
    self,
    product_id: int,
    platforms: Optional[List[str]],
    prompt_ids: List[int],
    user_id: int
) -> Dict[str, Any]:
    """
    Track product visibility across AI platforms.

    Args:
        product_id: Product to track
        platforms: List of AI platforms to query (None = use defaults)
        prompt_ids: List of prompt IDs to execute
        user_id: User initiating the tracking

    Returns:
        Tracking results summary
    """
    logger.info("=" * 80)
    logger.info(f"TASK STARTED: track_product_visibility")
    logger.info(f"Product ID: {product_id}")
    logger.info(f"Platforms: {platforms}")
    logger.info(f"Prompt IDs: {prompt_ids}")
    logger.info(f"User ID: {user_id}")
    logger.info(f"Task ID: {self.request.id if self.request else 'N/A'}")
    logger.info("=" * 80)

    # Get database session
    logger.info("Connecting to database...")
    db = get_db()
    logger.info("Database connected successfully")

    try:
        # Get product and prompts
        product = db.query(Product).filter(Product.id == product_id).first()
        if not product:
            raise ValueError(f"Product {product_id} not found")

        # Set default platforms if None
        if platforms is None:
            platforms = ["openai", "perplexity"]  # Default platforms
            logger.info(f"No platforms specified, using defaults: {platforms}")

        # Check if this is an anonymous product - limit platforms to save costs
        if product.is_anonymous and platforms:
            original_platforms = platforms.copy()
            platforms = platforms[:2]  # Limit to first 2 platforms for anonymous
            logger.info(f"Anonymous product detected - limiting platforms from {original_platforms} to {platforms}")

        # If prompt_ids is empty, get all active prompts for this product
        if not prompt_ids:
            prompts = db.query(Prompt).filter(
                Prompt.product_id == product_id,
                Prompt.is_active == True
            ).all()
        else:
            prompts = db.query(Prompt).filter(Prompt.id.in_(prompt_ids)).all()

        if not prompts:
            raise ValueError(f"No active prompts found for product {product_id}")

        # Get competitors
        competitors = product.competitors
        competitor_names = [c.name for c in competitors]

        # CRITICAL: Use web-augmented orchestrator for accurate tracking
        # Without web search, LLM APIs are useless for new/small brands
        orchestrator = get_web_augmented_orchestrator()
        mention_extractor = MentionExtractor()
        sentiment_analyzer = SentimentAnalyzer()

        # Get scraped website data if available
        scraped_data = None
        if product.domain:
            cache_manager = CacheService()
            cache_key = f"scrape:{product.domain}"

            # Try to get cached scrape data
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                scraped_data = loop.run_until_complete(cache_manager.get(cache_key))
            finally:
                loop.close()

        # Prepare brand names (include variations)
        brand_names = [product.name]
        if product.domain:
            brand_names.append(product.domain.replace("https://", "").replace("http://", "").replace("www.", ""))

        logger.info(f"Tracking with web search enabled. Brands: {brand_names}, Competitors: {competitor_names}")

        # Track progress
        total_tasks = len(prompts) * len(platforms)
        completed_tasks = 0
        results = {
            "executions": [],
            "mentions": 0,
            "platforms_analyzed": set(),
            "errors": []
        }

        # Execute prompts on each platform
        for prompt in prompts:
            # Fill template with product name
            # Fix: Use prompt.text instead of prompt.template
            prompt_text = getattr(prompt, 'text', getattr(prompt, 'template', ''))
            if not prompt_text:
                logger.error(f"Prompt {prompt.id} has no text or template field!")
                continue

            filled_prompt = prompt_text.replace("{product_name}", product.name)
            filled_prompt = filled_prompt.replace("{brand}", product.name)

            logger.info(f"Executing prompt ID {prompt.id} with WEB SEARCH")
            logger.info(f"Prompt text: {filled_prompt[:100]}...")
            logger.info(f"Platforms: {platforms}")

            # Convert platform names to AIProvider enums
            platform_enums = []
            for platform_name in platforms:
                try:
                    if platform_name.lower() == "chatgpt" or platform_name.lower() == "openai":
                        platform_enums.append(AIProvider.OPENAI)
                    elif platform_name.lower() == "claude":
                        platform_enums.append(AIProvider.CLAUDE)
                    elif platform_name.lower() == "gemini":
                        platform_enums.append(AIProvider.GEMINI)
                    elif platform_name.lower() == "perplexity":
                        platform_enums.append(AIProvider.PERPLEXITY)
                    else:
                        logger.warning(f"Unknown platform: {platform_name}, skipping")
                except Exception as e:
                    logger.error(f"Error converting platform {platform_name}: {e}")

            if not platform_enums:
                logger.error(f"No valid platforms found in {platforms}")
                continue

            # Run async orchestrator with WEB SEARCH in sync context
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

            try:
                # CRITICAL: Use web-augmented execution
                platform_results = loop.run_until_complete(
                    orchestrator.execute_with_web_search(
                        prompt=filled_prompt,
                        brand_names=brand_names,
                        competitor_names=competitor_names,
                        platforms=platform_enums,
                        scraped_website_data=scraped_data
                    )
                )
            finally:
                loop.close()

            # Process each platform response
            for platform_enum, response in platform_results.items():
                completed_tasks += 1

                # Convert enum to string
                platform_name = platform_enum.value

                # Update progress
                if current_task:
                    current_task.update_state(
                        state="PROGRESS",
                        meta={
                            "current": completed_tasks,
                            "total": total_tasks,
                            "progress": (completed_tasks / total_tasks) * 100
                        }
                    )

                # Check if response is successful
                if not response.is_successful or response.error:
                    results["errors"].append({
                        "platform": platform_name,
                        "prompt": prompt.text[:100],  # First 100 chars of prompt text
                        "error": response.error or "Unknown error"
                    })
                    logger.error(f"Error on {platform_name}: {response.error}")
                    continue

                # Create prompt execution record
                import json
                execution = PromptExecution(
                    prompt_id=prompt.id,
                    platform=platform_name,
                    raw_response=response.raw_response,
                    processing_time_ms=response.processing_time_ms,
                    token_usage=json.dumps(response.token_usage) if response.token_usage else None,
                    model_used=getattr(response, 'model_used', None),
                    status="completed",
                    executed_at=datetime.utcnow(),
                    completed_at=datetime.utcnow()
                )
                db.add(execution)
                db.flush()

                # Extract brand mentions - returns List[BrandMention objects]
                mentions_list = mention_extractor.extract_mentions(
                    text=response.raw_response,
                    brand_names=brand_names,  # Use all brand name variations
                    competitor_names=competitor_names
                )

                # Process each mention found
                for mention_obj in mentions_list:
                    # Analyze sentiment
                    sentiment_score = None
                    sentiment_label = None
                    confidence = 0.0

                    if mention_obj.context:
                        # Use correct method name: analyze_sentiment (not analyze)
                        # Returns SentimentResult object (not dict)
                        sentiment_result = sentiment_analyzer.analyze_sentiment(mention_obj.context)
                        sentiment_score = sentiment_result.sentiment_score  # attribute access
                        sentiment_label = sentiment_result.sentiment  # attribute access
                        confidence = sentiment_result.confidence  # attribute access

                    # Determine if this is our brand or a competitor
                    is_competitor = not mention_obj.is_our_brand

                    # Find competitor ID if applicable
                    competitor_id = None
                    if is_competitor:
                        competitor = next((c for c in competitors if c.name == mention_obj.brand_name), None)
                        if competitor:
                            competitor_id = competitor.id
                    else:
                        # Count our brand mentions
                        results["mentions"] += 1

                    # Create brand mention record
                    from api.models.analysis import BrandMention as BrandMentionModel
                    brand_mention = BrandMentionModel(
                        execution_id=execution.id,
                        brand_name=mention_obj.brand_name,
                        product_id=product.id if not is_competitor else None,
                        competitor_id=competitor_id if is_competitor else None,
                        position=mention_obj.position,
                        context=mention_obj.context,
                        full_sentence=mention_obj.full_sentence,
<<<<<<< HEAD
                        confidence_score=mention_obj.confidence_score,
                        sentiment_score=sentiment_score  # Store sentiment for quick access
=======
                        confidence_score=mention_obj.confidence_score
>>>>>>> 46604a6094a975c0919e36969a26de444c414cb2
                    )
                    db.add(brand_mention)
                    db.flush()  # Flush to get the brand_mention.id

                    # Create sentiment analysis record if we have a score
                    if sentiment_score is not None and sentiment_label:
                        from api.models.analysis import SentimentAnalysis
                        sentiment = SentimentAnalysis(
                            mention_id=brand_mention.id,  # Use mention_id, not execution_id
                            sentiment=sentiment_label,    # Use 'sentiment', not 'sentiment_label'
                            sentiment_score=sentiment_score,
                            positive_score=max(0.0, sentiment_score) if sentiment_label == 'positive' else 0.0,
                            negative_score=abs(min(0.0, sentiment_score)) if sentiment_label == 'negative' else 0.0,
                            neutral_score=0.5 if sentiment_label == 'neutral' else 0.0
                        )
                        db.add(sentiment)

                results["platforms_analyzed"].add(platform_name)
                results["executions"].append(execution.id)

        # Update visibility metrics
        update_visibility_metrics(db, product_id, list(results["platforms_analyzed"]))

        # Commit all changes
        db.commit()

        logger.info(f"Tracking completed for product {product_id}: {results['mentions']} mentions found")

        return {
            "product_id": product_id,
            "executions": len(results["executions"]),
            "mentions": results["mentions"],
            "platforms": list(results["platforms_analyzed"]),
            "errors": results["errors"],
            "completed_at": datetime.utcnow().isoformat()
        }

    except SoftTimeLimitExceeded:
        # Task exceeded soft time limit (9 minutes) - graceful cleanup
        db.rollback()
        logger.error(f"Task TIMEOUT for product {product_id} - exceeded 9 minutes soft limit")

        # Update product to indicate timeout
        product.last_checked_at = datetime.utcnow()
        db.commit()

        # Return failure result
        return {
            "product_id": product_id,
            "status": "timeout",
            "error": "Analysis timed out after 9 minutes. Please try again with fewer platforms or prompts.",
            "completed_at": datetime.utcnow().isoformat()
        }

    except Exception as e:
        db.rollback()
        logger.error(f"Tracking failed for product {product_id}: {str(e)}", exc_info=True)

        # Update product to indicate failure
        product.last_checked_at = datetime.utcnow()
        db.commit()

        # Return failure result
        return {
            "product_id": product_id,
            "status": "failed",
            "error": str(e),
            "completed_at": datetime.utcnow().isoformat()
        }

    finally:
        db.close()


@celery_app.task(bind=True, name="workers.tasks.tracking.execute_single_prompt")
def execute_single_prompt(
    self,
    prompt_id: int,
    platforms: List[str],
    user_id: int
) -> Dict[str, Any]:
    """
    Execute a single prompt on specified platforms.

    Args:
        prompt_id: Prompt to execute
        platforms: List of AI platforms
        user_id: User initiating the execution

    Returns:
        Execution results
    """
    logger.info("=" * 80)
    logger.info(f"TASK STARTED: execute_single_prompt")
    logger.info(f"Prompt ID: {prompt_id}")
    logger.info(f"Platforms: {platforms}")
    logger.info(f"User ID: {user_id}")
    logger.info(f"Task ID: {self.request.id if self.request else 'N/A'}")
    logger.info("=" * 80)

    db = get_db()
    logger.info("Database connected for execute_single_prompt")

    try:
        # Get prompt and product
        prompt = db.query(Prompt).filter(Prompt.id == prompt_id).first()
        if not prompt:
            raise ValueError(f"Prompt {prompt_id} not found")

        product = prompt.product
    finally:
        db.close()

    # Since we're already in a Celery task, we can't use blocking .get()
    # Instead, trigger the subtask asynchronously and return the async result
    result = track_product_visibility.apply_async(
        kwargs={
            'product_id': product.id,
            'platforms': platforms,
            'prompt_ids': [prompt_id],
            'user_id': user_id
        }
    )

    logger.info(f"Delegated to track_product_visibility task: {result.id}")

    # Return the task ID so the caller can check status
    return {
        "status": "delegated",
        "task_id": result.id,
        "message": f"Tracking task {result.id} started for product {product.id}"
    }


@celery_app.task(bind=True, name="workers.tasks.tracking.execute_batch_prompts")
def execute_batch_prompts(
    self,
    product_id: int,
    prompt_ids: List[int],
    platforms: List[str],
    user_id: int
) -> Dict[str, Any]:
    """
    Execute multiple prompts in batch.

    Args:
        product_id: Product ID
        prompt_ids: List of prompt IDs
        platforms: List of AI platforms
        user_id: User initiating the execution

    Returns:
        Batch execution results
    """
    return track_product_visibility(
        self,
        product_id=product_id,
        platforms=platforms,
        prompt_ids=prompt_ids,
        user_id=user_id
    )


def update_visibility_metrics(db: Session, product_id: int, platforms: List[str]):
    """
    Update or create visibility metrics for today with quality-adjusted scoring.

    Args:
        db: Database session
        product_id: Product ID
        platforms: List of platforms analyzed
    """
    from api.services.nlp.context_quality_analyzer import ContextQualityAnalyzer, MentionQuality

    today = date.today()
    quality_analyzer = ContextQualityAnalyzer()

    # Get product for brand name
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        logger.error(f"Product {product_id} not found")
        return

    brand_names = [product.name, product.domain]
    if product.domain and '.' in product.domain:
        # Add domain without extension as a variant
        brand_names.append(product.domain.split('.')[0])

    for platform in platforms:
        # Get or create metric for today
        metric = db.query(VisibilityMetrics).filter(
            VisibilityMetrics.product_id == product_id,
            VisibilityMetrics.platform == platform,
            VisibilityMetrics.date == today
        ).first()

        if not metric:
            metric = VisibilityMetrics(
                product_id=product_id,
                platform=platform,
                date=today
            )
            db.add(metric)

        # Calculate metrics from executions
        executions = db.query(PromptExecution).join(Prompt).filter(
            Prompt.product_id == product_id,
            PromptExecution.platform == platform,
            PromptExecution.executed_at >= datetime.combine(today, datetime.min.time())
        ).all()

        total_prompts = len(executions)
        mentions_count = 0
        quality_weighted_score = 0.0  # New: quality-weighted visibility score
        executions_with_mentions = 0  # Track how many executions had at least one mention
        first_position_count = 0
        top3_count = 0
        positive_mentions = 0
        negative_mentions = 0
        neutral_mentions = 0
        no_info_mentions = 0  # New: track "no information" mentions
        sentiment_scores = []
        positions = []
        context_qualities = []  # New: track quality scores

        for execution in executions:
            # Get brand mentions for tracked products only (not competitors)
            mentions = db.query(BrandMention).filter(
                BrandMention.execution_id == execution.id,
                BrandMention.competitor_id.is_(None)  # NULL competitor_id = tracked product
            ).all()

            # Analyze context quality for this execution's response
            execution_quality_score = 0.0
            if execution.raw_response:
                # Analyze the quality of the entire response
                for brand_name in brand_names:
                    quality, confidence, metadata = quality_analyzer.analyze_context(
                        execution.raw_response,
                        brand_name,
                        context_window=300
                    )

                    # Get quality multiplier (0.05 for no_info, 1.0 for strong knowledge)
                    quality_multiplier = quality_analyzer.calculate_quality_multiplier(quality)
                    execution_quality_score = max(execution_quality_score, quality_multiplier)

                    # Track no_info mentions
                    if quality == MentionQuality.NO_INFORMATION:
                        no_info_mentions += 1
                        logger.info(f"Detected NO_INFO mention for {brand_name} in {platform}: {metadata}")

                    context_qualities.append({
                        'quality': quality.value,
                        'multiplier': quality_multiplier,
                        'confidence': confidence
                    })

            # If this execution had any mentions, apply quality weighting
            if mentions:
                executions_with_mentions += 1
                # Add quality-weighted score instead of binary 1
                quality_weighted_score += execution_quality_score

            for mention in mentions:
                # Every mention record represents a found mention
                mentions_count += 1

                if mention.position:
                    positions.append(mention.position)
                    if mention.position == 1:
                        first_position_count += 1
                    if mention.position <= 3:
                        top3_count += 1

                # Get sentiment score from related SentimentAnalysis if available
                if mention.sentiment and mention.sentiment.sentiment_score is not None:
                    score = mention.sentiment.sentiment_score
                    sentiment_scores.append(score)
                    if score > 0.05:
                        positive_mentions += 1
                    elif score < -0.05:
                        negative_mentions += 1
                    else:
                        neutral_mentions += 1

        # Update metric values
        metric.total_prompts = total_prompts
        metric.mentions_count = mentions_count
        metric.first_position_count = first_position_count
        metric.top3_count = top3_count
        metric.positive_mentions = positive_mentions
        metric.negative_mentions = negative_mentions
        metric.neutral_mentions = neutral_mentions

        # NEW VISIBILITY CALCULATION: Quality-weighted instead of binary
        # This gives realistic scores: unknown brands ~5-10%, known brands 30-70%
        if total_prompts > 0:
            # Average quality-weighted score across all executions
            metric.visibility_percentage = (quality_weighted_score / total_prompts * 100)

            # Log if we're adjusting a previously high score
            old_binary_score = (executions_with_mentions / total_prompts * 100)
            if old_binary_score > 50 and metric.visibility_percentage < 20:
                logger.info(
                    f"Visibility adjusted for {product.name} on {platform}: "
                    f"{old_binary_score:.1f}% → {metric.visibility_percentage:.1f}% "
                    f"(detected {no_info_mentions} no-info mentions)"
                )
        else:
            metric.visibility_percentage = 0.0

        # Position-based boost (max 10% additional)
        if positions and metric.visibility_percentage > 0:
            position_boost = 0.0
            avg_position = sum(positions) / len(positions)
            if avg_position <= 1.5:
                position_boost = 10.0
            elif avg_position <= 3.0:
                position_boost = 5.0
            elif avg_position <= 5.0:
                position_boost = 2.0

            # Add position boost but cap at 100
            metric.visibility_percentage = min(100.0, metric.visibility_percentage + position_boost)

        if positions:
            metric.average_position = sum(positions) / len(positions)

        if sentiment_scores:
<<<<<<< HEAD
            metric.sentiment_score = sum(sentiment_scores) / len(sentiment_scores)

        # Calculate average rank vs competitors
        # Rank = position relative to competitors in same execution
        ranks = []
        for execution in executions:
            # Get our brand's position in this execution
            our_mentions = db.query(BrandMention).filter(
                BrandMention.execution_id == execution.id,
                BrandMention.competitor_id.is_(None),
                BrandMention.position.isnot(None)
            ).all()

            if our_mentions:
                our_position = min(m.position for m in our_mentions)

                # Get competitor positions in same execution
                competitor_mentions = db.query(BrandMention).filter(
                    BrandMention.execution_id == execution.id,
                    BrandMention.competitor_id.isnot(None),
                    BrandMention.position.isnot(None)
                ).all()

                # Count how many competitors ranked better (lower position)
                better_competitors = sum(1 for m in competitor_mentions if m.position < our_position)
                rank = better_competitors + 1  # Rank 1 = best, 2 = second best, etc.
                ranks.append(rank)

        if ranks:
            metric.average_rank = sum(ranks) / len(ranks)
=======
            metric.average_sentiment = sum(sentiment_scores) / len(sentiment_scores)
>>>>>>> 46604a6094a975c0919e36969a26de444c414cb2

        db.flush()


@celery_app.task(name="workers.tasks.tracking.track_competitor_visibility")
def track_competitor_visibility(
    competitor_id: int,
    platforms: List[str],
    user_id: int
) -> Dict[str, Any]:
    """
    Track competitor visibility across platforms.

    Args:
        competitor_id: Competitor to track
        platforms: List of AI platforms
        user_id: User initiating the tracking

    Returns:
        Competitor tracking results
    """
    db = next(get_db_context())

    try:
        # Get competitor
        competitor = db.query(Competitor).filter(Competitor.id == competitor_id).first()
        if not competitor:
            raise ValueError(f"Competitor {competitor_id} not found")

        # Get products that track this competitor
        products = db.query(Product).filter(
            Product.competitors.any(Competitor.id == competitor_id)
        ).all()

        results = {
            "competitor_id": competitor_id,
            "competitor_name": competitor.name,
            "products_analyzed": [],
            "total_mentions": 0
        }

        # Track across all related products
        for product in products:
            # Get prompts for this product
            prompts = db.query(Prompt).filter(
                Prompt.product_id == product.id,
                Prompt.is_active == True
            ).all()

            if prompts:
                tracking_result = track_product_visibility(
                    current_task.request,
                    product_id=product.id,
                    platforms=platforms,
                    prompt_ids=[p.id for p in prompts],
                    user_id=user_id
                )

                results["products_analyzed"].append(product.id)

        return results

    finally:
        db.close()


@celery_app.task(name="workers.tasks.tracking.calculate_share_of_voice")
def calculate_share_of_voice(product_id: int, days: int = 30) -> Dict[str, Any]:
    """
    Calculate share of voice for a product vs competitors.

    Args:
        product_id: Product ID
        days: Number of days to analyze

    Returns:
        Share of voice metrics
    """
    db = next(get_db_context())

    try:
        from datetime import timedelta
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)

        # Get product
        product = db.query(Product).filter(Product.id == product_id).first()
        if not product:
            raise ValueError(f"Product {product_id} not found")

        # Count product mentions
        product_mentions = db.query(BrandMention).join(PromptExecution).join(Prompt).filter(
            Prompt.product_id == product_id,
            BrandMention.is_competitor == False,
            BrandMention.is_mentioned == True,
            PromptExecution.executed_at >= start_date
        ).count()

        # Count competitor mentions
        competitor_mentions = {}
        for competitor in product.competitors:
            comp_count = db.query(BrandMention).join(PromptExecution).join(Prompt).filter(
                Prompt.product_id == product_id,
                BrandMention.competitor_id == competitor.id,
                BrandMention.is_mentioned == True,
                PromptExecution.executed_at >= start_date
            ).count()
            competitor_mentions[competitor.name] = comp_count

        # Calculate share of voice
        total_mentions = product_mentions + sum(competitor_mentions.values())
        share_of_voice = (product_mentions / total_mentions * 100) if total_mentions > 0 else 0

        return {
            "product_id": product_id,
            "product_name": product.name,
            "period_days": days,
            "product_mentions": product_mentions,
            "competitor_mentions": competitor_mentions,
            "total_mentions": total_mentions,
            "share_of_voice_percentage": round(share_of_voice, 2)
        }

    finally:
        db.close()