"""
Celery application configuration for MetricAI.

Production-grade task queue with monitoring, error handling, and retries.
"""

import os
from celery import Celery, Task
from celery.signals import setup_logging, worker_ready, task_failure, task_success
from kombu import Queue, Exchange
from shared.config import settings
import logging
import sentry_sdk
from sentry_sdk.integrations.celery import CeleryIntegration

# Configure logging
logger = logging.getLogger(__name__)

# Initialize Sentry if configured
if settings.SENTRY_DSN:
    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        environment=settings.SENTRY_ENVIRONMENT or settings.ENVIRONMENT,
        integrations=[CeleryIntegration()],
        traces_sample_rate=0.1 if settings.is_production else 1.0,
        attach_stacktrace=True,
        send_default_pii=False
    )

# Create Celery instance
celery_app = Celery("metricai")

# Configure Celery
celery_app.conf.update(
    # Broker settings
    broker_url=settings.CELERY_BROKER_URL,
    broker_connection_retry_on_startup=True,
    broker_connection_retry=True,
    broker_connection_max_retries=10,

    # Result backend
    result_backend=settings.CELERY_RESULT_BACKEND,
    result_expires=3600,  # Results expire after 1 hour
    result_compression="gzip",

    # Task settings
    task_serializer="json",
    task_compression="gzip",
    task_track_started=True,
    task_time_limit=3600,  # Hard time limit of 1 hour
    task_soft_time_limit=3000,  # Soft time limit of 50 minutes
    task_acks_late=True,  # Tasks acknowledged after completion
    task_reject_on_worker_lost=True,

    # Result serialization
    result_serializer="json",
    accept_content=["json"],

    # Timezone
    timezone="UTC",
    enable_utc=True,

    # Worker settings
    worker_prefetch_multiplier=4,
    worker_max_tasks_per_child=1000,  # Restart worker after 1000 tasks (memory leak prevention)
    worker_disable_rate_limits=False,
    worker_send_task_events=True,

    # Error handling
    task_default_retry_delay=60,  # 60 seconds
    task_max_retries=3,

    # Beat schedule (for periodic tasks)
    beat_schedule={
        "hourly-visibility-check": {
            "task": "workers.tasks.scheduled.check_all_products_visibility",
            "schedule": 3600.0,  # Every hour
            "options": {"priority": 5}
        },
        "daily-report-generation": {
            "task": "workers.tasks.scheduled.generate_daily_reports",
            "schedule": 86400.0,  # Every 24 hours
            "options": {"priority": 3}
        },
        "weekly-competitive-analysis": {
            "task": "workers.tasks.scheduled.run_competitive_analysis",
            "schedule": 604800.0,  # Every week
            "options": {"priority": 2}
        },
        "cleanup-old-data": {
            "task": "workers.tasks.scheduled.cleanup_old_data",
            "schedule": 86400.0,  # Daily
            "options": {"priority": 1}
        },
        # Anonymous product cleanup
        "cleanup-expired-anonymous-products": {
            "task": "cleanup.expired_anonymous_products",
            "schedule": 3600.0,  # Every hour
            "options": {"priority": 1}
        },
        "cleanup-old-anonymous-products": {
            "task": "cleanup.old_anonymous_products",
            "schedule": 86400.0,  # Daily
            "options": {"priority": 1}
        }
    },

    # Task routing
    task_routes={
        "workers.tasks.tracking.*": {"queue": "tracking", "priority": 5},
        "workers.tasks.optimization.*": {"queue": "optimization", "priority": 4},
        "workers.tasks.scraping.*": {"queue": "scraping", "priority": 3},
<<<<<<< HEAD
        "workers.tasks.reporting.*": {"queue": "reporting", "priority": 2},
        "workers.tasks.scheduled.*": {"queue": "scheduled", "priority": 1},
        "workers.tasks.email_tasks.*": {"queue": "email", "priority": 6},
        "send_*_email_task": {"queue": "email", "priority": 6},
=======
        "workers.tasks.ai.*": {"queue": "ai", "priority": 4},
        "workers.tasks.reporting.*": {"queue": "reporting", "priority": 2},
        "workers.tasks.scheduled.*": {"queue": "scheduled", "priority": 1},
>>>>>>> 46604a6094a975c0919e36969a26de444c414cb2
        "cleanup.*": {"queue": "scheduled", "priority": 1}
    },

    # Queue configuration
    task_queues=(
        Queue("default", Exchange("default"), routing_key="default", priority=5),
        Queue("tracking", Exchange("tracking"), routing_key="tracking", priority=9),
        Queue("optimization", Exchange("optimization"), routing_key="optimization", priority=8),
        Queue("scraping", Exchange("scraping"), routing_key="scraping", priority=7),
<<<<<<< HEAD
        Queue("email", Exchange("email"), routing_key="email", priority=9),
=======
        Queue("ai", Exchange("ai"), routing_key="ai", priority=8),
>>>>>>> 46604a6094a975c0919e36969a26de444c414cb2
        Queue("reporting", Exchange("reporting"), routing_key="reporting", priority=3),
        Queue("scheduled", Exchange("scheduled"), routing_key="scheduled", priority=1),
    ),

    # Task annotations for specific tasks
    task_annotations={
        "workers.tasks.tracking.track_product_visibility": {
            "rate_limit": "10/m",  # 10 per minute
            "time_limit": 1800,  # 30 minutes
        },
        "workers.tasks.optimization.generate_product_recommendations": {
            "rate_limit": "5/m",  # 5 per minute
            "time_limit": 600,  # 10 minutes
        },
        "workers.tasks.optimization.assess_ai_readiness": {
            "rate_limit": "3/m",  # 3 per minute (website scraping)
            "time_limit": 300,  # 5 minutes
        },
        "workers.tasks.scraping.scrape_website": {
            "rate_limit": "5/m",  # 5 per minute (be nice to websites)
            "time_limit": 300,  # 5 minutes
<<<<<<< HEAD
=======
        },
        "workers.tasks.ai.query_ai_platform": {
            "rate_limit": "20/m",  # Respect API limits
            "time_limit": 60,  # 1 minute per query
>>>>>>> 46604a6094a975c0919e36969a26de444c414cb2
        }
    }
)

