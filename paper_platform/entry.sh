#!/usr/bin/env bash
# Bootstrap only the interpreter; application setup lives in setup_cli.py.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
app_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
action="$1"; shift
for argument in "$@"; do
  if [[ "$argument" == --help || "$argument" == -h ]]; then
    cat "$app_dir/$action-help.txt"
    exit 0
  fi
done
find_python() {
  for candidate in "$app_dir/.venv/bin/python" python3 python3.13 python3.12 python3.11; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(not ((3,9) <= sys.version_info[:2] < (3,14)))' 2>/dev/null; then
      python_command="$candidate"
      return 0
    fi
  done
  return 1
}
if ! find_python; then
  echo 'A bootstrap Python 3.9–3.13 is required. Load one or ask your administrator; no system packages were installed.' >&2
  exit 1
fi
exec "$python_command" "$app_dir/install_bootstrap.py" "$action" "$@"
