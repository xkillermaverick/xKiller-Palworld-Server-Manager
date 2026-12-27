#!/bin/sh
# Starts the app on Linux.
if ! command -v python3 >/dev/null 2>&1; then
  echo "This app needs Python 3.13 or newer. Install it with your package manager, then try again."
  exit 1
fi
exec python3 "$(dirname "$0")/launch.py" "$@"
