#!/bin/bash
# Double-click this file on a Mac to start Daily Drop and open it in your browser.
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v ffmpeg >/dev/null; then
  if command -v brew >/dev/null; then
    echo "Installing ffmpeg (one time, a few minutes)..."; brew install ffmpeg
  else
    echo "Daily Drop needs ffmpeg. Install Homebrew from https://brew.sh, then double-click this file again."
    read -n 1 -s -r -p "Press any key to close."; exit 1
  fi
fi
(sleep 1; open "http://127.0.0.1:8766/edit.html") &
python3 server.py
read -n 1 -s -r -p "Daily Drop stopped. Press any key to close."
