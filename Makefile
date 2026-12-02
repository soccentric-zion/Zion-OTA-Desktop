# Zion-OTA-Desktop — build, test and package.   `make help` lists the targets.
#
#   make            build the app (venv + stubs + PyInstaller bundle in dist/)
#   make check      lint + tests
#   make run        run from source;  make demo = with a built-in fake device

PY    ?= python3
VENV  ?= .venv
APP   := ZionOTA

# Windows (Git Bash / MSYS) uses Scripts/ and ';' as the --add-data separator.
ifeq ($(OS),Windows_NT)
  BIN := $(VENV)/Scripts
  SEP := ;
else
  BIN := $(VENV)/bin
  SEP := :
endif
PYTHON := $(BIN)/python
GEN    := src/zion_ota_desktop/gen

.DEFAULT_GOAL := build
.PHONY: help build venv proto lint test check run demo package clean distclean

help:            ## show this help
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | column -t -s "$$(printf '\t')"

build: package   ## build the standalone app bundle into dist/

venv: $(VENV)/.installed   ## create the virtualenv and install the app + dev tools
$(VENV)/.installed: pyproject.toml
	$(PY) -m venv $(VENV)
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -e ".[dev]"
	@touch $@

proto: venv $(GEN)/zion/ota/v1/ota_pb2_grpc.py   ## generate the gRPC stubs from proto/
$(GEN)/zion/ota/v1/ota_pb2_grpc.py: proto/zion/ota/v1/ota.proto $(VENV)/.installed
	PYTHONPATH=src $(PYTHON) -c "import zion_ota_desktop.core.proto"

lint: venv       ## static checks (undefined names are native crashes in Qt event handlers)
	$(PYTHON) -m ruff check src tests --select F,E9 --exclude $(GEN)

test: proto      ## run the tests (headless)
	QT_QPA_PLATFORM=offscreen $(PYTHON) -X faulthandler -m pytest -q

check: lint test ## lint + tests

run: proto       ## run the app from source
	$(PYTHON) -m zion_ota_desktop

demo: proto      ## run the app with a built-in fake device (no hardware)
	$(PYTHON) -m zion_ota_desktop --demo

package: proto   ## PyInstaller bundle -> dist/ZionOTA/ (ZionOTA.app on macOS)
	$(PYTHON) -m PyInstaller --noconfirm --clean --windowed --name $(APP) \
	  --paths src \
	  --add-data "$(GEN)$(SEP)zion_ota_desktop/gen" \
	  --collect-submodules asyncssh --collect-submodules grpc --collect-submodules google.protobuf \
	  packaging/entry.py
	@echo "built: dist/$(APP)"

clean:           ## remove build output (keeps the virtualenv)
	rm -rf build dist $(APP).spec $(GEN) .pytest_cache .ruff_cache

distclean: clean ## also remove the virtualenv
	rm -rf $(VENV)
