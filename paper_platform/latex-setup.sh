#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
latex_root="${PAPER_LATEX_ROOT:-$PWD/.runtime/latex}"
mkdir -p "$latex_root/bin" "$latex_root/cache" "$latex_root/bootstrap"
archive_path="$latex_root/tectonic-0.17.0.tar.gz"
curl -L --fail --max-time 120 'https://github.com/tectonic-typesetting/tectonic/releases/download/tectonic%400.17.0/tectonic-0.17.0-x86_64-unknown-linux-musl.tar.gz' -o "$archive_path"
echo "8533d07f9ccbd7a65824b9e0459041bca34af1eb33daba48f59215593753a3b7  $archive_path" | sha256sum --check
tar -xzf "$archive_path" -C "$latex_root/bin" tectonic
# Only these repository-owned fixtures may fetch packages. User builds are offline.
for fixture in latex-bootstrap.tex latex-bootstrap-revtex.tex; do
  XDG_CACHE_HOME="$latex_root/cache" XDG_CONFIG_HOME="$latex_root/config" \
    "$latex_root/bin/tectonic" --untrusted --keep-logs --outdir "$latex_root/bootstrap" "$fixture"
done
echo 'Local compiler, article and REVTeX packages are ready. Builds require Linux bubblewrap and prlimit.'
