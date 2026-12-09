"""Authentication settings registration."""

from typing import Any, Dict

from shelfmark.config.migrations import migrate_security_settings
from shelfmark.config.security_handlers import on_save_security
from shelfmark.core.logger import setup_logger
from shelfmark.core.settings_registry import (
    ActionButton,
    SelectField,
    load_config_file,
    register_on_save,
    register_settings,
)
from shelfmark.core.user_db import sync_builtin_admin_user

logger = setup_logger(__name__)


def _migrate_security_settings() -> None:
    from shelfmark.core.settings_registry import (
        _ensure_config_dir,
        _get_config_file_path,
        save_config_file,
    )

    migrate_security_settings(
        load_security_config=lambda: load_config_file("security"),
        load_users_config=lambda: load_config_file("users"),
        save_users_config=lambda values: save_config_file("users", values),
        ensure_config_dir=lambda: _ensure_config_dir("security"),
        get_config_path=lambda: _get_config_file_path("security"),
        sync_builtin_admin_user=sync_builtin_admin_user,
        logger=logger,
    )


def _on_save_security(values: Dict[str, Any]) -> Dict[str, Any]:
    return on_save_security(values)


@register_settings("security", "Security", icon="shield", order=5)
def security_settings():
    """Security and authentication settings."""
    return [
        SelectField(
            key="AUTH_METHOD",
            label="Authentication Method",
            description="Select the authentication method for accessing Shelfmark.",
            options=[
                {"label": "No Authentication", "value": "none"},
                {"label": "Local", "value": "builtin"},
            ],
            default="none",
            env_supported=False,
        ),
        ActionButton(
            key="open_users_tab",
            label="Go to Users",
            description="Configure local users and admin access in the Users tab.",
            style="primary",
            show_when={"field": "AUTH_METHOD", "value": "builtin"},
        ),
    ]


register_on_save("security", _on_save_security)
