"""Top level orchestration for the ESP-NOW console."""

from __future__ import annotations

import argparse
import queue
import signal
import threading
from typing import Dict, List

import curses

from .messages import decode_escape_sequences
from .models import FilterConfig
from .serial_worker import SerialReader, open_serial
from .storage import load_history, load_saved_commands, save_history, save_saved_commands
from .ui import run as run_ui


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Interactive ESP-NOW serial console with filters and TUI."
    )
    parser.add_argument(
        "--port",
        required=True,
        help="Serial port (e.g. /dev/ttyACM0 or COM3).",
    )
    parser.add_argument(
        "--baudrate",
        type=int,
        default=9600,
        help="Serial baud rate (default: 9600).",
    )
    parser.add_argument(
        "--newline",
        default="\\n",
        help="Escape sequence appended to each line (default: \\n).",
    )
    parser.add_argument(
        "--encoding",
        default="utf-8",
        help="Text encoding for outgoing data (default: utf-8).",
    )
    parser.add_argument(
        "--history-file",
        default="~/.hideandlink_station_history",
        help="Path to the command history file (default: ~/.hideandlink_station_history).",
    )
    return parser


def _install_signal_handlers(stop_event: threading.Event) -> None:
    def _handler(signum: int, frame) -> None:  # pragma: no cover - signal handler
        stop_event.set()

    signal.signal(signal.SIGINT, _handler)
    signal.signal(signal.SIGTERM, _handler)


def run(argv: List[str] | None = None) -> int:
    """Parse CLI arguments and start the curses UI."""
    parser = build_parser()
    args = parser.parse_args(argv)

    newline = decode_escape_sequences(args.newline)
    history = load_history(args.history_file)
    saved_commands: Dict[int, str] = load_saved_commands(args.history_file)
    filters = FilterConfig()

    ser = open_serial(args.port, args.baudrate, timeout=0.1)
    stop_event = threading.Event()
    _install_signal_handlers(stop_event)

    message_queue: "queue.Queue[str]" = queue.Queue()
    notification_queue: "queue.Queue[str]" = queue.Queue()

    def on_line(text: str) -> None:
        message_queue.put(text)

    def on_error(msg: str) -> None:
        notification_queue.put(msg)
        stop_event.set()

    reader = SerialReader(ser, on_line, on_error, stop_event)
    reader.start()

    def send_payload(payload: str) -> bool:
        data = f"{payload}{newline}".encode(args.encoding, errors="replace")
        try:
            ser.write(data)
            ser.flush()
        except Exception as exc:  # pragma: no cover - serial failure
            notification_queue.put(f"Serial write error: {exc}")
            stop_event.set()
            return False
        return True

    try:
        curses.wrapper(
            run_ui,
            message_queue,
            notification_queue,
            send_payload,
            history,
            filters,
            saved_commands,
        )
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        reader.join(timeout=1.0)
        ser.close()
        save_history(args.history_file, history)
        save_saved_commands(args.history_file, saved_commands)

    return 0
