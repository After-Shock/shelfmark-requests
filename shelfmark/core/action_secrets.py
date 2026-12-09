"""Which settings secrets a Test action or save may send, and to which address fields.

A Test action receives the form's current, unsaved values and falls back to the
stored value for any key the form did not send. A password field arrives empty
because the API never returns it, so a request that changes the destination and
leaves the secret blank would hand the stored secret to the new address. The
pairing below lets ``execute_action`` and ``update_settings`` refuse that
request in one place, before any callback runs or config is written.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from shelfmark.core.settings_registry import FieldBase

# (tab_name, action_key) -> (secret keys, destination keys).
# Action keys prefixed with "_" exist solely for save-time pairing when a tab
# has no Test button for that service.
ACTION_SECRET_DESTINATIONS: dict[tuple[str, str], tuple[tuple[str, ...], tuple[str, ...]]] = {
    ("general", "_save_audiobookshelf"): (
        ("ABS_API_TOKEN",),
        ("AUDIOBOOK_LIBRARY_URL",),
    ),
    ("downloads", "test_email"): (
        ("EMAIL_SMTP_PASSWORD",),
        (
            "EMAIL_SMTP_HOST",
            "EMAIL_SMTP_PORT",
            "EMAIL_SMTP_SECURITY",
            "EMAIL_ALLOW_UNVERIFIED_TLS",
        ),
    ),
    ("prowlarr_clients", "test_qbittorrent"): (
        ("QBITTORRENT_PASSWORD", "QBITTORRENT_API_KEY"),
        ("QBITTORRENT_URL",),
    ),
    ("prowlarr_config", "test_prowlarr"): (
        ("PROWLARR_API_KEY",),
        ("PROWLARR_URL",),
    ),
}

_ADDRESS_CHANGED_MESSAGE = (
    "The address changed, so the saved {labels} is not sent there. "
    "Enter it again to test the new address."
)

_SAVE_ADDRESS_CHANGED_MESSAGE = (
    "The address changed, so the saved {labels} is not kept for it. "
    "Enter it again to save the new address."
)


def normalize_address(value: object) -> str:
    """Trim whitespace and trailing slashes; any other difference is a change."""
    if value is None:
        return ""
    return str(value).strip().rstrip("/")


def _as_whole_number(value: object) -> int | None:
    """Return what int() reads from a JSON number or text, or None when it fails."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        return int(value)
    except (ValueError, OverflowError):
        return None


def _same_destination(field: FieldBase | None, posted: object, stored: object) -> bool:
    """Return whether a posted destination value names the stored destination."""
    from shelfmark.core.settings_registry import CheckboxField, NumberField, SelectField

    if isinstance(field, CheckboxField):
        if not isinstance(posted, bool):
            return False
        saved = stored if stored is not None else field.default
        return posted == bool(saved)
    if isinstance(field, NumberField):
        posted_number, stored_number = _as_whole_number(posted), _as_whole_number(stored)
        if posted_number is not None and stored_number is not None:
            return posted_number == stored_number
    elif isinstance(field, SelectField):
        return normalize_address(posted).casefold() == normalize_address(stored).casefold()
    return normalize_address(posted) == normalize_address(stored)


def _stored_secrets_left_behind(
    secret_keys: tuple[str, ...],
    destination_keys: tuple[str, ...],
    values: Mapping[str, object],
    field_map: Mapping[str, FieldBase],
    stored_value: Callable[[str], object],
) -> list[str]:
    """Return the stored secrets that would follow a changed destination."""

    def _changed(key: str) -> bool:
        return key in values and not _same_destination(
            field_map.get(key), values[key], stored_value(key)
        )

    if not any(_changed(key) for key in destination_keys):
        return []

    def _supplied(key: str) -> bool:
        value = values.get(key)
        return isinstance(value, str) and bool(value.strip())

    return [
        key for key in secret_keys if not _supplied(key) and stored_value(key) not in (None, "")
    ]


def _labels(keys: list[str], field_map: Mapping[str, FieldBase]) -> str:
    return " and ".join(field_map[key].label if key in field_map else key for key in keys)


def stored_secret_block_message(
    tab_name: str,
    action_key: str,
    values: Mapping[str, object],
    field_map: Mapping[str, FieldBase],
) -> str | None:
    """Return why a Test action must not run, or None when it may."""
    destinations = ACTION_SECRET_DESTINATIONS.get((tab_name, action_key))
    if destinations is None:
        return None

    from shelfmark.core.config import config

    missing = _stored_secrets_left_behind(*destinations, values, field_map, config.get)
    if not missing:
        return None

    return _ADDRESS_CHANGED_MESSAGE.format(labels=_labels(missing, field_map))


def stored_secret_save_block_message(tab_name: str, values: Mapping[str, object]) -> str | None:
    """Return why saving ``values`` must be refused, or None when it may go ahead."""
    from shelfmark.core.settings_registry import (
        get_setting_value,
        get_settings_field_map,
        is_value_from_env,
    )

    field_map = {
        key: field for key, (field, _) in get_settings_field_map(tab_name=tab_name).items()
    }

    def _from_env(key: str) -> bool:
        return key in field_map and is_value_from_env(field_map[key])

    def _saved(key: str) -> object:
        return get_setting_value(field_map[key], tab_name) if key in field_map else None

    saved_values = {key: value for key, value in values.items() if not _from_env(key)}

    missing: list[str] = []
    for (entry_tab, _action), destinations in ACTION_SECRET_DESTINATIONS.items():
        if entry_tab != tab_name:
            continue
        for key in _stored_secrets_left_behind(*destinations, saved_values, field_map, _saved):
            if not _from_env(key) and key not in missing:
                missing.append(key)

    if not missing:
        return None

    return _SAVE_ADDRESS_CHANGED_MESSAGE.format(labels=_labels(missing, field_map))
