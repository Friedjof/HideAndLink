"""Utilities for decoding serial payloads into structured message objects."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Dict, List, Optional, Sequence

from .models import Message


def decode_escape_sequences(value: str) -> str:
    """Interpret common escape sequences so CLI arguments behave as expected."""
    return value.encode("utf-8").decode("unicode_escape")


def parse_message(line: str) -> Message:
    """Transform a raw serial line into a :class:`Message` instance."""
    timestamp = datetime.now()
    try:
        parsed = json.loads(line)
    except json.JSONDecodeError:
        return Message(timestamp=timestamp, raw=line, kind="raw")

    event = parsed.get("event")
    if isinstance(event, str):
        event_lower = event.lower()
        if event_lower == "tx_result":
            status = parsed.get("status", "unknown")
            mac = parsed.get("dst_mac", "?")
            text = f"TX result -> {mac}: {status}"
            return Message(timestamp=timestamp, raw=text, kind="control", parsed=parsed)
        if event_lower == "tx_queued":
            status = parsed.get("status", "unknown")
            length = parsed.get("length")
            details = f"TX queued len={length} status={status}"
            if status != "ok" and "error_code" in parsed:
                details += f" error={parsed['error_code']}"
            return Message(timestamp=timestamp, raw=details, kind="control", parsed=parsed)
        # Unknown event payload: surface as system log for visibility
        return Message(timestamp=timestamp, raw=line, kind="system", parsed=parsed)

    inner: Optional[Dict[str, object]] = None
    data_value = parsed.get("data")
    if isinstance(data_value, str):
        try:
            candidate = json.loads(data_value)
        except json.JSONDecodeError:
            inner = None
        else:
            if isinstance(candidate, dict):
                inner = candidate
    elif isinstance(data_value, dict):
        inner = data_value

    return Message(timestamp=timestamp, raw=line, parsed=parsed, inner=inner, kind="incoming")


def append_system_lines(messages: List[Message], lines: Sequence[str], kind: str = "system") -> None:
    """Log helper lines with the supplied *kind*."""
    if not lines:
        return
    timestamp = datetime.now()
    for line in lines:
        messages.append(Message(timestamp=timestamp, raw=line, kind=kind))


def append_sent_message(messages: List[Message], payload: str) -> None:
    """Record an outbound payload in the log."""
    messages.append(Message(timestamp=datetime.now(), raw=payload, kind="sent"))
