#!/bin/sh
# Forward the app's sign-in URL to the launcher on the host desktop.
set -eu

[ "$#" -eq 1 ] && [ -p /run/amo-browser/request ] || exit 1
printf '%s\n' "$1" > /run/amo-browser/request
