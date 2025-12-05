"""
Celery tasks for MetricAI.

Imports all task modules for registration with Celery.
"""

from workers.tasks import tracking, optimization, scraping, reporting, scheduled

__all__ = [
    "tracking",
    "optimization",
    "scraping",
    "reporting",
    "scheduled"
]
