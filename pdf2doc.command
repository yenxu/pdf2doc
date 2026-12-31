#!/bin/bash
# Double-click in Finder to open the app. Close the window to stop it.
cd "$(dirname "$0")" || exit 1
# Finder does not always give the PATH that a normal Terminal window has.
export PATH="$PATH:$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin"

if ! command -v uv >/dev/null; then
  echo "uv is not installed. See https://docs.astral.sh/uv/"
  exit 1
fi
uv run pdf2doc app
