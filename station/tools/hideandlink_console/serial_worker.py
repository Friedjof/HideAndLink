"""Serial helper utilities."""

from __future__ import annotations

import threading
import time
from typing import Callable

try:
    import serial  # type: ignore
except ImportError as exc:  # pragma: no cover - dependency guard
    raise SystemExit("pyserial is required. Install via `uv add pyserial`.") from exc


def open_serial(port: str, baudrate: int, timeout: float) -> serial.Serial:
    """Open the serial port or abort the program with a clear error."""
    try:
        return serial.Serial(port=port, baudrate=baudrate, timeout=timeout)
    except serial.SerialException as exc:
        raise SystemExit(f"Failed to open serial port {port}: {exc}") from exc


class SerialReader(threading.Thread):
    """Read raw lines from the serial port and push them to callbacks."""

    def __init__(
        self,
        ser: serial.Serial,
        on_line: Callable[[str], None],
        on_error: Callable[[str], None],
        stop_event: threading.Event,
    ) -> None:
        super().__init__(daemon=True)
        self._ser = ser
        self._on_line = on_line
        self._on_error = on_error
        self._stop_event = stop_event

    def run(self) -> None:
        buffer = bytearray()
        while not self._stop_event.is_set():
            try:
                chunk = self._ser.read(self._ser.in_waiting or 1)
            except serial.SerialException as exc:
                self._on_error(f"Serial read error: {exc}")
                self._stop_event.set()
                return

            if not chunk:
                time.sleep(0.01)
                continue

            buffer.extend(chunk)
            while b"\n" in buffer:
                line, _, buffer = buffer.partition(b"\n")
                line = line.rstrip(b"\r")
                if not line:
                    continue
                try:
                    text = line.decode("utf-8")
                except UnicodeDecodeError:
                    text = line.decode("latin-1", errors="replace")
                self._on_line(text)
