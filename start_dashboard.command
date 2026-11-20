#!/bin/sh
# AutoTAM on macOS / Linux: double-click (macOS) or run ./start_dashboard.command
# Creates a private .venv on the first run, installs the pinned packages from requirements.txt into it, then starts the server.
cd "$(dirname "$0")" || exit 1
PY=python3
command -v "$PY" >/dev/null 2>&1 || { echo "python3 was not found. Install Python 3.9 or newer from https://www.python.org/ and run this again."; exit 1; }
if [ ! -x .venv/bin/python ]; then
  echo "First start: creating .venv and installing the packages in requirements.txt ..."
  "$PY" -m venv .venv || { echo "Could not create .venv"; exit 1; }
fi
STAMP=.venv/.requirements.stamp
if [ ! -f "$STAMP" ] || [ requirements.txt -nt "$STAMP" ]; then
  # desktop window package only when asked for; the rest is quiet and non-fatal (the shipped copy of graphql-core works without pip)
  grep -v '^pywebview' requirements.txt > .venv/.requirements.run
  .venv/bin/python -m pip install --quiet --disable-pip-version-check -r .venv/.requirements.run && touch "$STAMP" \
    || echo "Some optional packages could not be installed (offline?). AutoTAM still starts; Pure1 collection and .7z imports need them."
fi
( sleep 2; (command -v open >/dev/null 2>&1 && open http://localhost:8080) || (command -v xdg-open >/dev/null 2>&1 && xdg-open http://localhost:8080) ) >/dev/null 2>&1 &
exec .venv/bin/python server.py
