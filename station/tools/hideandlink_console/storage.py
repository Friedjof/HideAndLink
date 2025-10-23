"""Persistence helpers for history and saved commands."""

from __future__ import annotations

import json
import os
from typing import Dict, List, Sequence


def load_history(path: str) -> List[str]:
    """Return history entries stored at *path*; missing files yield an empty list."""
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


def save_history(path: str, history: Sequence[str]) -> None:
    """Write the supplied *history* back to disk."""
    histfile = os.path.expanduser(path)
    try:
        with open(histfile, "w", encoding="utf-8") as file:
            file.write("\n".join(history))
            if history:
                file.write("\n")
    except OSError:
        pass


def saved_commands_path(history_path: str) -> str:
    """Return the file path where saved commands are persisted."""
    histfile = os.path.expanduser(history_path)
    return histfile + ".saved.json"


def load_saved_commands(history_path: str) -> Dict[int, str]:
    """Load saved commands from disk, tolerating malformed files."""
    filename = saved_commands_path(history_path)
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


def save_saved_commands(history_path: str, commands: Dict[int, str]) -> None:
    """Persist saved commands to disk."""
    filename = saved_commands_path(history_path)
    directory = os.path.dirname(filename)
    if directory:
        os.makedirs(directory, exist_ok=True)
    serialisable = {str(key): value for key, value in sorted(commands.items())}
    try:
        with open(filename, "w", encoding="utf-8") as file:
            json.dump(serialisable, file, ensure_ascii=False, indent=2)
    except OSError:
        pass
