#!/usr/bin/env python3
"""CLI entry point for the HideAndLink ESP-NOW console."""

from __future__ import annotations

import sys

from hideandlink_console import run


def main() -> int:
    return run()


if __name__ == "__main__":
    sys.exit(main())
