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


def append_system_lines(messages: List[Message], lines: Sequence[str]) -> None:
    """Log helper lines as system messages."""
    if not lines:
        return
    timestamp = datetime.now()
    for line in lines:
        messages.append(Message(timestamp=timestamp, raw=line, kind="system"))
