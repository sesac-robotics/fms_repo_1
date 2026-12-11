#!/usr/bin/env bash
# Reuse the presenter's local tools when Node or npm is absent from the shell.
set -euo pipefail
cd "$(dirname "$0")"
npm_command=(npm)
if ! command -v node >/dev/null || ! command -v npm >/dev/null; then
    for tools in "$HOME"/.local/share/amode-fms-demo.*/tools; do
        if [[ -x "$tools/bin/node" && -f "$tools/npm/bin/npm-cli.js" ]]; then
            export PATH="$(dirname "$(readlink -f "$tools/bin/node")"):$PATH"
            npm_command=(node "$tools/npm/bin/npm-cli.js")
            break
        fi
    done
fi
if ! command -v node >/dev/null || ! command -v "${npm_command[0]}" >/dev/null; then
    echo "Admin Web needs Node.js 20.19+ or 22.12+ and npm." >&2
    exit 1
fi
lock=$(sha256sum package.json package-lock.json)
if [[ ! -x node_modules/.bin/vite || "$(cat node_modules/.amo-lock 2>/dev/null || true)" != "$lock" ]]; then
    "${npm_command[@]}" ci --include=dev --prefer-offline --no-fund --no-audit --ignore-scripts
    printf '%s\n' "$lock" > node_modules/.amo-lock
fi
"${npm_command[@]}" run build
