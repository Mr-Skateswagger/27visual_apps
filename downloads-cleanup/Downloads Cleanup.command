#!/bin/bash
# Mac: double-click this file to open Downloads Cleanup.
cd "$(dirname "$0")" || exit 1
if ! python3 -c "import tkinter" 2>/dev/null; then
  osascript -e 'display alert "Downloads Cleanup needs Python with Tk" message "Install Python from python.org (it includes Tk), or run: brew install python-tk"'
  exit 1
fi
exec python3 -m downloads_cleanup
