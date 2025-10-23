"""Curses based terminal UI for the ESP-NOW console."""

from __future__ import annotations

import curses
import queue
from typing import Callable, Dict, List, Optional

from .commands import handle_command
from .config import LOG_PAD, PROMPT, REFRESH_MS
from .filters import matches_filters
from .messages import append_system_lines, parse_message
from .models import FilterConfig, Message


def _resize_windows(
    stdscr: "curses._CursesWindow",
) -> tuple["curses._CursesWindow", "curses._CursesWindow", "curses._CursesWindow"]:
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


def run(
    stdscr: "curses._CursesWindow",
    message_queue: "queue.Queue[str]",
    notification_queue: "queue.Queue[str]",
    send_callback: Callable[[str], bool],
    history: List[str],
    filters: FilterConfig,
    saved_commands: Dict[int, str],
) -> None:
    """Main curses loop that renders the UI and reacts to user input."""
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
                payload = message_queue.get_nowait()
                if not paused:
                    messages.append(parse_message(payload))
        except queue.Empty:
            pass

        try:
            while True:
                status = notification_queue.get_nowait()
        except queue.Empty:
            pass

        new_size = stdscr.getmaxyx()
        if new_size != current_size:
            curses.resize_term(0, 0)
            log_win, status_win, input_win = _resize_windows(stdscr)
            _apply_window_colors(stdscr, log_win, status_win, input_win, colors)
            current_size = new_size

        visible_messages = [msg for msg in messages if matches_filters(msg, filters)]
        log_height, log_width = log_win.getmaxyx()
        visible_messages = visible_messages[-log_height:]

        log_win.erase()
        for idx, msg in enumerate(visible_messages):
            line = msg.display(log_width)
            try:
                if colors:
                    if msg.kind == "system":
                        log_win.attrset(colors["system"])
                    elif msg.kind == "raw":
                        log_win.attrset(colors["raw"])
                    else:
                        log_win.attrset(colors["log"])
                log_win.addnstr(idx, 0, line, log_width - 1)
            except curses.error:
                pass
        if colors:
            log_win.attrset(colors["log"])
        log_win.noutrefresh()

        command_hint: Optional[str] = None
        if input_buffer in {"/", ":"}:
            command_hint = "Commands: /filter, /filter show, /filter clear, /save, /show, /run, /stop, /start, /clear, /help, /quit"
        elif input_buffer.startswith(("/", ":")):
            body = input_buffer[1:].strip().lower()
            saved_slots = ", ".join(str(idx) for idx in sorted(saved_commands)) or "none"
            if body.startswith("filter"):
                command_hint = "Examples: /filter type=heartbeat state=searching rssi=-50 | /filter mac=64:E8:33:84:38:28"
            elif body.startswith("save"):
                command_hint = f"Examples: /save 1 '{{\"type\":0,\"state\":1}}' | /save delete 1 | /save clear | /save list | Saved slots: {saved_slots}"
            elif body.startswith("run"):
                command_hint = f"Usage: /run <index> | Saved slots: {saved_slots}"
            elif body.startswith("show"):
                command_hint = f"Shows all saved payloads. Slots: {saved_slots}"
            elif body.startswith("stop"):
                command_hint = "Usage: /stop (pause logging of new messages)."
            elif body.startswith("start"):
                command_hint = "Usage: /start (resume logging of new messages)."
            elif body.startswith("clear"):
                command_hint = "Usage: /clear (remove all messages from the log view)."
            else:
                command_hint = "Commands: /filter, /filter show, /filter clear, /save, /show, /run, /stop, /start, /clear, /help, /quit"

        status_win.erase()
        status_line = f"{status}"
        if command_hint:
            status_line += f" | {command_hint}"
        status_line += f" | Filters: {filters.summary()}"
        try:
            if colors:
                status_win.attrset(colors["status"])
            status_win.addnstr(0, 0, status_line, status_win.getmaxyx()[1] - 1)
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

        if ch in (3, 4):  # Ctrl+C / Ctrl+D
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
                    result = handle_command(trimmed, filters, saved_commands)
                except KeyboardInterrupt:
                    raise
                except ValueError as exc:
                    status = f"Command error: {exc}"
                else:
                    if result.clear_log:
                        messages.clear()
                    if result.log_lines:
                        append_system_lines(messages, result.log_lines)
                    if result.pause is not None:
                        paused = result.pause
                    if result.send_payload is not None:
                        success = send_callback(result.send_payload)
                        if not success:
                            status = "Send failed."
                        else:
                            status = result.status or "Sent saved payload."
                    elif result.status:
                        status = result.status
            elif trimmed:
                success = send_callback(line)
                status = "Sent payload." if success else "Send failed."
            continue

        if ch == curses.KEY_LEFT:
            if cursor > 0:
                cursor -= 1
            continue
        if ch == curses.KEY_RIGHT:
            if cursor < len(input_buffer):
                cursor += 1
            continue
        if ch == curses.KEY_HOME:
            cursor = 0
            continue
        if ch == curses.KEY_END:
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
            _apply_window_colors(stdscr, log_win, status_win, input_win, colors)
            current_size = stdscr.getmaxyx()
            continue

        if 32 <= ch <= 126:
            char = chr(ch)
            input_buffer = input_buffer[:cursor] + char + input_buffer[cursor:]
            cursor += 1
            continue
