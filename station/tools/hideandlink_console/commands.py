"""Slash command handling."""

from __future__ import annotations

import textwrap
from typing import Dict, List

from .filters import apply_filter_command
from .models import CommandResult, FilterConfig
HELP_TEXT = textwrap.dedent(
    """\
    Commands:
      /filter <k=v>...        Filter incoming packets (type/state/mac/rssi).
      /filter show            Display current filters.
      /filter clear           Reset all filters.
      /save <slot> <payload>  Save a payload to a numeric slot.
      /save list              List saved payloads.
      /save delete <slot>     Remove a saved payload.
      /save clear             Remove all saved payloads.
      /run <slot>             Send a saved payload.
      /show                   List saved payloads.
      /stop                   Pause capturing new messages.
      /start                  Resume capturing new messages.
      /clear                  Clear the current log view.
      /help                   Show this help.
      /quit                   Exit the console.
    Examples:
      /filter type=heartbeat state=searching rssi=-50
      /save 1 '{"type":0,"state":1}'
      /run 1
    """
)


def summarise_saved_commands(commands: Dict[int, str]) -> List[str]:
    if not commands:
        return ["Saved commands: none."]
    lines = ["Saved commands:"]
    for idx in sorted(commands.keys()):
        lines.append(f"  {idx}: {commands[idx]}")
    return lines


def handle_command(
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
        return CommandResult(status=apply_filter_command(filters, remainder))
    if name in {"quit", "exit", "q"}:
        raise KeyboardInterrupt
    if name in {"help", "?"}:
        return CommandResult(
            status="Help displayed.",
            log_lines=HELP_TEXT.rstrip().splitlines(),
        )
    if name in {"save"}:
        return _handle_save_command(remainder, saved_commands)
    if name in {"run"}:
        return _handle_run_command(remainder, saved_commands)
    if name in {"show"}:
        return CommandResult(
            status="Saved commands listed.",
            log_lines=summarise_saved_commands(saved_commands),
        )
    if name in {"stop"}:
        if remainder:
            raise ValueError("Usage: /stop")
        return CommandResult(
            status="Capture paused.",
            log_lines=["Capture paused. Incoming messages will be dropped."],
            log_kind="control",
            pause=True,
        )
    if name in {"start"}:
        if remainder:
            raise ValueError("Usage: /start")
        return CommandResult(
            status="Capture resumed.",
            log_lines=["Capture resumed. Incoming messages will be logged."],
            log_kind="control",
            pause=False,
        )
    if name in {"clear"}:
        if remainder:
            raise ValueError("Usage: /clear")
        return CommandResult(
            status="Log cleared.",
            log_lines=["Log cleared."],
            log_kind="control",
            clear_log=True,
        )

    raise ValueError(f"Unknown command '{name}'.")


def _handle_save_command(remainder: str, saved_commands: Dict[int, str]) -> CommandResult:
    payload = remainder.strip()
    if payload.lower() in {"list", "show"}:
        return CommandResult(
            status="Saved commands listed.",
            log_lines=summarise_saved_commands(saved_commands),
        )
    if payload.lower().startswith("delete"):
        _, _, tail = payload.partition(" ")
        tail = tail.strip()
        if not tail:
            raise ValueError("Usage: /save delete <index>")
        try:
            idx = int(tail)
        except ValueError as exc:
            raise ValueError("Command slot must be an integer.") from exc
        if idx in saved_commands:
            del saved_commands[idx]
            return CommandResult(
                status=f"Deleted saved command {idx}.",
                log_lines=summarise_saved_commands(saved_commands),
            )
        return CommandResult(status=f"No saved command for slot {idx}.")
    if payload.lower() in {"clear", "reset"}:
        saved_commands.clear()
        return CommandResult(
            status="Cleared saved commands.",
            log_lines=["Saved commands cleared."],
        )

    idx_token, sep, command_payload = payload.partition(" ")
    if not sep or not command_payload.strip():
        raise ValueError("Usage: /save <index> <value>")
    try:
        idx = int(idx_token)
    except ValueError as exc:
        raise ValueError("Command slot must be an integer.") from exc
    command_payload = command_payload.strip()
    if len(command_payload) >= 2 and command_payload[0] == command_payload[-1] and command_payload[0] in {"'", '"'}:
        command_payload = command_payload[1:-1]
    saved_commands[idx] = command_payload
    return CommandResult(
        status=f"Saved slot {idx}.",
        log_lines=summarise_saved_commands(saved_commands),
    )


def _handle_run_command(remainder: str, saved_commands: Dict[int, str]) -> CommandResult:
    if not remainder:
        raise ValueError("Usage: /run <index>")
    try:
        idx = int(remainder)
    except ValueError as exc:
        raise ValueError("Command slot must be an integer.") from exc
    if idx not in saved_commands:
        raise ValueError(f"No saved command for slot {idx}.")
    return CommandResult(
        status=f"Sent saved command {idx}.",
        send_payload=saved_commands[idx],
    )