# Custom Task class with additional error handling
class MetricAITask(Task):
    """Custom task class with enhanced error handling and monitoring."""

    autoretry_for = (Exception,)
    max_retries = 3
    default_retry_delay = 60

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        """Handle task failure."""
        logger.error(f"Task {self.name} failed: {exc}", exc_info=einfo)

        # Send to Sentry if configured
        if settings.SENTRY_DSN:
            sentry_sdk.capture_exception(exc)

        # Could send alerts here (email, Slack, etc.)
        super().on_failure(exc, task_id, args, kwargs, einfo)

    def on_retry(self, exc, task_id, args, kwargs, einfo):
        """Handle task retry."""
        logger.warning(f"Task {self.name} retrying: {exc}")
        super().on_retry(exc, task_id, args, kwargs, einfo)

    def on_success(self, retval, task_id, args, kwargs):
        """Handle task success."""
        logger.info(f"Task {self.name} completed successfully")
        super().on_success(retval, task_id, args, kwargs)

# Set custom task class
celery_app.Task = MetricAITask

# Autodiscover tasks
celery_app.autodiscover_tasks([
    "workers.tasks.tracking",
    "workers.tasks.optimization",
    "workers.tasks.scraping",
<<<<<<< HEAD
    "workers.tasks.reporting",
    "workers.tasks.scheduled",
    "workers.tasks.cleanup",
    "workers.tasks.email_tasks"
=======
    "workers.tasks.ai",
    "workers.tasks.reporting",
    "workers.tasks.scheduled",
    "workers.tasks.cleanup"
>>>>>>> 46604a6094a975c0919e36969a26de444c414cb2
])

# Signals for monitoring
@setup_logging.connect
def config_loggers(*args, **kwargs):
    """Configure logging for Celery."""
    from logging.config import dictConfig

    dictConfig({
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "default": {
                "format": "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
            }
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "formatter": "default"
            }
        },
        "root": {
            "level": settings.LOG_LEVEL,
            "handlers": ["console"]
        }
    })

@worker_ready.connect
def worker_ready_handler(sender=None, **kwargs):
    """Handle worker ready event."""
    logger.info("Celery worker is ready and accepting tasks")

@task_failure.connect
def task_failure_handler(sender=None, task_id=None, exception=None, **kwargs):
    """Handle task failure globally."""
    logger.error(f"Task {task_id} failed with exception: {exception}")

    # Could implement additional alerting here
    if settings.is_production:
        # Send alert to monitoring service
        pass

@task_success.connect
def task_success_handler(sender=None, result=None, **kwargs):
    """Handle task success globally."""
    # Could implement metrics collection here
    pass

# Health check task
@celery_app.task(bind=True, name="health_check")
def health_check(self):
    """Simple health check task."""
    return {
        "status": "healthy",
        "worker": self.request.hostname,
        "task_id": self.request.id
    }

if __name__ == "__main__":
    # Start worker
    celery_app.start()