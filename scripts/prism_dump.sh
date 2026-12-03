#!/usr/bin/env bash
# usage: prism_dump.sh <database> "<select sql>"   -> CSV on stdout. Read-only.
set -euo pipefail
cd "$(dirname "$0")/.."
b64=$(printf '%s' "$2" | base64 | tr -d '\n')
ssh -o ServerAliveInterval=15 -o ServerAliveCountMax=4 vm-crypto "sudo docker exec -i onchain-live-live-1 python - $1 -b64 $b64 | gzip -1 -c" < prism/remote_dump.py | gunzip -c
