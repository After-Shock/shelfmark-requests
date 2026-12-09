"""Self-service user account routes."""

import sqlite3
from functools import wraps
from typing import Any, Callable, Mapping, Optional

from flask import Flask, jsonify, request, session
from werkzeug.security import check_password_hash
from shelfmark.core.signup_provisioning import get_warnings, set_password

from shelfmark.core.auth_modes import (
    AUTH_SOURCE_BUILTIN,
    AUTH_SOURCE_CWA,
    AUTH_SOURCE_OIDC,
    AUTH_SOURCE_PROXY,
    load_active_auth_mode,
    normalize_auth_source,
)
from shelfmark.core.logger import setup_logger
from shelfmark.core.session_auth import stamp_session_nonce
from shelfmark.core.settings_registry import load_config_file
from shelfmark.core.user_db import UserDB

logger = setup_logger(__name__)

MIN_PASSWORD_LENGTH = 4


def _get_auth_mode() -> str:
    """Get current auth mode from config, failing closed on error."""
    return load_active_auth_mode()


def _require_authenticated_user(f: Callable[..., Any]) -> Callable[..., Any]:
    """Decorator requiring an authenticated session linked to a local user row."""

    @wraps(f)
    def decorated(*args, **kwargs):
        auth_mode = _get_auth_mode()
        if auth_mode != "none" and "user_id" not in session:
            return jsonify({"error": "Authentication required"}), 401
        if "db_user_id" not in session:
            return jsonify({"error": "Authenticated session is missing local user context"}), 403
        return f(*args, **kwargs)

    return decorated


def _get_current_user(user_db: UserDB) -> tuple[int | None, dict[str, Any] | None, tuple[Any, int] | None]:
    raw_user_id = session.get("db_user_id")
    try:
        user_id = int(raw_user_id)
    except (TypeError, ValueError):
        return None, None, (jsonify({"error": "Invalid user context"}), 400)

    user = user_db.get_user(user_id=user_id)
    if not user:
        return None, None, (jsonify({"error": "User not found"}), 404)
    return user_id, user, None


def _is_user_active(user: Mapping[str, Any], auth_method: str) -> bool:
    source = normalize_auth_source(user.get("auth_source"), user.get("oidc_subject"))
    if source == AUTH_SOURCE_BUILTIN:
        return auth_method in (AUTH_SOURCE_BUILTIN, AUTH_SOURCE_OIDC)
    return source == auth_method


def _get_self_edit_capabilities(user: Mapping[str, Any]) -> dict[str, Any]:
    auth_source = normalize_auth_source(
        user.get("auth_source"),
        user.get("oidc_subject"),
    )

    return {
        "authSource": auth_source,
        "canSetPassword": auth_source == AUTH_SOURCE_BUILTIN,
        "canEditRole": False,
        "canEditEmail": auth_source in {AUTH_SOURCE_BUILTIN, AUTH_SOURCE_PROXY},
        "canEditDisplayName": auth_source != AUTH_SOURCE_OIDC,
    }


def _serialize_self_user(user: Mapping[str, Any], auth_mode: str) -> dict[str, Any]:
    payload = dict(user)
    payload.pop("password_hash", None)
    payload["auth_source"] = normalize_auth_source(
        payload.get("auth_source"),
        payload.get("oidc_subject"),
    )
    payload["is_active"] = _is_user_active(payload, auth_mode)
    payload["edit_capabilities"] = _get_self_edit_capabilities(payload)
    return payload


def _app_link(service: str) -> Optional[str]:
    """Public URL of a library app (e.g. https://audiobooks.example.com), if configured."""
    from shelfmark.core.password_reset import _app_host

    host = _app_host(service)
    return f"https://{host}" if "." in host else None


