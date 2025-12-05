import asyncio
import sys
import os
from datetime import datetime
from celery import Task
import logging

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from workers.celery_app import app
from workers.ai_readiness import AIReadinessChecker
from workers.ai_visibility import AIVisibilityChecker
from api.database import SessionLocal
from api.models import (
    Job, JobStatus, JobType, 
    AIReadinessResult, AIVisibilityResult, Mention,
    Query, Brand, CheckFrequency, Platform, Sentiment
)
from shared.config import settings

logger = logging.getLogger(__name__)

class DatabaseTask(Task):
    """Base task with database session management"""
    _db = None
    
    @property
    def db(self):
        if self._db is None:
            self._db = SessionLocal()
        return self._db
    
    def after_return(self, *args, **kwargs):
        if self._db is not None:
            self._db.close()
            self._db = None

@app.task(bind=True, base=DatabaseTask, max_retries=3)
def check_ai_readiness(self, job_id: int):
    """Check AI readiness for a brand's website"""
    logger.info(f"Starting AI readiness check for job {job_id}")
    
    try:
        # Get job from database
        job = self.db.query(Job).filter(Job.id == job_id).first()
        if not job:
            logger.error(f"Job {job_id} not found")
            return
        
        # Update job status
        job.status = JobStatus.IN_PROGRESS
        job.started_at = datetime.utcnow()
        self.db.commit()
        
        # Get brand domain
        brand = self.db.query(Brand).filter(Brand.id == job.brand_id).first()
        if not brand:
            raise Exception(f"Brand {job.brand_id} not found")
        
        # Run readiness check
        checker = AIReadinessChecker(brand.domain)
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            results = loop.run_until_complete(checker.check_all())
        finally:
            loop.close()
        
        # Store results
        readiness_result = AIReadinessResult(
            job_id=job.id,
            brand_id=brand.id,
            has_llms_txt=results['has_llms_txt'],
            llms_txt_content=results['llms_txt_content'],
            has_robots_ai=results['has_robots_ai'],
            robots_ai_rules=results['robots_ai_rules'],
            has_structured_data=results['has_structured_data'],
            structured_data_types=results['structured_data_types'],
            ai_meta_tags=results['ai_meta_tags'],
            readiness_score=results['readiness_score'],
            recommendations=results['recommendations']
        )
        self.db.add(readiness_result)
        
        # Update job status
        job.status = JobStatus.COMPLETED
        job.completed_at = datetime.utcnow()
        self.db.commit()
        
        logger.info(f"Completed AI readiness check for job {job_id}. Score: {results['readiness_score']}")
        return results
    
    except Exception as e:
        logger.error(f"Error in AI readiness check for job {job_id}: {str(e)}")
        
        # Update job status
        if job:
            job.status = JobStatus.FAILED
            job.error_message = str(e)
            job.retry_count = self.request.retries
            self.db.commit()
        
        # Retry if not exceeded
        if self.request.retries < self.max_retries:
            raise self.retry(countdown=settings.RETRY_DELAY)
        
        raise

