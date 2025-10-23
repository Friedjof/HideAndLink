"""Filtering logic for incoming messages."""

from __future__ import annotations

from typing import Dict, Sequence, Set

from .config import GAME_STATE_LOOKUP, GAME_STATES, MESSAGE_TYPE_LOOKUP, MESSAGE_TYPES
from .models import FilterConfig, Message


def matches_filters(message: Message, filters: FilterConfig) -> bool:
    """Return True if the message passes the user-defined filters."""
    if not filters.is_active():
        return True

    if message.parsed is None:
        return False

    if filters.mac:
        mac_value = message.parsed.get("src_mac")
        if not isinstance(mac_value, str) or mac_value.lower() != filters.mac.lower():
            return False

    if filters.rssi_min is not None:
        rssi_value = message.parsed.get("rssi")
        try:
            rssi = int(rssi_value)
        except (TypeError, ValueError):
            return False
        if rssi < filters.rssi_min:
            return False

    if filters.types:
        if not message.inner or not isinstance(message.inner.get("type"), int):
            return False
        if message.inner["type"] not in filters.types:
            return False

    if filters.states:
        if not message.inner or not isinstance(message.inner.get("state"), int):
            return False
        if message.inner["state"] not in filters.states:
            return False

    return True


def _parse_enum_tokens(value: str, lookup: Dict[str, int]) -> Set[int]:
    tokens = value.split(",")
    result: Set[int] = set()
    for token in tokens:
        token = token.strip()
        if not token:
            continue
        lower = token.lower().replace("-", "_")
        if lower in lookup:
            result.add(lookup[lower])
            continue
        try:
            number = int(token, 10)
        except ValueError as exc:
            raise ValueError(f"Unknown value '{token}'") from exc
        result.add(number)
    return result


def apply_filter_command(filters: FilterConfig, command: str) -> str:
    """Update filters according to the command payload."""
    args = command.strip()
    if not args or args.lower() in {"show", "status"}:
        return f"Filters: {filters.summary()}"

    if args.lower() in {"clear", "reset"}:
        filters.mac = None
        filters.rssi_min = None
        filters.types.clear()
        filters.states.clear()
        return "Cleared all filters."

    changes: list[str] = []

    for token in args.split():
        if "=" not in token:
            raise ValueError(f"Invalid filter token '{token}'. Expected key=value.")
        key, value = token.split("=", 1)
        key = key.strip().lower()
        value = value.strip()

        if key.startswith("mac"):
            if value.lower() in {"", "none", "clear"}:
                filters.mac = None
                changes.append("mac cleared")
            else:
                filters.mac = value.upper()
                changes.append(f"mac={filters.mac}")
        elif key.startswith("rssi"):
            if value.lower() in {"", "none", "clear"}:
                filters.rssi_min = None
                changes.append("rssi cleared")
            else:
                try:
                    filters.rssi_min = int(value)
                except ValueError as exc:
                    raise ValueError(f"Invalid RSSI value '{value}'.") from exc
                changes.append(f"rssi≥{filters.rssi_min}")
        elif key.startswith("type"):
            values = _parse_enum_tokens(value, MESSAGE_TYPE_LOOKUP)
            filters.types = values
            label = ",".join(MESSAGE_TYPES.get(val, str(val)) for val in sorted(values))
            changes.append(f"type={label}")
        elif key.startswith("state"):
            values = _parse_enum_tokens(value, GAME_STATE_LOOKUP)
            filters.states = values
            label = ",".join(GAME_STATES.get(val, str(val)) for val in sorted(values))
            changes.append(f"state={label}")
        else:
            raise ValueError(f"Unknown filter key '{key}'.")

    return "Updated filters: " + ", ".join(changes)
