## Serial Console

This curses-based TUI splits the screen into four regions:

- **Log window** (top left): shows incoming ESP-NOW packets and local actions.
- **Peer list** (top right): last seen devices with RSSI, current game-state letter, and most recent event; peers stay in discovery order for stable viewing.
- **Status bar** (middle): current connection state and active filters.
- **Send prompt** (bottom): type a payload or command, press Enter to send.

### Setup

```bash
cd tools
uv sync          # create/update virtual environment
uv run console.py --port /dev/ttyACM0
```

Adjust `--port`, `--baudrate`, `--newline`, or `--history-file` as needed.

### Sending Messages

- Enter any text at the `SEND>` prompt and press Enter. The console appends the configured newline (default `\n`) and writes it to the serial connection.
- History navigation uses the arrow keys. Ctrl+C / Ctrl+D exits.
- Outgoing messages appear in green in the log; control commands like `/stop`, `/start`, and `/clear` are highlighted in yellow.
- The ESP confirms transmissions with yellow `TX queued` / `TX result` entries so you know when packets are buffered and actually delivered.

### Reusing Saved Payloads

Use `/save` to bind frequently used messages to numeric slots; they persist between sessions (written to `<history-file>.saved.json`).

```text
/save 1 '{"type":0,"state":1}'   # remembers the payload in slot 1
/save list                      # shows all saved slots
/run 1                          # sends the payload stored in slot 1
/save delete 1                  # removes slot 1 (use /save clear for all)
```

### Filtering Incoming Packets

All filters are applied to the inner JSON payload (the value of `data`), plus the outer metadata:

- `type`: matches `MessageType` (`HEARTBEAT`, `FOUND_PLAYER`, `START_GAME`, or numeric value).
- `state`: matches `GameState` (`IDLE`, `SEARCHING`, `HIDING`, `TIMEOUT`, `GAMEOVER`, or numeric value).
- `mac`: exact match against the sender MAC address (case-insensitive, e.g. `64:E8:33:84:38:28`).
- `rssi`: minimum allowed RSSI (e.g. `-60` keeps packets with RSSI ≥ -60).

Use the `/filter` command inside the console:

```text
/               # shows available commands and examples
/filter type=heartbeat state=searching rssi=-50
/filter mac=64:e8:33:84:38:28
/filter type=heartbeat,start_game
```

Multiple keys in one command replace existing values. To clear filters:

```text
/filter clear
```

Check the current filter state:

```text
/filter show
```

Other built-in commands:

- `/show` – print saved payload slots (same as `/save list`).
- `/stop` – pause logging; incoming packets are discarded until `/start`.
- `/start` – resume logging after `/stop`.
- `/clear` – wipe the current log output from the screen.
- `/help` – short command reference.
- `/quit` – exit the console (also `/exit`, `/q`).

### Code Structure

The CLI is organised under the `hideandlink_console` package:

- `app.py` wires up argparse, serial IO, storage, and curses.
- `ui.py` renders the TUI and reacts to keyboard input.
- `commands.py`, `filters.py`, and `messages.py` encapsulate business logic.
- `serial_worker.py` and `storage.py` handle device IO and persistence.
