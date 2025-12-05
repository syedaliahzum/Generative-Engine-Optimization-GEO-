"""Workers package for MetricAI background tasks."""

<<<<<<< HEAD
from workers.celery_config import celery_app
=======
from workers.celery_app import app as celery_app
>>>>>>> 46604a6094a975c0919e36969a26de444c414cb2

__all__ = ["celery_app"]