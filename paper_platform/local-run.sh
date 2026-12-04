#!/usr/bin/env bash
# Internal local launcher; use the repository run.sh entry point.
set -euo pipefail

usage() {
  echo 'Usage: local-run.sh -start | -stop | -status'
  echo 'Also accepts --start and --stop. Run on the host that owns the service.'
}

if [[ $# != 1 ]]; then
  usage >&2
  exit 2
fi
case "$1" in
  -start|--start) action=start ;;
  -stop|--stop) action=stop ;;
  -status|--status) action=status ;;
  -h|--help) usage; exit 0 ;;
  *) usage >&2; exit 2 ;;
esac

repo_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
session="${PAPER_SESSION:-papertrail-preview}"
target="=$session"
port="${PAPER_PORT:-8766}"
url="http://127.0.0.1:$port/"
log_dir="${PAPER_LOG_DIR:-$repo_dir/paper_platform/.runtime/launcher}"
log_file="$log_dir/preview.log"
server_host="$(hostname -f 2>/dev/null || hostname)"
python="$repo_dir/paper_platform/.venv/bin/python"
runtime_dir="${PAPER_RUNTIME:-$repo_dir/paper_platform/.runtime/preview}"
runtime_guard="$repo_dir/paper_platform/runtime_lock.py"

echo "Host: $server_host"

fail() { echo "Error: $*" >&2; exit 1; }
command -v tmux >/dev/null || fail 'tmux is required to manage the background preview.'
running() { tmux has-session -t "$target" 2>/dev/null; }

if [[ "$action" == stop ]]; then
  if running; then
    tmux kill-session -t "$target"
    if [[ -x "$python" && -f "$runtime_guard" ]]; then
      "$python" "$runtime_guard" wait "$runtime_dir" || exit 1
    fi
    echo 'Papertrail stopped. Saved papers and accounts are retained.'
  else
    if [[ -x "$python" && -f "$runtime_guard" ]]; then
      "$python" "$runtime_guard" check "$runtime_dir" || exit 1
    fi
    echo 'Papertrail is already stopped (no managed session on this host).'
  fi
  exit 0
fi

command -v curl >/dev/null || fail 'curl is required to check preview startup.'
ready() {
  [[ "$(curl --noproxy '*' --silent --output /dev/null --write-out '%{http_code}' \
    --connect-timeout 1 --max-time 1 "$url")" == 200 ]]
}
if [[ "$action" == status ]]; then
  if running; then
    ready || fail "Managed session exists but $url is not responding. Check $log_file."
    echo "Papertrail is running and responding. URL: $url"
    echo "Log: $log_file"
  else
    if [[ -x "$python" ]]; then "$python" "$runtime_guard" check "$runtime_dir" || exit 1; fi
    echo 'Papertrail is stopped (no managed session on this host).'
  fi
  exit 0
fi
show_access() {
  local server_user
  server_user="$(id -un)"
  echo "Open: $url"
  echo 'For remote access to this exact host, run this on your own computer and keep it open:'
  echo "ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:$port:127.0.0.1:$port $server_user@$server_host"
  echo "Log for starts made by this script: $log_file"
  echo 'Stop from this directory on the server: ./run.sh -stop'
}

if running; then
  ready || fail "Session $session exists but $url is not responding. Check $log_file. Inspect it with: tmux attach -t $session"
  echo 'Papertrail is already running.'
  show_access
  exit 0
fi

[[ -x "$python" ]] || fail 'Missing Python environment. Run: ./install.sh'
[[ -f "$repo_dir/paper_platform/frontend/dist/index.html" ]] || \
  fail 'Missing frontend build. Run: ./install.sh'

# Check the shared runtime before spawning children or truncating the live log.
"$python" "$runtime_guard" check "$runtime_dir" || exit 1

# Check the actual listening address, including non-HTTP services. Never kill a
# process just because it occupies our port; tmux owns the process we may stop.
"$python" - "$port" <<'PY' || exit 1
import socket
import sys

with socket.socket() as listener:
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind(("127.0.0.1", int(sys.argv[1])))
    except OSError as error:
        sys.exit(f"Cannot use 127.0.0.1:{sys.argv[1]}: {error}. No service was stopped.")
PY

mkdir -p -- "$log_dir"
chmod 700 "$log_dir"
umask 077
: > "$log_file"
chmod 600 "$log_file"
# Pass the selected installation explicitly; an existing tmux server may have
# stale environment variables. The private config path is not a credential.
printf -v serve_command 'env PAPER_CONFIG_FILE=%q PAPER_RUNTIME=%q PAPER_DEMO_LOGIN=0 %q %q %q > %q 2>&1' \
  "${PAPER_CONFIG_FILE:-}" "$runtime_dir" "$python" "$repo_dir/paper_platform/serve.py" "$port" "$log_file"
tmux new-session -d -s "$session" -c "$repo_dir" "$serve_command"

# If startup fails or is interrupted, clean up only the session just created.
cleanup_failed_start() {
  tmux kill-session -t "$target" 2>/dev/null || true
  echo "Preview startup failed. Log: $log_file" >&2
  tail -n 30 "$log_file" >&2
}
trap cleanup_failed_start EXIT
# Cold imports on shared storage can outlast the old five-second startup window.
startup_deadline=$((SECONDS + 30))
for ((attempt = 0; attempt < 120 && SECONDS < startup_deadline; attempt++)); do
  running || fail 'The preview exited during startup.'
  if ready && running; then
    trap - EXIT
    echo "Papertrail started in the background on port $port."
    show_access
    exit 0
  fi
  sleep 0.25
done
fail "The preview did not respond at $url during startup."
