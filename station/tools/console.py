#!/usr/bin/env python3
import argparse
import curses
import json
import os
import queue
import signal
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Sequence, Set, Tuple

try:
    import serial  # type: ignore
except ImportError as exc:  # pragma: no cover - dependency guard
    print("pyserial is required. Install via `uv add pyserial`.", file=sys.stderr)
    raise SystemExit(1) from exc

PROMPT = "SEND> "
LOG_PAD = 2  # status + input rows
REFRESH_MS = 100

MESSAGE_TYPES = {
    0: "HEARTBEAT",
    1: "FOUND_PLAYER",
    2: "START_GAME",
}
MESSAGE_TYPE_LOOKUP = {v.lower(): k for k, v in MESSAGE_TYPES.items()}

GAME_STATES = {
    0: "IDLE",
    1: "SEARCHING",
    2: "HIDING",
    3: "TIMEOUT",
    4: "GAMEOVER",
}
GAME_STATE_LOOKUP = {v.lower(): k for k, v in GAME_STATES.items()}


@dataclass
class FilterConfig:
    mac: Optional[str] = None
    rssi_min: Optional[int] = None
    types: Set[int] = field(default_factory=set)
    states: Set[int] = field(default_factory=set)

    def is_active(self) -> bool:
        return any(
            value
            for value in (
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
            labels = ",".join(MESSAGE_TYPES.get(t, str(t)) for t in sorted(self.types))
            parts.append(f"type={labels}")
        if self.states:
            labels = ",".join(GAME_STATES.get(s, str(s)) for s in sorted(self.states))
            parts.append(f"state={labels}")
        return " | ".join(parts) if parts else "none"


@dataclass
class Message:
    timestamp: datetime
    raw: str
    parsed: Optional[dict] = None
    inner: Optional[dict] = None
    kind: str = "incoming"

    def type_label(self) -> Optional[str]:
        if not self.inner:
            return None
        value = self.inner.get("type")
        if not isinstance(value, int):
            return None
        return MESSAGE_TYPES.get(value, str(value))

    def state_label(self) -> Optional[str]:
        if not self.inner:
            return None
        value = self.inner.get("state")
        if not isinstance(value, int):
            return None
        return GAME_STATES.get(value, str(value))

    def display(self, width: int) -> str:
        timestamp = self.timestamp.strftime("%H:%M:%S")
        if self.parsed is None:
            label = "SYSTEM" if self.kind == "system" else "RAW"
            base = f"[{timestamp}] {label} {self.raw}"
            return base[: max(0, width - 1)]

        src_mac = self.parsed.get("src_mac", "?")
        rssi = self.parsed.get("rssi", "?")
        type_label = self.type_label()
        state_label = self.state_label()
        extras = []
        if type_label:
            extras.append(f"type={type_label}")
        if state_label:
            extras.append(f"state={state_label}")
        extras.append(f"rssi={rssi}")
        data_repr = self.inner if self.inner is not None else self.parsed.get("data")
        data_text = json.dumps(data_repr, ensure_ascii=False) if isinstance(data_repr, (dict, list)) else str(data_repr)
        base = f"[{timestamp}] {src_mac} {' '.join(extras)} {data_text}"
        return base[: max(0, width - 1)]


@dataclass
class CommandResult:
    status: str = ""
    send_payload: Optional[str] = None
    log_lines: List[str] = field(default_factory=list)
    pause: Optional[bool] = None


class SerialReader(threading.Thread):
    def __init__(
        self,
        port: serial.Serial,
        out_queue: "queue.Queue[Tuple[str, str]]",
        stop_event: threading.Event,
    ) -> None:
        super().__init__(daemon=True)
        self.port = port
        self.queue = out_queue
        self.stop_event = stop_event

    def run(self) -> None:
        buffer = bytearray()
        while not self.stop_event.is_set():
            try:
                data = self.port.read(self.port.in_waiting or 1)
            except serial.SerialException as exc:
                self.queue.put(("error", f"Serial read error: {exc}"))
                self.stop_event.set()
                return

            if data:
                buffer.extend(data)
                while b"\n" in buffer:
                    line, _, buffer = buffer.partition(b"\n")
                    line = line.rstrip(b"\r")
                    if not line:
                        continue
                    try:
                        text = line.decode("utf-8")
                    except UnicodeDecodeError:
                        text = line.decode("latin-1", errors="replace")
                    self.queue.put(("line", text))
            else:
                time.sleep(0.01)


def _decode_escape_sequences(value: str) -> str:
    return value.encode("utf-8").decode("unicode_escape")


def _open_serial(port: str, baudrate: int, timeout: float) -> serial.Serial:
    try:
        return serial.Serial(port=port, baudrate=baudrate, timeout=timeout)
    except serial.SerialException as exc:
        print(f"Failed to open serial port {port}: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def _ensure_history_file(path: str) -> List[str]:
    histfile = os.path.expanduser(path)
    history: List[str] = []
    directory = os.path.dirname(histfile)
    if directory:
        os.makedirs(directory, exist_ok=True)
    if os.path.isfile(histfile):
        try:
            with open(histfile, "r", encoding="utf-8") as file:
                history = [line.rstrip("\n") for line in file]
        except OSError:
            history = []
    return history


def _save_history(path: str, history: Sequence[str]) -> None:
    histfile = os.path.expanduser(path)
    try:
        with open(histfile, "w", encoding="utf-8") as file:
            file.write("\n".join(history))
            if history:
                file.write("\n")
    except OSError:
        pass


def _saved_commands_path(history_path: str) -> str:
    histfile = os.path.expanduser(history_path)
    return histfile + ".saved.json"


def _load_saved_commands(path: str) -> Dict[int, str]:
    filename = _saved_commands_path(path)
    if not os.path.isfile(filename):
        return {}
    try:
        with open(filename, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError, ValueError):
        return {}
    commands: Dict[int, str] = {}
    for key, value in data.items():
        try:
            idx = int(key)
        except (TypeError, ValueError):
            continue
        if isinstance(value, str):
            commands[idx] = value
    return commands


def _save_saved_commands(path: str, commands: Dict[int, str]) -> None:
    filename = _saved_commands_path(path)
    directory = os.path.dirname(filename)
    if directory:
        os.makedirs(directory, exist_ok=True)
    serializable = {str(key): value for key, value in sorted(commands.items())}
    try:
        with open(filename, "w", encoding="utf-8") as file:
            json.dump(serializable, file, ensure_ascii=False, indent=2)
    except OSError:
        pass


def _summarize_saved_commands(commands: Dict[int, str]) -> List[str]:
    if not commands:
        return ["Saved commands: none."]
    lines = ["Saved commands:"]
    for idx in sorted(commands.keys()):
        lines.append(f"  {idx}: {commands[idx]}")
    return lines


def _parse_message(line: str) -> Message:
    now = datetime.now()
    try:
        parsed = json.loads(line)
    except json.JSONDecodeError:
        return Message(timestamp=now, raw=line, kind="raw")

    inner = None
    data_value = parsed.get("data")
    if isinstance(data_value, str):
        try:
            inner_candidate = json.loads(data_value)
            if isinstance(inner_candidate, dict):
                inner = inner_candidate
        except json.JSONDecodeError:
            inner = None
    elif isinstance(data_value, dict):
        inner = data_value
    return Message(timestamp=now, raw=line, parsed=parsed, inner=inner, kind="incoming")


def _matches_filters(message: Message, filters: FilterConfig) -> bool:
    if not filters.is_active():
        return True

    if message.parsed is None:
        return False

    if filters.mac and isinstance(message.parsed.get("src_mac"), str):
        mac = message.parsed.get("src_mac", "").lower()
        if mac != filters.mac.lower():
            return False
    elif filters.mac:
        return False

    if filters.rssi_min is not None:
        try:
            rssi = int(message.parsed.get("rssi"))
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


def _append_system_lines(messages: List[Message], lines: Sequence[str]) -> None:
    if not lines:
        return
    now = datetime.now()
    for line in lines:
        messages.append(Message(timestamp=now, raw=line, kind="system"))


def _parse_enum_values(value: str, lookup: dict) -> Set[int]:
    result: Set[int] = set()
    for token in value.split(","):
        token = token.strip()
        if not token:
            continue
        key = token.lower()
        if key in lookup:
            result.add(int(lookup[key]))
            continue
        key = key.replace("-", "_")
        if key in lookup:
            result.add(int(lookup[key]))
            continue
        try:
            number = int(token, 10)
        except ValueError:
            raise ValueError(f"Unknown value '{token}'")
        result.add(number)
    return result


def _apply_filter_command(filters: FilterConfig, command: str) -> str:
    args = command.strip()
    if not args or args.lower() in {"show", "status"}:
        return f"Filters: {filters.summary()}"

    if args.lower() in {"clear", "reset"}:
        filters.mac = None
        filters.rssi_min = None
        filters.types.clear()
        filters.states.clear()
        return "Cleared all filters."

    tokens = args.split()
    updates: List[str] = []

    for token in tokens:
        if "=" not in token:
            raise ValueError(f"Invalid filter token '{token}'. Expected key=value.")
        key, value = token.split("=", 1)
        key = key.strip().lower()
        value = value.strip()
        if key.startswith("mac"):
            if value.lower() in {"", "none", "clear"}:
                filters.mac = None
                updates.append("mac cleared")
            else:
                filters.mac = value.upper()
                updates.append(f"mac={filters.mac}")
        elif key.startswith("rssi"):
            if value.lower() in {"", "none", "clear"}:
                filters.rssi_min = None
                updates.append("rssi cleared")
            else:
                try:
                    filters.rssi_min = int(value)
                except ValueError as exc:
                    raise ValueError(f"Invalid RSSI value '{value}'.") from exc
                updates.append(f"rssi≥{filters.rssi_min}")
        elif key.startswith("type"):
            values = _parse_enum_values(value, MESSAGE_TYPE_LOOKUP)
            filters.types = values
            updates.append(
                "type=" + ",".join(MESSAGE_TYPES.get(v, str(v)) for v in sorted(values))
            )
        elif key.startswith("state"):
            values = _parse_enum_values(value, GAME_STATE_LOOKUP)
            filters.states = values
            updates.append(
                "state=" + ",".join(GAME_STATES.get(v, str(v)) for v in sorted(values))
            )
        else:
            raise ValueError(f"Unknown filter key '{key}'.")

    return "Updated filters: " + ", ".join(updates)


def _format_status(filters: FilterConfig, status: str, hint: Optional[str]) -> str:
    parts: List[str] = [status]
    if hint:
        parts.append(hint)
    parts.append(f"Filters: {filters.summary()}")
    return " | ".join(parts)


def _send_serial(
    ser: serial.Serial, payload: bytes, status_queue: "queue.Queue[str]"
) -> None:
    try:
        ser.write(payload)
        ser.flush()
    except serial.SerialException as exc:
        status_queue.put(f"Serial write error: {exc}")


def _handle_command(
    line: str,
    filters: FilterConfig,
    saved_commands: Dict[int, str],
) -> CommandResult:
    if not line:
        return CommandResult()
    if line.startswith(("/", ":")):
        command = line[1:].strip()
    else:
        command = line.strip()

    if not command:
        return CommandResult()

    name, _, remainder = command.partition(" ")
    name = name.lower()
    remainder = remainder.strip()

    if name in {"filter", "f"}:
        return CommandResult(status=_apply_filter_command(filters, remainder))
    if name in {"quit", "exit", "q"}:
        raise KeyboardInterrupt
    if name in {"help", "?"}:
        help_lines = [
            "Commands:",
            "  /filter <k=v>...        Filter incoming packets (type/state/mac/rssi).",
            "  /filter show            Display current filters.",
            "  /filter clear           Reset all filters.",
            "  /save <slot> <payload>  Save a payload to a numeric slot.",
            "  /save list              List saved payloads.",
            "  /save delete <slot>     Remove a saved payload.",
            "  /save clear             Remove all saved payloads.",
            "  /run <slot>             Send a saved payload.",
            "  /show                   List saved payloads.",
            "  /stop                   Pause capturing new messages.",
            "  /start                  Resume capturing new messages.",
            "  /help                   Show this help.",
            "  /quit                   Exit the console.",
            "Examples:",
            "  /filter type=heartbeat state=searching rssi=-50",
            "  /save 1 '{\"type\":0,\"state\":1}'",
            "  /run 1",
        ]
        return CommandResult(status="Help displayed.", log_lines=help_lines)
    if name in {"save"}:
        if remainder.lower() in {"list", "show"}:
            lines = _summarize_saved_commands(saved_commands)
            return CommandResult(status="Saved commands listed.", log_lines=lines)
        if remainder.lower().startswith("delete"):
            _, _, tail = remainder.partition(" ")
            tail = tail.strip()
            if not tail:
                raise ValueError("Usage: /save delete <index>")
            try:
                idx = int(tail)
            except ValueError as exc:
                raise ValueError("Command slot must be an integer.") from exc
            if idx in saved_commands:
                del saved_commands[idx]
                lines = _summarize_saved_commands(saved_commands)
                return CommandResult(
                    status=f"Deleted saved command {idx}.", log_lines=lines
                )
            return CommandResult(status=f"No saved command for slot {idx}.")
        if remainder.lower() in {"clear", "reset"}:
            saved_commands.clear()
            return CommandResult(
                status="Cleared saved commands.",
                log_lines=["Saved commands cleared."],
            )
        idx_token, sep, payload = remainder.partition(" ")
        if not sep or not payload.strip():
            raise ValueError("Usage: /save <index> <value>")
        try:
            idx = int(idx_token)
        except ValueError as exc:
            raise ValueError("Command slot must be an integer.") from exc
        payload = payload.strip()
        if len(payload) >= 2 and payload[0] == payload[-1] and payload[0] in {"'", '"'}:
            payload = payload[1:-1]
        saved_commands[idx] = payload
        lines = _summarize_saved_commands(saved_commands)
        return CommandResult(status=f"Saved slot {idx}.", log_lines=lines)
    if name in {"run"}:
        if not remainder:
            raise ValueError("Usage: /run <index>")
        try:
            idx = int(remainder)
        except ValueError as exc:
            raise ValueError("Command slot must be an integer.") from exc
        if idx not in saved_commands:
            raise ValueError(f"No saved command for slot {idx}.")
        payload = saved_commands[idx]
        return CommandResult(
            status=f"Sent saved command {idx}.",
            send_payload=payload,
        )
    if name in {"show"}:
        lines = _summarize_saved_commands(saved_commands)
        return CommandResult(status="Saved commands listed.", log_lines=lines)
    if name in {"stop"}:
        if remainder:
            raise ValueError("Usage: /stop")
        return CommandResult(
            status="Capture paused.",
            log_lines=["Capture paused. Incoming messages will be dropped."],
            pause=True,
        )
    if name in {"start"}:
        if remainder:
            raise ValueError("Usage: /start")
        return CommandResult(
            status="Capture resumed.",
            log_lines=["Capture resumed. Incoming messages will be logged."],
            pause=False,
        )

    raise ValueError(f"Unknown command '{name}'.")


def _resize_windows(
    stdscr: "curses._CursesWindow",
) -> Tuple["curses._CursesWindow", "curses._CursesWindow", "curses._CursesWindow"]:
    height, width = stdscr.getmaxyx()
    log_height = max(1, height - LOG_PAD)
    status_y = log_height
    input_y = min(height - 1, log_height + 1)

    log_win = curses.newwin(log_height, width, 0, 0)
    status_win = curses.newwin(1, width, status_y, 0)
    input_win = curses.newwin(1, width, input_y, 0)

    log_win.scrollok(True)
    log_win.idlok(True)
    input_win.keypad(True)
    stdscr.keypad(True)

    return log_win, status_win, input_win


def _apply_window_colors(
    stdscr: "curses._CursesWindow",
    log_win: "curses._CursesWindow",
    status_win: "curses._CursesWindow",
    input_win: "curses._CursesWindow",
    colors: Dict[str, int],
) -> None:
    if not colors:
        return
    stdscr.bkgd(" ", colors["log"])
    log_win.bkgd(" ", colors["log"])
    status_win.bkgd(" ", colors["status"])
    input_win.bkgd(" ", colors["input"])


def _main_loop(
    stdscr: "curses._CursesWindow",
    ser: serial.Serial,
    message_queue: "queue.Queue[Tuple[str, str]]",
    notification_queue: "queue.Queue[str]",
    stop_event: threading.Event,
    newline: str,
    encoding: str,
    history: List[str],
    filters: FilterConfig,
    saved_commands: Dict[int, str],
) -> None:
    colors: Dict[str, int] = {}
    if curses.has_colors():
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_WHITE, curses.COLOR_BLACK)
        curses.init_pair(2, curses.COLOR_YELLOW, curses.COLOR_BLACK)
        curses.init_pair(3, curses.COLOR_CYAN, curses.COLOR_BLACK)
        curses.init_pair(4, curses.COLOR_GREEN, curses.COLOR_BLACK)
        curses.init_pair(5, curses.COLOR_MAGENTA, curses.COLOR_BLACK)
        colors = {
            "log": curses.color_pair(1),
            "status": curses.color_pair(2),
            "input": curses.color_pair(3),
            "system": curses.color_pair(4),
            "raw": curses.color_pair(5),
        }
    curses.curs_set(1)
    stdscr.timeout(REFRESH_MS)

    log_win, status_win, input_win = _resize_windows(stdscr)
    _apply_window_colors(stdscr, log_win, status_win, input_win, colors)
    current_size = stdscr.getmaxyx()

    messages: List[Message] = []
    status = "Connected"
    input_buffer = ""
    cursor = 0
    history_index = len(history)
    paused = False

    while True:
        try:
            while True:
                kind, payload = message_queue.get_nowait()
                if kind == "line":
                    if paused:
                        continue
                    messages.append(_parse_message(payload))
                elif kind == "error":
                    notification_queue.put(payload)
                    stop_event.set()
                else:
                    notification_queue.put(payload)
        except queue.Empty:
            pass

        try:
            while True:
                status = notification_queue.get_nowait()
        except queue.Empty:
            pass

        if stop_event.is_set():
            status = "Disconnected"

        new_size = stdscr.getmaxyx()
        if new_size != current_size:
            curses.resize_term(0, 0)
            log_win, status_win, input_win = _resize_windows(stdscr)
            _apply_window_colors(stdscr, log_win, status_win, input_win, colors)
            current_size = new_size

        height, width = log_win.getmaxyx()
        visible_messages = [
            msg for msg in messages if _matches_filters(msg, filters)
        ]
        visible_messages = visible_messages[-height:]

        log_win.erase()
        for idx, message in enumerate(visible_messages):
            line = message.display(width)
            try:
                if colors:
                    if message.kind == "system":
                        log_win.attrset(colors["system"])
                    elif message.kind == "raw":
                        log_win.attrset(colors["raw"])
                    else:
                        log_win.attrset(colors["log"])
                log_win.addnstr(idx, 0, line, width - 1)
            except curses.error:
                pass
        if colors:
            log_win.attrset(colors["log"])
        log_win.noutrefresh()

        command_hint: Optional[str] = None
        if input_buffer in {"/", ":"}:
            command_hint = (
                "Commands: /filter, /filter show, /filter clear, /save, /show, /run, /stop, /start, /help, /quit"
            )
        elif input_buffer.startswith(("/", ":")):
            body = input_buffer[1:]
            stripped = body.strip().lower()
            if stripped.startswith("filter"):
                command_hint = (
                    "Examples: /filter type=heartbeat state=searching rssi=-50 | "
                    "/filter mac=64:E8:33:84:38:28"
                )
            elif stripped.startswith("save"):
                saved_keys = ", ".join(
                    str(idx) for idx in sorted(saved_commands.keys())
                ) or "none"
                command_hint = (
                    "Examples: /save 1 '{\"type\":0,\"state\":1}' | /save delete 1 | /save clear | /save list | "
                    f"Saved slots: {saved_keys}"
                )
            elif stripped.startswith("run"):
                saved_keys = ", ".join(
                    str(idx) for idx in sorted(saved_commands.keys())
                ) or "none"
                command_hint = f"Usage: /run <index> | Saved slots: {saved_keys}"
            elif stripped.startswith("show"):
                saved_keys = ", ".join(
                    str(idx) for idx in sorted(saved_commands.keys())
                ) or "none"
                command_hint = f"Shows all saved payloads. Slots: {saved_keys}"
            elif stripped.startswith("stop"):
                command_hint = "Usage: /stop (pause logging of new messages)."
            elif stripped.startswith("start"):
                command_hint = "Usage: /start (resume logging of new messages)."
            else:
                command_hint = (
                    "Commands: /filter, /filter show, /filter clear, /save, /show, /run, /stop, /start, /help, /quit"
                )

        status_text = _format_status(filters, status, command_hint)
        status_win.erase()
        try:
            if colors:
                status_win.attrset(colors["status"])
            status_win.addnstr(0, 0, status_text, status_win.getmaxyx()[1] - 1)
        except curses.error:
            pass
        status_win.noutrefresh()

        input_win.erase()
        prompt_line = f"{PROMPT}{input_buffer}"
        input_width = input_win.getmaxyx()[1]
        try:
            if colors:
                input_win.attrset(colors["input"])
            input_win.addnstr(0, 0, prompt_line, max(0, input_width - 1))
        except curses.error:
            pass
        available = max(0, input_width - len(PROMPT) - 1)
        input_pos = min(len(input_buffer), available)
        cursor_column = min(len(PROMPT) + input_pos, max(0, input_width - 1))
        try:
            input_win.move(0, cursor_column)
        except curses.error:
            pass
        input_win.noutrefresh()

        curses.doupdate()

        ch = stdscr.getch()
        if ch == -1:
            continue

        if ch in (3, 4):  # Ctrl+C, Ctrl+D
            raise KeyboardInterrupt
        if ch in (curses.KEY_ENTER, 10, 13):
            line = input_buffer
            input_buffer = ""
            cursor = 0
            if line:
                history.append(line)
            history_index = len(history)

            trimmed = line.strip()
            if trimmed.startswith("/") or trimmed.startswith(":"):
                try:
                    result = _handle_command(trimmed, filters, saved_commands)
                except KeyboardInterrupt:
                    raise
                except ValueError as exc:
                    status = f"Command error: {exc}"
                else:
                    if result.log_lines:
                        _append_system_lines(messages, result.log_lines)
                    if result.pause is not None:
                        paused = result.pause
                    if result.send_payload is not None:
                        payload = f"{result.send_payload}{newline}".encode(
                            encoding, errors="replace"
                        )
                        _send_serial(ser, payload, notification_queue)
                        status = result.status or "Sent saved payload."
                    elif result.status:
                        status = result.status
            elif trimmed:
                payload = f"{line}{newline}".encode(encoding, errors="replace")
                _send_serial(ser, payload, notification_queue)
                status = "Sent payload."
            continue

        if ch in (curses.KEY_LEFT,):
            if cursor > 0:
                cursor -= 1
            continue
        if ch in (curses.KEY_RIGHT,):
            if cursor < len(input_buffer):
                cursor += 1
            continue
        if ch in (curses.KEY_HOME,):
            cursor = 0
            continue
        if ch in (curses.KEY_END,):
            cursor = len(input_buffer)
            continue
        if ch in (curses.KEY_BACKSPACE, 127, 8):
            if cursor > 0:
                input_buffer = input_buffer[: cursor - 1] + input_buffer[cursor:]
                cursor -= 1
            continue
        if ch == curses.KEY_DC:
            if cursor < len(input_buffer):
                input_buffer = input_buffer[:cursor] + input_buffer[cursor + 1 :]
            continue
        if ch == curses.KEY_UP:
            if history:
                history_index = max(0, history_index - 1)
                input_buffer = history[history_index]
                cursor = len(input_buffer)
            continue
        if ch == curses.KEY_DOWN:
            if history:
                history_index = min(len(history), history_index + 1)
                if history_index == len(history):
                    input_buffer = ""
                else:
                    input_buffer = history[history_index]
                cursor = len(input_buffer)
            continue
        if ch == curses.KEY_RESIZE:
            log_win, status_win, input_win = _resize_windows(stdscr)
            current_size = stdscr.getmaxyx()
            continue

        if 32 <= ch <= 126:
            char = chr(ch)
            input_buffer = (
                input_buffer[:cursor] + char + input_buffer[cursor:]
            )
            cursor += 1
            continue


def _install_signal_handlers(stop_event: threading.Event) -> None:
    def _handler(signum: int, frame: Optional[object]) -> None:  # pragma: no cover - signal handler
        stop_event.set()

    signal.signal(signal.SIGINT, _handler)
    signal.signal(signal.SIGTERM, _handler)


def main() -> int:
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
        help="Escape sequence to append to each line (default: \\n).",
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
    args = parser.parse_args()

    newline = _decode_escape_sequences(args.newline)
    history = _ensure_history_file(args.history_file)
    saved_commands = _load_saved_commands(args.history_file)
    filters = FilterConfig()

    ser = _open_serial(args.port, args.baudrate, timeout=0.1)
    stop_event = threading.Event()
    _install_signal_handlers(stop_event)

    message_queue: "queue.Queue[Tuple[str, str]]" = queue.Queue()
    notification_queue: "queue.Queue[str]" = queue.Queue()

    reader = SerialReader(ser, message_queue, stop_event)
    reader.start()

    try:
        curses.wrapper(
            _main_loop,
            ser,
            message_queue,
            notification_queue,
            stop_event,
            newline,
            args.encoding,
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
        _save_history(args.history_file, history)
        _save_saved_commands(args.history_file, saved_commands)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