def register_self_user_routes(app: Flask, user_db: UserDB) -> None:
    """Register self-service user endpoints."""

    @app.route("/api/users/me/library-accounts", methods=["GET"])
    @_require_authenticated_user
    def users_me_library_accounts():
        """Which library apps (Audiobookshelf, Calibre-Web) are offered, and which this user has linked."""
        _, user, user_error = _get_current_user(user_db)
        if user_error:
            return user_error
        from shelfmark.core.signup_provisioning import library_account_status

        status = library_account_status(user)
        for service, entry in status.items():
            entry["app_url"] = _app_link(service)
        if status.get("calibre_web", {}).get("linked"):
            from shelfmark.core.cwa_user_sync import get_cwa_mail_from

            try:
                status["calibre_web"]["kindle_sender"] = get_cwa_mail_from()
            except sqlite3.Error as e:
                logger.warning("Could not read Calibre-Web mail sender: %s", e)
        return jsonify(status)

    @app.route("/api/users/me/library-accounts", methods=["POST"])
    @_require_authenticated_user
    def users_me_add_library_account():
        """Link the user's existing account on a library app, or create one.

        Body: {service, password (requests-site), app_password (only to link)}.
        Linking needs both passwords, then sets the app to the requests-site
        password so the two start out in sync.
        """
        user_id, user, user_error = _get_current_user(user_db)
        if user_error:
            return user_error
        from werkzeug.security import check_password_hash

        from shelfmark.core.signup_provisioning import (
            library_account_status,
            link_services,
            provision_signup_accounts,
            record_provisioned_services,
            set_password,
            verify_library_login,
        )

        data = request.get_json(silent=True) or {}
        service = data.get("service")
        password = data.get("password") or ""
        status = library_account_status(user).get(service, {})
        if not status.get("offered"):
            return jsonify({"error": "That library isn't available"}), 400
        if service in user.get("library_accounts", {}):
            return jsonify({"error": "That account already has an explicit link. Ask an administrator to change or remove it."}), 409
        if status.get("linked"):
            return jsonify({"error": "That account is already linked"}), 409
        if not user.get("password_hash") or not check_password_hash(user["password_hash"], password):
            return jsonify({
                "error": "That's not your password for this site. Forgot it? Set a new one under "
                         "Set Password below, then try again. A new password also applies to any "
                         "Ebooks or Audiobooks accounts you've already linked."
            }), 403

        if status.get("has_account"):
            if not verify_library_login(service, user["username"], data.get("app_password") or ""):
                return jsonify({"error": "That app's password is incorrect"}), 403
            try:
                link_services(user_db, user_id, {service})
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 409
            # Push the requests-site password everywhere it is linked.
            results = set_password(user_db, user_db.get_user(user_id=user_id), password)
            if results.get(service, {}).get("status") == "error":
                return jsonify({"error": results[service].get("message") or "Linked, but the password update failed"}), 502
            return jsonify({"success": True, "message": "Linked. That app now uses your requests-site password.",
                            "app_url": _app_link(service), "username": user["username"]})

        result = provision_signup_accounts(
            user["username"], password, email=user.get("email"), role="user", services={service: True}
        ).get(service, {"status": "error", "message": "Not created"})
        try:
            record_provisioned_services(user_db, user_id, {service: result})
        except ValueError as exc:
            return jsonify({"error": str(exc)}), getattr(exc, "status", 409)
        if result["status"] == "created":
            return jsonify({"success": True, "message": "Account created. Log in there with your Shelfmark username and password.",
                            "app_url": _app_link(service), "username": user["username"]})
        if result["status"] == "exists":
            return jsonify({"error": "You already have an account there"}), 409
        return jsonify({"error": result.get("message") or "Could not create the account"}), 502

    @app.route("/api/users/me", methods=["PUT"])
    @_require_authenticated_user
    def users_me_update():
        user_id, user, user_error = _get_current_user(user_db)
        if user_error:
            return user_error

        data = request.get_json() or {}
        if not isinstance(data, dict):
            return jsonify({"error": "Request body must be a JSON object"}), 400

        capabilities = _get_self_edit_capabilities(user)
        auth_source = capabilities["authSource"]

        password = data.get("password", "")
        if password is None:
            password = ""
        if not isinstance(password, str):
            return jsonify({"error": "Password must be a string"}), 400

        password_warnings: list[str] = []
        if password:
            if not capabilities["canSetPassword"]:
                return jsonify(
                    {
                        "error": f"Cannot set password for {auth_source.upper()} users",
                        "message": "Password authentication is only available for local users.",
                    }
                ), 400
            if len(password) < MIN_PASSWORD_LENGTH:
                return jsonify({"error": f"Password must be at least {MIN_PASSWORD_LENGTH} characters"}), 400
            if user.get("password_hash"):
                current_password = data.get("current_password")
                if not isinstance(current_password, str) or not current_password:
                    return jsonify({"error": "Current password is required"}), 400
                if not check_password_hash(user["password_hash"], current_password):
                    return jsonify({"error": "Current password is incorrect"}), 400

        user_fields: dict[str, Any] = {}
        if "email" in data:
            incoming_email = data.get("email")
            if incoming_email is None:
                user_fields["email"] = None
            else:
                user_fields["email"] = str(incoming_email).strip() or None
        if "display_name" in data:
            incoming_display_name = data.get("display_name")
            user_fields["display_name"] = (
                str(incoming_display_name).strip() or None
                if incoming_display_name is not None
                else None
            )

        email_changed = "email" in user_fields and user_fields["email"] != user.get("email")
        display_name_changed = (
            "display_name" in user_fields
            and user_fields["display_name"] != user.get("display_name")
        )

        if email_changed and not capabilities["canEditEmail"]:
            if auth_source == AUTH_SOURCE_CWA:
                return jsonify(
                    {
                        "error": "Cannot change email for CWA users",
                        "message": "Email is synced from Calibre-Web.",
                    }
                ), 400
            return jsonify(
                {
                    "error": "Cannot change email for OIDC users",
                    "message": "Email is managed by your identity provider.",
                }
            ), 400

        if display_name_changed and not capabilities["canEditDisplayName"]:
            return jsonify(
                {
                    "error": "Cannot change display name for OIDC users",
                    "message": "Display name is managed by your identity provider.",
                }
            ), 400

        # Everything is validated; apply writes only now so a 400 never leaves partial state.
        if password:
            password_warnings = get_warnings(set_password(user_db, user, password))

        for field in ("email", "display_name"):
            if field in user_fields and user_fields[field] == user.get(field):
                user_fields.pop(field)

        if user_fields:
            user_db.update_user(user_id, **user_fields)

        updated = user_db.get_user(user_id=user_id)
        if not updated:
            return jsonify({"error": "User not found"}), 404

        # Keep the caller's own session valid after rotating session_nonce on password change.
        if password:
            stamp_session_nonce(session, updated)

        result = _serialize_self_user(updated, _get_auth_mode())
        if password_warnings:
            result["warnings"] = password_warnings
        logger.info(f"User {user_id} updated their own account")
        return jsonify(result)
