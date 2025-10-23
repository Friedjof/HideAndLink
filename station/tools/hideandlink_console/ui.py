"""Curses based terminal UI for the ESP-NOW console."""

from __future__ import annotations

import curses
import queue
from datetime import datetime
from typing import Callable, Dict, List, Optional

from .commands import handle_command
from .config import GAME_STATE_LETTERS, LOG_PAD, PROMPT, REFRESH_MS
from .filters import matches_filters
from .messages import append_sent_message, append_system_lines, parse_message
from .models import FilterConfig, Message, PeerInfo


def _resize_windows(
    stdscr: "curses._CursesWindow",
) -> tuple[
    "curses._CursesWindow",
    "curses._CursesWindow",
    "curses._CursesWindow",
    "curses._CursesWindow",
]:
    height, width = stdscr.getmaxyx()
    peers_width = max(18, min(32, width // 4))
    log_width = max(24, width - peers_width)
    if log_width < 24:
        log_width = max(24, width - 18)
        peers_width = max(18, width - log_width)

    input_height = 3
    status_height = 1
    log_height = max(1, height - (input_height + status_height))
    status_y = log_height
    input_y = status_y + status_height

    log_win = curses.newwin(log_height, log_width, 0, 0)
    peers_win = curses.newwin(log_height, peers_width, 0, log_width)
    status_win = curses.newwin(status_height, width, status_y, 0)
    input_win = curses.newwin(input_height, width, input_y, 0)

    log_win.scrollok(True)
    log_win.idlok(True)
    input_win.keypad(True)
    stdscr.keypad(True)

    return log_win, peers_win, status_win, input_win


def _apply_window_colors(
    stdscr: "curses._CursesWindow",
    log_win: "curses._CursesWindow",
    peers_win: "curses._CursesWindow",
    status_win: "curses._CursesWindow",
    input_win: "curses._CursesWindow",
    colors: Dict[str, int],
) -> None:
    if not colors:
        return
    stdscr.bkgd(" ", colors["log"])
    log_win.bkgd(" ", colors["log"])
    peers_win.bkgd(" ", colors.get("peers", colors["log"]))
    status_win.bkgd(" ", colors["status"])
    input_win.bkgd(" ", colors["input"])


def _render_peers(
    peers_win: "curses._CursesWindow",
    peers: Dict[str, PeerInfo],
    peer_order: List[str],
    colors: Dict[str, int],
) -> None:
    peers_win.erase()
    height, width = peers_win.getmaxyx()
    if height <= 2 or width <= 2:
        return

    peers_win.box()

    header = " Peers "
    try:
        peers_win.addnstr(0, 2, header, max(0, width - 4))
    except curses.error:
        pass

    inner_height = height - 2
    inner_width = width - 2
    now = datetime.now()
    row = 1
    for mac in peer_order:
        if row > inner_height:
            break
        peer = peers.get(mac)
        if peer is None:
            continue
        age_seconds = int((now - peer.last_seen).total_seconds())
        rssi = peer.last_rssi if peer.last_rssi is not None else "--"
        event = peer.last_event or ""
        state = peer.last_state or "-"
        line = (
            f"{peer.mac:<17} {rssi:>4} {age_seconds:>4}s "
            f"{state} {event}"
        )[: max(0, inner_width)]
        try:
            peers_win.addnstr(row, 1, line, inner_width)
        except curses.error:
            break
        row += 1

    peers_win.noutrefresh()


def _update_peers(peers: Dict[str, PeerInfo], peer_order: List[str], message: Message) -> None:
    if message.parsed is None:
        return

    now = message.timestamp

    if message.kind == "incoming":
        mac = message.parsed.get("src_mac")
        if isinstance(mac, str):
            mac = mac.upper()
            info = peers.get(mac)
            if info is None:
                info = PeerInfo(mac=mac, last_seen=now)
                peers[mac] = info
                peer_order.append(mac)
            info.last_seen = now
            rssi = message.parsed.get("rssi")
            if isinstance(rssi, (int, float)):
                info.last_rssi = int(rssi)
            label = message.type_label()
            info.last_event = f"RX {label}" if label else "RX"
            state_label = message.state_label()
            if state_label:
                info.last_state = GAME_STATE_LETTERS.get(state_label, state_label[0].upper())
    elif message.kind == "control":
        event = message.parsed.get("event")
        if isinstance(event, str):
            event_lower = event.lower()
            if event_lower in {"tx_result", "tx_queued"}:
                mac = message.parsed.get("dst_mac") or message.parsed.get("mac")
                if isinstance(mac, str):
                    mac = mac.upper()
                    info = peers.get(mac)
                    if info is None:
                        info = PeerInfo(mac=mac, last_seen=now)
                        peers[mac] = info
                        peer_order.append(mac)
                    info.last_seen = now
                    status = message.parsed.get("status")
                    info.last_event = f"{event_lower.upper()} {status}" if isinstance(status, str) else event_lower.upper()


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
            "system": curses.color_pair(5),
            "control": curses.color_pair(2),
            "sent": curses.color_pair(4),
            "raw": curses.color_pair(5),
            "peers": curses.color_pair(1),
        }

    curses.curs_set(1)
    stdscr.timeout(REFRESH_MS)

    log_win, peers_win, status_win, input_win = _resize_windows(stdscr)
    _apply_window_colors(stdscr, log_win, peers_win, status_win, input_win, colors)
    current_size = stdscr.getmaxyx()

    messages: List[Message] = []
    peers: Dict[str, PeerInfo] = {}
    peer_order: List[str] = []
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
                    msg = parse_message(payload)
                    messages.append(msg)
                    _update_peers(peers, peer_order, msg)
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
            log_win, peers_win, status_win, input_win = _resize_windows(stdscr)
            _apply_window_colors(stdscr, log_win, peers_win, status_win, input_win, colors)
            current_size = new_size

        visible_messages = [msg for msg in messages if matches_filters(msg, filters)]
        log_height, log_width = log_win.getmaxyx()
        visible_messages = visible_messages[-log_height:]

        log_win.erase()
        for idx, msg in enumerate(visible_messages):
            line = msg.display(log_width)
            try:
                if colors:
                    color_key = {
                        "system": "system",
                        "raw": "raw",
                        "sent": "sent",
                        "control": "control",
                    }.get(msg.kind, "log")
                    log_win.attrset(colors.get(color_key, colors["log"]))
                log_win.addnstr(idx, 0, line, log_width - 1)
            except curses.error:
                pass
        if colors:
            log_win.attrset(colors["log"])
        log_win.noutrefresh()

        _render_peers(peers_win, peers, peer_order, colors)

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
        input_win.box()
        prompt_line = f"{PROMPT}{input_buffer}"
        input_height, input_width = input_win.getmaxyx()
        inner_width = max(0, input_width - 2)
        try:
            if colors:
                input_win.attrset(colors["input"])
            input_win.addnstr(1, 1, prompt_line, inner_width)
        except curses.error:
            pass
        available = max(0, inner_width - len(PROMPT))
        input_pos = min(len(input_buffer), available)
        cursor_column = min(len(PROMPT) + input_pos, inner_width)
        try:
            input_win.move(1, 1 + cursor_column)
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
                        append_system_lines(messages, result.log_lines, kind=result.log_kind)
                        for msg in messages[-len(result.log_lines) :]:
                            _update_peers(peers, peer_order, msg)
                    if result.pause is not None:
                        paused = result.pause
                    if result.send_payload is not None:
                        success = send_callback(result.send_payload)
                        if not success:
                            status = "Send failed."
                        else:
                            append_sent_message(messages, result.send_payload)
                            status = result.status or "Sent saved payload."
                    elif result.status:
                        status = result.status
            elif trimmed:
                success = send_callback(line)
                if success:
                    append_sent_message(messages, line)
                    status = "Sent payload."
                else:
                    status = "Send failed."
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
