#!/usr/bin/env bash
set -euo pipefail
client_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
if [[ -f "$client_root/paper_platform/client_bootstrap.sh" ]]; then
    client_root="$client_root/paper_platform"
fi
exec bash "$client_root/client_bootstrap.sh" "$@"
