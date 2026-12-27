#!/bin/sh
# Starts the app on a Mac. Python comes from https://www.python.org/downloads/
if ! command -v python3 >/dev/null 2>&1; then
  echo "This app needs Python. The download page opens now. Install the newest version, then open this file again."
  open "https://www.python.org/downloads/"
  exit 1
fi
exec python3 "$(dirname "$0")/launch.py" "$@"
