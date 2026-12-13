#!/bin/sh
set -e
cd "$(dirname "$0")/.."
exec harness/.venv/bin/python mcp_server/server.py
