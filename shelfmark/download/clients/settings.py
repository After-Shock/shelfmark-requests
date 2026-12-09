"""Shared download client settings registration (qBittorrent)."""

from typing import Any, Dict, Optional

from shelfmark.core.settings_registry import (
    ActionButton,
    CheckboxField,
    HeadingField,
    PasswordField,
    SelectField,
    TagListField,
    TextField,
    register_settings,
)
from shelfmark.core.utils import normalize_http_url
from shelfmark.download.network import get_ssl_verify


def _test_qbittorrent_connection(current_values: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Test the qBittorrent connection using current form values."""
    from shelfmark.core.config import config

    current_values = current_values or {}

    raw_url = current_values.get("QBITTORRENT_URL") or config.get("QBITTORRENT_URL", "")
    username = current_values.get("QBITTORRENT_USERNAME") or config.get("QBITTORRENT_USERNAME", "")
    password = current_values.get("QBITTORRENT_PASSWORD") or config.get("QBITTORRENT_PASSWORD", "")
    api_key = current_values.get("QBITTORRENT_API_KEY") or config.get("QBITTORRENT_API_KEY", "")

    if not raw_url:
        return {"success": False, "message": "qBittorrent URL is required"}

    try:
        from qbittorrentapi import Client

        url = normalize_http_url(raw_url)
        if not url:
            return {"success": False, "message": "qBittorrent URL is invalid"}

        client = Client(
            host=url,
            username=username,
            password=password,
            api_key=api_key or None,
            VERIFY_WEBUI_CERTIFICATE=get_ssl_verify(url),
            FORCE_SCHEME_FROM_HOST=url.lower().startswith("https://"),
        )
        client.auth_log_in()
        api_version = client.app.web_api_version
        used = " using the API key" if api_key else ""
        return {"success": True, "message": f"Connected to qBittorrent (API v{api_version}){used}"}
    except ImportError:
        return {"success": False, "message": "qbittorrent-api package not installed"}
    except Exception as e:
        return {"success": False, "message": f"Connection failed: {str(e)}"}


@register_settings(
    "prowlarr_clients",
    display_name="Download Clients",
    icon="cog",
    order=110,
)
def prowlarr_clients_settings():
    """Download client settings shared by external release sources."""
    return [
        HeadingField(
            key="torrent_heading",
            title="Torrent Client",
            description="Configure qBittorrent for downloading torrent releases.",
        ),
        SelectField(
            key="PROWLARR_TORRENT_CLIENT",
            label="Torrent Client",
            description="Choose whether to enable qBittorrent for torrent releases",
            options=[
                {"value": "", "label": "None"},
                {"value": "qbittorrent", "label": "qBittorrent"},
            ],
            default="",
        ),
        TextField(
            key="QBITTORRENT_URL",
            label="qBittorrent URL",
            description="Web UI URL of your qBittorrent instance",
            placeholder="http://qbittorrent:8080",
            show_when={"field": "PROWLARR_TORRENT_CLIENT", "value": "qbittorrent"},
        ),
        TextField(
            key="QBITTORRENT_USERNAME",
            label="Username",
            description="qBittorrent Web UI username",
            placeholder="admin",
            show_when={"field": "PROWLARR_TORRENT_CLIENT", "value": "qbittorrent"},
        ),
        PasswordField(
            key="QBITTORRENT_PASSWORD",
            label="Password",
            description="qBittorrent Web UI password",
            show_when={"field": "PROWLARR_TORRENT_CLIENT", "value": "qbittorrent"},
        ),
        PasswordField(
            key="QBITTORRENT_API_KEY",
            label="API Key",
            description="Found in qBittorrent: Options > Web UI > API Key (qBittorrent 5.2.0+). Used instead of the username and password when set.",
            show_when={"field": "PROWLARR_TORRENT_CLIENT", "value": "qbittorrent"},
        ),
        ActionButton(
            key="test_qbittorrent",
            label="Test Connection",
            description="Verify your qBittorrent configuration",
            style="primary",
            callback=_test_qbittorrent_connection,
            show_when={"field": "PROWLARR_TORRENT_CLIENT", "value": "qbittorrent"},
        ),
        TextField(
            key="QBITTORRENT_CATEGORY",
            label="Book Category",
            description="Category to assign to book downloads in qBittorrent",
            placeholder="books",
            default="books",
            show_when={"field": "PROWLARR_TORRENT_CLIENT", "value": "qbittorrent"},
        ),
        TextField(
            key="QBITTORRENT_CATEGORY_AUDIOBOOK",
            label="Audiobook Category",
            description="Category for audiobook downloads. Leave empty to use the book category.",
            placeholder="",
            default="",
            show_when={"field": "PROWLARR_TORRENT_CLIENT", "value": "qbittorrent"},
        ),
        TextField(
            key="QBITTORRENT_DOWNLOAD_DIR",
            label="Download Directory",
            description="Server-side directory where torrents are downloaded (optional, uses qBittorrent default if not specified)",
            placeholder="/downloads",
            show_when={"field": "PROWLARR_TORRENT_CLIENT", "value": "qbittorrent"},
        ),
        TagListField(
            key="QBITTORRENT_TAG",
            label="Tags",
            description="Tag(s) to assign to qBittorrent downloads. Leave empty for no tags.",
            placeholder="",
            default=[],
            normalize_urls=False,
            show_when={"field": "PROWLARR_TORRENT_CLIENT", "value": "qbittorrent"},
        ),
        CheckboxField(
            key="TORRENT_HANDOFF_ONLY",
            label="Hand Off Only",
            description="Send the torrent to the client and finish. Shelfmark won't wait for it or import files, so use this when the client's download folder isn't mounted here (e.g. qBittorrent on another machine).",
            default=False,
            show_when={"field": "PROWLARR_TORRENT_CLIENT", "notEmpty": True},
        ),
    ]
