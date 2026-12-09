"""SMTP notifications for book request status changes.

Sends email to the requesting user when their request is approved, denied,
fulfilled, or failed. Reuses the existing SMTP configuration from
the email output settings.
"""

from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from typing import Optional

from shelfmark.core.logger import setup_logger
from shelfmark.core.smtp import get_smtp_config, msgid_domain, send_email_message

logger = setup_logger(__name__)


STATUS_MESSAGES = {
    "approved": "Your book request has been approved and is being processed.",
    "activated": "Your prerelease request is now active and ready for processing.",
    "denied": "Your book request has been denied.",
    "fulfilled": "Your book request has been fulfilled! The book should now be available in your library.",
    "failed": "Your book request could not be fulfilled. An admin may retry or find an alternative.",
}


def _is_notification_enabled() -> bool:
    """Check if request email notifications are enabled."""
    try:
        import shelfmark.core.config as core_config
        return bool(core_config.config.get("NOTIFY_REQUESTS_VIA_EMAIL", False))
    except Exception:
        return False


def _get_smtp_config():
    """Build SMTP config from email settings, or None if not configured."""
    return get_smtp_config()


def send_request_notification(
    user_email: str,
    request_title: str,
    new_status: str,
    admin_note: Optional[str] = None,
) -> bool:
    """Send an email notification about a request status change.

    Args:
        user_email: Recipient email address.
        request_title: Title of the requested book.
        new_status: New status (approved, denied, fulfilled, failed).
        admin_note: Optional admin note to include.

    Returns:
        True if sent successfully, False otherwise.
    """
    if not _is_notification_enabled():
        return False

    if not user_email:
        return False

    smtp_config = _get_smtp_config()
    if not smtp_config:
        logger.warning("Cannot send request notification: SMTP not configured")
        return False

    status_label = new_status.capitalize()
    status_message = STATUS_MESSAGES.get(new_status, f"Your request status has changed to: {status_label}.")

    subject = f"Request {status_label}: {request_title}"
    body_lines = [
        f"Book: {request_title}",
        f"Status: {status_label}",
        "",
        status_message,
    ]

    if admin_note:
        body_lines.extend(["", f"Note from admin: {admin_note}"])

    body_lines.extend(["", "— Shelfmark"])

    try:
        msg = EmailMessage()
        msg["From"] = smtp_config.from_addr
        msg["To"] = user_email
        msg["Subject"] = subject
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain=msgid_domain(smtp_config.from_addr))

        msg.set_content("\n".join(body_lines))

        send_email_message(smtp_config, msg)
        logger.info(f"Request notification sent to {user_email}: {subject}")
        return True

    except Exception as e:
        logger.warning(f"Failed to send request notification to {user_email}: {e}")
        return False
