#!/usr/bin/env bash
set -euo pipefail
client_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
client_python="$client_dir/.venv/bin/python"
if [[ ! -x "$client_python" ]]; then
  printf '%s\n' 'Run python3 setup.py in the copied client directory first.' >&2
  exit 2
fi
exec "$client_python" "$client_dir/mcp_server.py" "$@"
