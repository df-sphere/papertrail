#!/usr/bin/env bash
# No system Python/Node, administrator privileges or website install required.
set -euo pipefail
umask 077
client_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
for client_arg in "$@"; do
    if [[ "$client_arg" == --help || "$client_arg" == -h ]]; then
        cat "$client_root/client-help.txt"
        exit 0
    fi
done
if [[ $# == 0 ]]; then cat "$client_root/client-help.txt"; exit 2; fi
client_system="$(uname -s | tr '[:upper:]' '[:lower:]')"
client_arch="$(uname -m)"
case "$client_arch" in arm64) client_arch=aarch64;; amd64) client_arch=x86_64;; esac
client_platform="$client_system-$client_arch"
client_sha=''; client_url=''
while IFS=$'\t' read -r client_target client_hash client_address; do
    if [[ "$client_target" == "$client_platform" ]]; then client_sha="$client_hash"; client_url="$client_address"; fi
done < "$client_root/client-python-lock.tsv"
if [[ -z "$client_sha" ]]; then echo "Unsupported platform: $client_platform. Use Linux x86_64/arm64 or macOS Apple Silicon. Intel macOS lacks a locked dependency wheel." >&2; exit 1; fi
if [[ -f "$client_root/bundle-platform.txt" && "$(cat "$client_root/bundle-platform.txt")" != "$client_platform" ]]; then
    echo "This archive is for $(cat "$client_root/bundle-platform.txt"), not $client_platform. Download the matching archive." >&2; exit 1
fi
client_cache="${PAPER_CLIENT_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/papertrail-client}"
mkdir -p "$client_cache"
client_runtime="$client_cache/python-$client_sha"
if [[ ! -f "$client_runtime/.ready" ]]; then
    client_temp="$(mktemp -d "$client_cache/.python-XXXXXXXX")"
    trap 'rm -rf -- "$client_temp"' EXIT
    if [[ -f "$client_root/python-runtime.tar.gz" ]]; then
        cp "$client_root/python-runtime.tar.gz" "$client_temp/runtime.tar.gz"
    else
        echo "Downloading private Python for $client_platform…" >&2
        curl --fail --location --proto '=https' --proto-redir '=https' --connect-timeout 20 --max-time 600 --retry 2 "$client_url" -o "$client_temp/runtime.tar.gz"
    fi
    if command -v sha256sum >/dev/null 2>&1; then
        client_actual="$(sha256sum "$client_temp/runtime.tar.gz")"
    else
        client_actual="$(shasum -a 256 "$client_temp/runtime.tar.gz")"
    fi
    if [[ "${client_actual%% *}" != "$client_sha" ]]; then echo 'Python archive checksum mismatch; refusing installation.' >&2; exit 1; fi
    tar -xzf "$client_temp/runtime.tar.gz" -C "$client_temp"
    rm "$client_temp/runtime.tar.gz"
    "$client_temp/python/bin/python3" -I -c 'import ssl, sqlite3, venv; assert __import__("sys").version_info[:2] == (3,13)'
    touch "$client_temp/.ready"
    # OS file locks release on process exit, including a closed terminal.
    "$client_temp/python/bin/python3" -I -c '
import fcntl, os, pathlib, shutil, sys
source, target = map(pathlib.Path, sys.argv[1:])
with target.with_suffix(".lock").open("a") as guard:
    fcntl.flock(guard, fcntl.LOCK_EX)
    if not (target/".ready").is_file():
        if target.exists():
            raise SystemExit("Incomplete runtime directory; move it aside and retry.")
        os.rename(source, target)
    else:
        shutil.rmtree(source)
' "$client_temp" "$client_runtime"
fi
exec "$client_runtime/python/bin/python3" -I "$client_root/client_setup.py" "$@"
