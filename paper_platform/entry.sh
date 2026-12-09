#!/usr/bin/env bash
# Bootstrap only the interpreter; application setup lives in setup_cli.py.
set -euo pipefail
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
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(not ((3,11) <= sys.version_info[:2] < (3,14)))' 2>/dev/null; then
      python_command="$candidate"
      return 0
    fi
  done
  return 1
}
if ! find_python; then
  if [[ "$action" != install || " $* " == *' --no-system-packages '* ]]; then
    echo 'Python 3.11–3.13 is required. Run ./install.sh or load a compatible Python module.' >&2
    exit 1
  fi
  admin=()
  if [[ "$(id -u)" != 0 ]]; then admin=(sudo); fi
  echo 'Installing Python prerequisites using the system package manager.'
  if command -v dnf >/dev/null && grep -Eq '^ID="?rhel"?$' /etc/os-release && grep -Eq '^VERSION_ID="?9(\.[0-9]+)?"?$' /etc/os-release; then
    "${admin[@]}" dnf install -y python3.11 python3.11-pip
  elif command -v apt-get >/dev/null && grep -Eq '^(ID=ubuntu|ID=debian|ID="ubuntu"|ID="debian")$' /etc/os-release; then
    "${admin[@]}" apt-get update
    "${admin[@]}" apt-get install -y python3 python3-venv python3-pip
  else
    echo 'Python 3.11–3.13 is required; ask your administrator to install it, then rerun ./install.sh.' >&2
    exit 1
  fi
  find_python || { echo 'The system Python is outside the supported 3.11–3.13 range.' >&2; exit 1; }
fi
exec "$python_command" "$app_dir/setup_cli.py" "$action" "$@"
