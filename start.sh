#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
echo "Zaganjam Tedenski jedilnik na http://127.0.0.1:8000 ..."
python3 -m uvicorn backend.app:app --host 127.0.0.1 --port 8000

