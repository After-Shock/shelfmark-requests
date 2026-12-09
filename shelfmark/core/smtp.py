"""Shared SMTP configuration, connection test, and message sending."""

from __future__ import annotations

import smtplib
import ssl
from contextlib import contextmanager
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import parseaddr
from typing import Any, Dict, Iterator, Mapping, Optional

import shelfmark.core.config as core_config
from shelfmark.core.logger import setup_logger

logger = setup_logger(__name__)

SECURITY_NONE = "none"
SECURITY_STARTTLS = "starttls"
SECURITY_SSL = "ssl"
ALLOWED_SECURITY = {SECURITY_NONE, SECURITY_STARTTLS, SECURITY_SSL}


class SmtpError(Exception):
    """Raised when SMTP configuration or delivery fails."""


# Backwards-compatible alias for any callers/tests referencing the old name.
EmailOutputError = SmtpError


@dataclass(frozen=True)
class EmailSmtpConfig:
    host: str
    port: int
    security: str
    username: str = ""
    password: str = ""
    from_addr: str = ""
    timeout_seconds: int = 60
    allow_unverified_tls: bool = False


def _parse_int(value: Any, label: str, *, minimum: int = 1, maximum: Optional[int] = None) -> int:
    if value is None or value == "":
        raise SmtpError(f"{label} is required")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise SmtpError(f"{label} must be a number") from exc
    if parsed < minimum or (maximum is not None and parsed > maximum):
        if maximum is not None:
            raise SmtpError(f"{label} must be between {minimum} and {maximum}")
        raise SmtpError(f"{label} must be >= {minimum}")
    return parsed


def build_email_smtp_config(values: Mapping[str, Any]) -> EmailSmtpConfig:
    host = str(values.get("EMAIL_SMTP_HOST", "") or "").strip()
    port = _parse_int(values.get("EMAIL_SMTP_PORT", 587), "SMTP port", minimum=1, maximum=65535)

    security = str(values.get("EMAIL_SMTP_SECURITY", SECURITY_STARTTLS) or "").strip().lower()
    if security not in ALLOWED_SECURITY:
        raise SmtpError(f"SMTP security must be one of: {', '.join(sorted(ALLOWED_SECURITY))}")

    username = str(values.get("EMAIL_SMTP_USERNAME", "") or "").strip()
    password = values.get("EMAIL_SMTP_PASSWORD", "") or ""
    from_addr = str(values.get("EMAIL_FROM", "") or "").strip()
    timeout_seconds = _parse_int(
        values.get("EMAIL_SMTP_TIMEOUT_SECONDS", 60),
        "SMTP timeout (seconds)",
        minimum=1,
    )
    allow_unverified_tls = bool(values.get("EMAIL_ALLOW_UNVERIFIED_TLS", False))

    if not host:
        raise SmtpError("SMTP host is required")
    if username and not password:
        raise SmtpError("SMTP password is required when username is set")

    if not from_addr:
        username_email = parseaddr(username)[1]
        if username_email and "@" in username_email:
            from_addr = f"Shelfmark <{username_email}>"
        else:
            raise SmtpError("From address is required (or set SMTP username to an email address).")
    else:
        from_email = parseaddr(from_addr)[1]
        if not from_email or "@" not in from_email:
            raise SmtpError("From address must be a valid email address")

    return EmailSmtpConfig(
        host=host,
        port=port,
        security=security,
        username=username,
        password=password,
        from_addr=from_addr,
        timeout_seconds=timeout_seconds,
        allow_unverified_tls=allow_unverified_tls,
    )


