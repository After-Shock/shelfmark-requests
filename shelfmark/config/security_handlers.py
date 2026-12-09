"""Operational handlers for security settings."""

from typing import Any

from shelfmark.core.auth_modes import has_local_password_admin

_BUILTIN_LOCKOUT_MESSAGE = (
    "A local admin account with a password is required before enabling Local authentication. "
    "Use the 'Go to Users' button above to create one first."
)


def _has_local_password_admin() -> bool:
    return has_local_password_admin()


def on_save_security(values: dict[str, Any]) -> dict[str, Any]:
    """Validate security values before persistence."""
    normalized_values = values.copy()

    auth_method = normalized_values.get("AUTH_METHOD")
    if isinstance(auth_method, str):
        normalized_values["AUTH_METHOD"] = auth_method.strip().lower()

    if normalized_values.get("AUTH_METHOD") == "builtin" and not _has_local_password_admin():
        return {"error": True, "message": _BUILTIN_LOCKOUT_MESSAGE, "values": normalized_values}

    return {"error": False, "values": normalized_values}
