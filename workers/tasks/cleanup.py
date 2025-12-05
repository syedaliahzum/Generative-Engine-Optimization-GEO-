"""
Cleanup tasks for MetricAI.

Periodic tasks to clean up temporary/expired data.
"""

from datetime import datetime, timedelta
import logging

from workers.celery_config import celery_app
from api.database import get_db
from api.models import Product, Organization

logger = logging.getLogger(__name__)


@celery_app.task(name="cleanup.expired_anonymous_products")
def cleanup_expired_anonymous_products():
    """
    Delete anonymous products that have expired.

    Runs periodically to clean up temporary analysis data.
    Products are marked with expires_at timestamp when created.
    """
    logger.info("=" * 80)
    logger.info("CLEANUP TASK: Removing expired anonymous products")
    logger.info("=" * 80)

    db = get_db()

    try:
        # Get anonymous organization
        anonymous_org = db.query(Organization).filter(
            Organization.name == "Anonymous System"
        ).first()

        if not anonymous_org:
            logger.warning("Anonymous organization not found - skipping cleanup")
            return {
                "status": "skipped",
                "message": "Anonymous organization not configured"
            }

        # Get current time
        now = datetime.utcnow()

        # Find expired products
        expired_products = db.query(Product).filter(
            Product.organization_id == anonymous_org.id,
            Product.expires_at.isnot(None),
            Product.expires_at <= now
        ).all()

        if not expired_products:
            logger.info("No expired anonymous products found")
            return {
                "status": "success",
                "deleted_count": 0,
                "message": "No expired products to clean up"
            }

        # Delete expired products (cascading deletes will handle related data)
        product_ids = [p.id for p in expired_products]
        product_count = len(product_ids)

        logger.info(f"Found {product_count} expired anonymous products")
        logger.info(f"Product IDs: {product_ids}")

        # Delete products
        for product in expired_products:
            logger.info(f"Deleting product {product.id} (domain: {product.domain}, expired: {product.expires_at})")
            db.delete(product)

        db.commit()

        logger.info(f"Successfully deleted {product_count} expired anonymous products")

        return {
            "status": "success",
            "deleted_count": product_count,
            "product_ids": product_ids,
            "cleaned_at": now.isoformat()
        }

    except Exception as e:
        logger.error(f"Error during cleanup: {str(e)}", exc_info=True)
        db.rollback()
        return {
            "status": "error",
            "message": str(e)
        }
    finally:
        db.close()


@celery_app.task(name="cleanup.old_anonymous_products")
def cleanup_old_anonymous_products(days: int = 7):
    """
    Delete old anonymous products regardless of expires_at.

    Safety cleanup to remove any anonymous products older than specified days.

    Args:
        days: Delete products older than this many days
    """
    logger.info(f"CLEANUP TASK: Removing anonymous products older than {days} days")

    db = get_db()

    try:
        # Get anonymous organization
        anonymous_org = db.query(Organization).filter(
            Organization.name == "Anonymous System"
        ).first()

        if not anonymous_org:
            return {"status": "skipped", "message": "Anonymous organization not configured"}

        # Calculate cutoff date
        cutoff_date = datetime.utcnow() - timedelta(days=days)

        # Find old products
        old_products = db.query(Product).filter(
            Product.organization_id == anonymous_org.id,
            Product.created_at <= cutoff_date
        ).all()

        if not old_products:
            logger.info(f"No anonymous products older than {days} days found")
            return {"status": "success", "deleted_count": 0}

        product_count = len(old_products)
        logger.info(f"Found {product_count} old anonymous products")

        # Delete products
        for product in old_products:
            db.delete(product)

        db.commit()

        logger.info(f"Successfully deleted {product_count} old anonymous products")

        return {
            "status": "success",
            "deleted_count": product_count,
            "cutoff_date": cutoff_date.isoformat()
        }

    except Exception as e:
        logger.error(f"Error during cleanup: {str(e)}", exc_info=True)
        db.rollback()
        return {"status": "error", "message": str(e)}
    finally:
        db.close()
