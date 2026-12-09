#!/bin/bash
# Linux: run this file to open Downloads Cleanup (needs python3-tk).
cd "$(dirname "$0")" || exit 1
exec python3 -m downloads_cleanup "$@"
