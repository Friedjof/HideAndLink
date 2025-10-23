"""Shared constants and enumerations for the console."""

PROMPT = "[HIDEANDLINK]> "
LOG_PAD = 2  # one line for status, one for input
REFRESH_MS = 100

MESSAGE_TYPES = {
    0: "HEARTBEAT",
    1: "FOUND_PLAYER",
    2: "START_GAME",
}
MESSAGE_TYPE_LOOKUP = {label.lower(): value for value, label in MESSAGE_TYPES.items()}

GAME_STATES = {
    0: "IDLE",
    1: "SEARCHING",
    2: "HIDING",
    3: "TIMEOUT",
    4: "GAMEOVER",
}
GAME_STATE_LOOKUP = {label.lower(): value for value, label in GAME_STATES.items()}
GAME_STATE_LETTERS = {label: label[0].upper() for label in GAME_STATES.values()}
