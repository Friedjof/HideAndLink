# Makefile für PlatformIO (ESP32-C3, Ubuntu /dev/ttyACM<N>)

PLATFORMIO ?= pio
BOARD ?= esp32c3

# jq Filter, um relevante ESP-Geräte (ttyACM*) zu finden
ESP_DEVICE_FILTER := map(select(((.hwid // "") | test("VID:PID=303A:", "i")) or ((.description // "") | test("Espressif|USB JTAG/serial", "i")))) | map(select(.port | test("^/dev/ttyACM[0-9]+"))) | unique_by(.port)

# Optionales "Argument" nach flash/monitor/run (z. B. "make flash 1")
ACTION_TARGETS := flash monitor run
ifneq ($(filter $(ACTION_TARGETS),$(firstword $(MAKECMDGOALS))),)
  ARG := $(word 2,$(MAKECMDGOALS))
  ifneq ($(ARG),)
    NR := $(ARG)
    # Dummy-Ziel erzeugen, damit die Zahl (z. B. "1") kein echtes Target ist
    $(eval $(ARG):;@:)
  endif
endif

# Optionale Flags je nach NR
ifdef NR
  UPLOAD_FLAG := --upload-port /dev/ttyACM$(NR)
  MONITOR_FLAG := --port /dev/ttyACM$(NR)
else
  UPLOAD_FLAG :=
  MONITOR_FLAG :=
endif

.PHONY: all build flash monitor run clean list console

all: build

build:
	$(PLATFORMIO) run --environment $(BOARD)

# make flash        -> ohne --upload-port (auto-detect)
# make flash 1      -> Upload auf /dev/ttyACM1
# make flash -1     -> Upload auf alle gefundenen ESP-Geräte (ttyACM*)
ifeq ($(NR),-1)
flash:
	@ports="$$( $(PLATFORMIO) device list --json-output | jq -r '$(ESP_DEVICE_FILTER) | .[].port' )"; \
	if [ -z "$$ports" ]; then \
	  echo "Keine passenden ESP-Geräte gefunden."; \
	  exit 1; \
	fi; \
	for port in $$ports; do \
	  echo ">>> Flash auf $$port"; \
	  $(PLATFORMIO) run --target upload --environment $(BOARD) --upload-port $$port || exit $$?; \
	done
else
flash:
	$(PLATFORMIO) run --target upload --environment $(BOARD) $(UPLOAD_FLAG)
endif

# make monitor      -> ohne --port (auto-detect)
# make monitor 2    -> Monitor auf /dev/ttyACM2
monitor:
	$(PLATFORMIO) device monitor --environment $(BOARD) $(MONITOR_FLAG)

# make run          -> flash danach monitor (ohne Port)
# make run 1        -> flash/monitor auf /dev/ttyACM1
run: flash monitor

clean:
	$(PLATFORMIO) run --target clean --environment $(BOARD)

# make list         -> nur ESP-Geräte auf /dev/ttyACM<N> mit Nummern (ohne Duplikate)
list:
	@echo "NR  PORT          DESCRIPTION"
	@echo "--- ------------- --------------------------------------------------"
	@$(PLATFORMIO) device list --json-output | jq -r '$(ESP_DEVICE_FILTER) | .[] | (.port | capture("ACM(?<n>[0-9]+)").n) + "   " + .port + "  " + (.description // "")'

ifeq ($(firstword $(MAKECMDGOALS)),console)
  ARG := $(word 2,$(MAKECMDGOALS))
  ifneq ($(ARG),)
    PORT_NR := $(ARG)
    $(eval $(ARG):;@:)
  endif
endif

console:
	@cmd="uv run console.py"; \
	if [ -n "$(PORT_NR)" ]; then \
	  cmd="$$cmd --port /dev/ttyACM$(PORT_NR)"; \
	else \
	  echo "Kein Port angegeben. Beispiel: 'make console 0' für /dev/ttyACM0"; \
	fi; \
	cd tools && $$cmd
