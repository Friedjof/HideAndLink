"""Data models used across the console implementation."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Set

from .config import GAME_STATES, MESSAGE_TYPES


@dataclass
class FilterConfig:
    """Mutable filter settings that can be adjusted at runtime via commands."""

    mac: Optional[str] = None
    rssi_min: Optional[int] = None
    types: Set[int] = field(default_factory=set)
    states: Set[int] = field(default_factory=set)

    def is_active(self) -> bool:
        return any(
            (
                self.mac,
                self.rssi_min is not None,
                bool(self.types),
                bool(self.states),
            )
        )

    def summary(self) -> str:
        parts: List[str] = []
        if self.mac:
            parts.append(f"mac={self.mac}")
        if self.rssi_min is not None:
            parts.append(f"rssi≥{self.rssi_min}")
        if self.types:
            labels = ",".join(MESSAGE_TYPES.get(value, str(value)) for value in sorted(self.types))
            parts.append(f"type={labels}")
        if self.states:
            labels = ",".join(GAME_STATES.get(value, str(value)) for value in sorted(self.states))
            parts.append(f"state={labels}")
        return " | ".join(parts) if parts else "none"


@dataclass
class Message:
    """Represents a line in the log window."""

    timestamp: datetime
    raw: str
    kind: str = "incoming"
    parsed: Optional[Dict[str, object]] = None
    inner: Optional[Dict[str, object]] = None

    def type_label(self) -> Optional[str]:
        if not self.inner:
            return None
        value = self.inner.get("type")
        if isinstance(value, int):
            return MESSAGE_TYPES.get(value, str(value))
        return None

    def state_label(self) -> Optional[str]:
        if not self.inner:
            return None
        value = self.inner.get("state")
        if isinstance(value, int):
            return GAME_STATES.get(value, str(value))
        return None

    def display(self, width: int) -> str:
        timestamp = self.timestamp.strftime("%H:%M:%S")
        space = max(0, width - 1)

        if self.parsed is None:
            if self.kind == "system":
                label = "SYSTEM"
            elif self.kind == "sent":
                label = "SENT"
            elif self.kind == "control":
                label = "CONTROL"
            else:
                label = "RAW"
            return f"[{timestamp}] {label} {self.raw}"[:space]

        src_mac = self.parsed.get("src_mac", "?")
        rssi = self.parsed.get("rssi", "?")
        extras: List[str] = []
        type_label = self.type_label()
        state_label = self.state_label()
        if type_label:
            extras.append(f"type={type_label}")
        if state_label:
            extras.append(f"state={state_label}")
        extras.append(f"rssi={rssi}")

        data_repr = self.inner if isinstance(self.inner, dict) else self.parsed.get("data")
        if isinstance(data_repr, (dict, list)):
            data_text = json.dumps(data_repr, ensure_ascii=False)
        else:
            data_text = str(data_repr)

        base = f"[{timestamp}] {src_mac} {' '.join(extras)} {data_text}"
        return base[:space]


@dataclass
class CommandResult:
    """Outcome of a command execution."""

    status: str = ""
    send_payload: Optional[str] = None
    log_lines: List[str] = field(default_factory=list)
    log_kind: str = "system"
    pause: Optional[bool] = None
    clear_log: bool = False


@dataclass
class PeerInfo:
    """Aggregated metadata about a peer observed via ESP-NOW traffic."""

    mac: str
    last_seen: datetime
    last_rssi: Optional[int] = None
    last_event: str = ""
    last_state: Optional[str] = None
