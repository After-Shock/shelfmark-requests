"""Tests for security configuration, migration, and local-admin lockout guard."""

import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from shelfmark.core.user_db import UserDB


@pytest.fixture
def temp_config_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        config_dir = Path(tmpdir)
        security_dir = config_dir / "security"
        security_dir.mkdir(parents=True, exist_ok=True)
        yield security_dir


@pytest.fixture
def mock_logger():
    return MagicMock()


class TestSecurityMigration:
    def test_migrate_use_cwa_auth_with_credentials(self, temp_config_dir, mock_logger, monkeypatch):
        config_root = temp_config_dir.parent
        monkeypatch.setenv("CONFIG_DIR", str(config_root))

        config_file = temp_config_dir / "config.json"
        legacy_config = {
            "USE_CWA_AUTH": False,
            "BUILTIN_USERNAME": "admin",
            "BUILTIN_PASSWORD_HASH": "hashed_password",
        }
        config_file.write_text(json.dumps(legacy_config, indent=2))

        with patch("shelfmark.config.security.load_config_file", return_value=legacy_config.copy()), \
             patch("shelfmark.core.settings_registry._get_config_file_path", return_value=str(config_file)), \
             patch("shelfmark.core.settings_registry._ensure_config_dir"), \
             patch("shelfmark.config.security.logger", mock_logger):
            from shelfmark.config.security import _migrate_security_settings

            _migrate_security_settings()

        migrated = json.loads(config_file.read_text())
        assert migrated["AUTH_METHOD"] == "builtin"
        assert "USE_CWA_AUTH" not in migrated

        user_db = UserDB(str(config_root / "users.db"))
        user_db.initialize()
        user = user_db.get_user(username="admin")
        assert user is not None
        assert user["role"] == "admin"

    def test_migrate_use_cwa_auth_without_credentials(self, temp_config_dir, mock_logger):
        config_file = temp_config_dir / "config.json"
        legacy_config = {"USE_CWA_AUTH": False}
        config_file.write_text(json.dumps(legacy_config, indent=2))

        with patch("shelfmark.config.security.load_config_file", return_value=legacy_config.copy()), \
             patch("shelfmark.core.settings_registry._get_config_file_path", return_value=str(config_file)), \
             patch("shelfmark.core.settings_registry._ensure_config_dir"), \
             patch("shelfmark.config.security.logger", mock_logger):
            from shelfmark.config.security import _migrate_security_settings

            _migrate_security_settings()

        migrated = json.loads(config_file.read_text())
        assert migrated["AUTH_METHOD"] == "none"
        assert "USE_CWA_AUTH" not in migrated

    def test_migrate_removes_deprecated_restriction_keys(self, temp_config_dir, mock_logger):
        config_file = temp_config_dir / "config.json"
        legacy_config = {
            "AUTH_METHOD": "builtin",
            "RESTRICT_SETTINGS_TO_ADMIN": True,
            "PROXY_AUTH_RESTRICT_SETTINGS_TO_ADMIN": False,
        }
        config_file.write_text(json.dumps(legacy_config, indent=2))

        with patch("shelfmark.config.security.load_config_file", return_value=legacy_config.copy()), \
             patch("shelfmark.core.settings_registry._get_config_file_path", return_value=str(config_file)), \
             patch("shelfmark.core.settings_registry._ensure_config_dir"), \
             patch("shelfmark.config.security.logger", mock_logger):
            from shelfmark.config.security import _migrate_security_settings

            _migrate_security_settings()

        migrated = json.loads(config_file.read_text())
        assert "RESTRICT_SETTINGS_TO_ADMIN" not in migrated
        assert "PROXY_AUTH_RESTRICT_SETTINGS_TO_ADMIN" not in migrated

    def test_migrate_preserves_existing_auth_method(self, temp_config_dir, mock_logger):
        config_file = temp_config_dir / "config.json"
        legacy_config = {"USE_CWA_AUTH": True, "AUTH_METHOD": "builtin"}
        config_file.write_text(json.dumps(legacy_config, indent=2))

        with patch("shelfmark.config.security.load_config_file", return_value=legacy_config.copy()), \
             patch("shelfmark.core.settings_registry._get_config_file_path", return_value=str(config_file)), \
             patch("shelfmark.core.settings_registry._ensure_config_dir"), \
             patch("shelfmark.config.security.logger", mock_logger):
            from shelfmark.config.security import _migrate_security_settings

            _migrate_security_settings()

        migrated = json.loads(config_file.read_text())
        assert migrated["AUTH_METHOD"] == "builtin"
        assert "USE_CWA_AUTH" not in migrated

    def test_migrate_handles_missing_config_file(self, mock_logger):
        with patch("shelfmark.config.security.load_config_file", side_effect=FileNotFoundError()), \
             patch("shelfmark.config.security.logger", mock_logger):
            from shelfmark.config.security import _migrate_security_settings

            _migrate_security_settings()

        mock_logger.debug.assert_any_call("No existing security config file found - nothing to migrate")


class TestSecuritySettings:
    def test_security_settings_only_offers_none_and_builtin(self):
        from shelfmark.config.security import security_settings

        fields = security_settings()
        auth_method_field = next((f for f in fields if f.key == "AUTH_METHOD"), None)
        assert auth_method_field is not None
        assert [opt["value"] for opt in auth_method_field.options] == ["none", "builtin"]

    def test_builtin_credential_fields_hidden(self):
        from shelfmark.config.security import security_settings

        field_keys = [f.key for f in security_settings()]
        assert "BUILTIN_USERNAME" not in field_keys
        assert "BUILTIN_PASSWORD" not in field_keys
        assert "BUILTIN_PASSWORD_CONFIRM" not in field_keys

    def test_builtin_option_label_is_local(self):
        from shelfmark.config.security import security_settings

        auth_field = next((f for f in security_settings() if f.key == "AUTH_METHOD"), None)
        builtin_option = next((opt for opt in auth_field.options if opt["value"] == "builtin"), None)
        assert builtin_option is not None
        assert builtin_option["label"] == "Local"

    def test_builtin_users_navigation_action_present(self):
        from shelfmark.config.security import security_settings

        action = next((f for f in security_settings() if f.key == "open_users_tab"), None)
        assert action is not None
        assert action.label == "Go to Users"
        assert action.show_when == {"field": "AUTH_METHOD", "value": "builtin"}


class TestSecurityOnSave:
    def test_on_save_allows_none(self, tmp_path, monkeypatch):
        from shelfmark.config.security import _on_save_security

        monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
        result = _on_save_security({"AUTH_METHOD": "none"})
        assert result["error"] is False

    def test_on_save_blocks_builtin_without_local_admin(self, tmp_path, monkeypatch):
        from shelfmark.config.security import _on_save_security

        monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
        UserDB(str(tmp_path / "users.db")).initialize()

        result = _on_save_security({"AUTH_METHOD": "builtin"})
        assert result["error"] is True
        assert "local admin" in result["message"].lower()

    def test_on_save_allows_builtin_with_local_password_admin(self, tmp_path, monkeypatch):
        from shelfmark.config.security import _on_save_security

        monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
        user_db = UserDB(str(tmp_path / "users.db"))
        user_db.initialize()
        user_db.create_user(username="admin", password_hash="hash", role="admin")

        result = _on_save_security({"AUTH_METHOD": "builtin"})
        assert result["error"] is False