def get_smtp_settings(overrides: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """Read SMTP settings from app config, optionally merged with unsaved form overrides."""
    merged: Dict[str, Any] = {
        "EMAIL_SMTP_HOST": core_config.config.get("EMAIL_SMTP_HOST", ""),
        "EMAIL_SMTP_PORT": core_config.config.get("EMAIL_SMTP_PORT", 587),
        "EMAIL_SMTP_SECURITY": core_config.config.get("EMAIL_SMTP_SECURITY", SECURITY_STARTTLS),
        "EMAIL_SMTP_USERNAME": core_config.config.get("EMAIL_SMTP_USERNAME", ""),
        "EMAIL_SMTP_PASSWORD": core_config.config.get("EMAIL_SMTP_PASSWORD", ""),
        "EMAIL_FROM": core_config.config.get("EMAIL_FROM", ""),
        "EMAIL_SMTP_TIMEOUT_SECONDS": core_config.config.get("EMAIL_SMTP_TIMEOUT_SECONDS", 60),
        "EMAIL_ALLOW_UNVERIFIED_TLS": core_config.config.get("EMAIL_ALLOW_UNVERIFIED_TLS", False),
    }
    if overrides:
        for key, value in overrides.items():
            if key in merged and value not in (None, ""):
                merged[key] = value
    return merged


def get_smtp_config(overrides: Optional[Mapping[str, Any]] = None) -> Optional[EmailSmtpConfig]:
    """Return validated SMTP config, or None if SMTP is not configured."""
    try:
        return build_email_smtp_config(get_smtp_settings(overrides))
    except Exception as exc:
        logger.debug("SMTP config not available: %s", exc)
        return None


def msgid_domain(from_addr: str) -> str:
    try:
        from_email = parseaddr(from_addr)[1]
        domain = (from_email.partition("@")[2] or "").strip().rstrip(">")
    except Exception:
        domain = ""
    return domain or "shelfmark.local"


def _create_tls_context(allow_unverified: bool) -> ssl.SSLContext:
    context = ssl.create_default_context()
    if allow_unverified:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    return context


@contextmanager
def _open_smtp_connection(smtp_config: EmailSmtpConfig) -> Iterator[smtplib.SMTP]:
    smtp: Optional[smtplib.SMTP] = None
    try:
        if smtp_config.security == SECURITY_SSL:
            context = _create_tls_context(smtp_config.allow_unverified_tls)
            smtp = smtplib.SMTP_SSL(
                smtp_config.host,
                smtp_config.port,
                timeout=smtp_config.timeout_seconds,
                context=context,
            )
        else:
            smtp = smtplib.SMTP(smtp_config.host, smtp_config.port, timeout=smtp_config.timeout_seconds)

        smtp.ehlo()

        if smtp_config.security == SECURITY_STARTTLS:
            context = _create_tls_context(smtp_config.allow_unverified_tls)
            smtp.starttls(context=context)
            smtp.ehlo()

        if smtp_config.username:
            smtp.login(smtp_config.username, smtp_config.password)

        yield smtp
    finally:
        if smtp is not None:
            try:
                smtp.quit()
            except Exception:
                try:
                    smtp.close()
                except Exception:
                    pass


def test_smtp_connection(smtp_config: EmailSmtpConfig) -> None:
    """Connect and (optionally) authenticate to the SMTP server. Does not send mail."""
    try:
        with _open_smtp_connection(smtp_config):
            pass
    except smtplib.SMTPAuthenticationError as exc:
        raise SmtpError("SMTP authentication failed") from exc
    except (smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected, TimeoutError, OSError) as exc:
        raise SmtpError(f"Could not connect to SMTP server: {exc}") from exc


def send_email_message(smtp_config: EmailSmtpConfig, message: EmailMessage) -> None:
    """Send an EmailMessage using the given SMTP configuration."""
    try:
        with _open_smtp_connection(smtp_config) as smtp:
            smtp.send_message(message)
    except smtplib.SMTPAuthenticationError as exc:
        raise SmtpError("SMTP authentication failed") from exc
    except (smtplib.SMTPException, TimeoutError, OSError) as exc:
        raise SmtpError(f"Failed to send email: {exc}") from exc


def test_email_connection(current_values: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Settings action callback to test SMTP connectivity."""
    try:
        smtp_config = build_email_smtp_config(get_smtp_settings(current_values))
        test_smtp_connection(smtp_config)
        return {
            "success": True,
            "message": f"Connected to SMTP server {smtp_config.host}:{smtp_config.port}",
        }
    except SmtpError as exc:
        return {"success": False, "message": str(exc)}
    except Exception as exc:
        return {"success": False, "message": f"SMTP test failed: {exc}"}
