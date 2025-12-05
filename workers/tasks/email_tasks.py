"""
Celery tasks for sending emails asynchronously.

These tasks handle email sending in the background with automatic retries
to ensure reliable delivery even if SMTP server is temporarily unavailable.
"""
import logging
import asyncio
from celery import shared_task
from api.services.email_service import (
    send_password_reset_email,
    send_welcome_email,
    send_verification_email
)

logger = logging.getLogger(__name__)


def run_async(coro):
    """Helper to run async functions in Celery tasks."""
    loop = asyncio.get_event_loop()
    return loop.run_until_complete(coro)


@shared_task(
    name="send_password_reset_email_task",
    bind=True,
    max_retries=3,
    default_retry_delay=60  # Retry after 60 seconds
)
def send_password_reset_email_task(self, email: str, reset_token: str):
    """
    Send password reset email asynchronously.

    Args:
        email: User's email address
        reset_token: JWT password reset token

    Retries:
        Up to 3 times with 60 second delay between attempts
    """
    try:
        logger.info(f"Sending password reset email to {email}")
        success = run_async(send_password_reset_email(email, reset_token))

        if not success:
            logger.warning(f"Failed to send password reset email to {email}, will retry")
            raise Exception("Email sending failed")

        logger.info(f"Password reset email sent successfully to {email}")
        return {"status": "success", "email": email}

    except Exception as exc:
        logger.error(f"Error sending password reset email to {email}: {str(exc)}")
        # Retry the task
        raise self.retry(exc=exc)


@shared_task(
    name="send_welcome_email_task",
    bind=True,
    max_retries=3,
    default_retry_delay=60
)
def send_welcome_email_task(self, email: str, first_name: str):
    """
    Send welcome email asynchronously.

    Args:
        email: User's email address
        first_name: User's first name

    Retries:
        Up to 3 times with 60 second delay between attempts
    """
    try:
        logger.info(f"Sending welcome email to {email}")
        success = run_async(send_welcome_email(email, first_name))

        if not success:
            logger.warning(f"Failed to send welcome email to {email}, will retry")
            raise Exception("Email sending failed")

        logger.info(f"Welcome email sent successfully to {email}")
        return {"status": "success", "email": email}

    except Exception as exc:
        logger.error(f"Error sending welcome email to {email}: {str(exc)}")
        raise self.retry(exc=exc)


@shared_task(
    name="send_verification_email_task",
    bind=True,
    max_retries=3,
    default_retry_delay=60
)
def send_verification_email_task(self, email: str, verification_token: str):
    """
    Send email verification link asynchronously.

    Args:
        email: User's email address
        verification_token: JWT verification token

    Retries:
        Up to 3 times with 60 second delay between attempts
    """
    try:
        logger.info(f"Sending verification email to {email}")
        success = run_async(send_verification_email(email, verification_token))

        if not success:
            logger.warning(f"Failed to send verification email to {email}, will retry")
            raise Exception("Email sending failed")

        logger.info(f"Verification email sent successfully to {email}")
        return {"status": "success", "email": email}

    except Exception as exc:
        logger.error(f"Error sending verification email to {email}: {str(exc)}")
        raise self.retry(exc=exc)