@app.task(bind=True, base=DatabaseTask, max_retries=3)
def check_ai_visibility(self, job_id: int):
    """Check brand visibility on AI platforms"""
    logger.info(f"Starting AI visibility check for job {job_id}")
    
    try:
        # Get job from database
        job = self.db.query(Job).filter(Job.id == job_id).first()
        if not job:
            logger.error(f"Job {job_id} not found")
            return
        
        # Update job status
        job.status = JobStatus.IN_PROGRESS
        job.started_at = datetime.utcnow()
        self.db.commit()
        
        # Get query and brand
        query = self.db.query(Query).filter(Query.id == job.query_id).first()
        brand = self.db.query(Brand).filter(Brand.id == job.brand_id).first()
        
        if not query or not brand:
            raise Exception(f"Query or brand not found for job {job_id}")
        
        # Run visibility check
        checker = AIVisibilityChecker(
            platform=job.platform,
            query_text=query.text,
            brand_domain=brand.domain,
            api_key=settings.OPENAI_API_KEY
        )
        
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            results = loop.run_until_complete(checker.check())
        finally:
            loop.close()
        
        # Store visibility result
        visibility_result = AIVisibilityResult(
            job_id=job.id,
            platform=job.platform,
            query_text=query.text,
            raw_response=results['raw_response'],
            response_screenshot=results.get('response_screenshot'),
            processing_time_ms=results.get('processing_time_ms', 0)
        )
        self.db.add(visibility_result)
        self.db.flush()  # Get the ID
        
        # Store mentions
        for mention_data in results.get('mentions', []):
            mention = Mention(
                result_id=visibility_result.id,
                brand_name=mention_data['brand_name'],
                is_our_brand=mention_data['is_our_brand'],
                context='; '.join(mention_data.get('contexts', [])),
                sentiment=Sentiment(mention_data.get('sentiment', 'neutral')),
                position=mention_data.get('position'),
                prominence_score=mention_data.get('prominence_score', 0.5),
                competitors_mentioned=[]  # Will be populated from other mentions
            )
            self.db.add(mention)
        
        # Update job status
        job.status = JobStatus.COMPLETED
        job.completed_at = datetime.utcnow()
        self.db.commit()
        
        logger.info(f"Completed AI visibility check for job {job_id}. Found {len(results.get('mentions', []))} mentions")
        return results
    
    except Exception as e:
        logger.error(f"Error in AI visibility check for job {job_id}: {str(e)}")
        
        # Update job status
        if job:
            job.status = JobStatus.FAILED
            job.error_message = str(e)
            job.retry_count = self.request.retries
            self.db.commit()
        
        # Retry if not exceeded
        if self.request.retries < self.max_retries:
            raise self.retry(countdown=settings.RETRY_DELAY)
        
        raise

@app.task(bind=True, base=DatabaseTask)
def run_scheduled_checks(self, frequency: str):
    """Run scheduled checks for all active queries with matching frequency"""
    logger.info(f"Running scheduled checks for frequency: {frequency}")
    
    try:
        # Convert string to enum
        check_frequency = CheckFrequency(frequency)
        
        # Get all active queries with this frequency
        queries = self.db.query(Query).filter(
            Query.active == True,
            Query.frequency == check_frequency
        ).all()
        
        jobs_created = 0
        
        for query in queries:
            # Create visibility check jobs for each platform
            for platform_str in query.platforms:
                try:
                    platform = Platform(platform_str)
                    
                    # Create job
                    job = Job(
                        type=JobType.AI_VISIBILITY,
                        brand_id=query.brand_id,
                        query_id=query.id,
                        platform=platform,
                        status=JobStatus.PENDING
                    )
                    self.db.add(job)
                    self.db.flush()
                    
                    # Queue the task
                    task = check_ai_visibility.delay(job.id)
                    job.celery_task_id = task.id
                    jobs_created += 1
                    
                except Exception as e:
                    logger.error(f"Error creating job for query {query.id}, platform {platform_str}: {str(e)}")
        
        # Also run daily readiness checks if frequency is daily
        if check_frequency == CheckFrequency.DAILY:
            brands = self.db.query(Brand).all()
            
            for brand in brands:
                try:
                    # Create readiness check job
                    job = Job(
                        type=JobType.AI_READINESS,
                        brand_id=brand.id,
                        status=JobStatus.PENDING
                    )
                    self.db.add(job)
                    self.db.flush()
                    
                    # Queue the task
                    task = check_ai_readiness.delay(job.id)
                    job.celery_task_id = task.id
                    jobs_created += 1
                    
                except Exception as e:
                    logger.error(f"Error creating readiness job for brand {brand.id}: {str(e)}")
        
        self.db.commit()
        logger.info(f"Created {jobs_created} scheduled jobs for {frequency} checks")
        return {'jobs_created': jobs_created}
    
    except Exception as e:
        logger.error(f"Error running scheduled checks: {str(e)}")
        raise

@app.task(bind=True, base=DatabaseTask)
def cleanup_old_jobs(self, days: int = 30):
    """Clean up old completed jobs"""
    logger.info(f"Cleaning up jobs older than {days} days")
    
    try:
        from datetime import timedelta
        cutoff_date = datetime.utcnow() - timedelta(days=days)
        
        # Delete old completed jobs
        deleted = self.db.query(Job).filter(
            Job.status.in_([JobStatus.COMPLETED, JobStatus.FAILED]),
            Job.completed_at < cutoff_date
        ).delete()
        
        self.db.commit()
        logger.info(f"Deleted {deleted} old jobs")
        return {'deleted': deleted}
    
    except Exception as e:
        logger.error(f"Error cleaning up old jobs: {str(e)}")
        raise