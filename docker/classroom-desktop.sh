#!/usr/bin/env bash
# Build and launch a classroom client on an Ubuntu desktop with Docker Engine.
set -euo pipefail

repo_root=$(cd "$(dirname "$0")/.." && pwd)
desktop_image=amo-classroom-desktop:local
login_image=amo-classroom-login:local

case "${1:-}" in
    build)
        exec docker build -f "$repo_root/docker/Dockerfile" --target desktop-client \
            -t "$desktop_image" "$repo_root"
        ;;
    fms|admin|login) app=$1 ;;
    *) printf 'Usage: %s {build|fms|admin|login}\n' "$0" >&2; exit 2 ;;
esac

: "${AMO_SERVER_HOST:?Set AMO_SERVER_HOST to the classroom server hostname or IPv4 address}"
: "${AMO_LAN_CA_FILE:?Set AMO_LAN_CA_FILE to the absolute path of the public CA certificate}"
if [[ $AMO_LAN_CA_FILE != /* || ! -f $AMO_LAN_CA_FILE || ! -r $AMO_LAN_CA_FILE ]]; then
    printf 'AMO_LAN_CA_FILE must name a readable absolute path.\n' >&2
    exit 2
fi

if [[ $app == login ]]; then
    docker build -f "$repo_root/docker/Dockerfile" --target admin-web \
        -t "$login_image" "$repo_root"
    exec docker run --rm --init --network host \
        --mount "type=bind,source=$AMO_LAN_CA_FILE,target=/run/amo-ca.pem,readonly" \
        -e NODE_EXTRA_CA_CERTS=/run/amo-ca.pem \
        -e "AMO_STAFF_API_URL=https://${AMO_SERVER_HOST}:9444" \
        "$login_image" npm run dev -- --port 5175 --strictPort
fi

if [[ ! ${DISPLAY:-} =~ ^:[0-9]+(\.[0-9]+)?$ ]]; then
    printf 'Run this command from the local Ubuntu desktop session.\n' >&2
    exit 2
fi
if ! command -v xauth >/dev/null || ! command -v xdg-open >/dev/null; then
    printf 'Install xauth and xdg-utils before starting the desktop client.\n' >&2
    exit 2
fi

umask 077
bridge_dir=$(mktemp -d "${XDG_RUNTIME_DIR:-/tmp}/amo-desktop.XXXXXX")
relay_pid=''
cleanup() {
    if [[ -n $relay_pid ]]; then
        kill "$relay_pid" 2>/dev/null || true
        wait "$relay_pid" 2>/dev/null || true
    fi
    rm -f -- "$bridge_dir/request" "$bridge_dir/Xauthority"
    rmdir "$bridge_dir"
}
trap cleanup EXIT
mkfifo "$bridge_dir/request"
touch "$bridge_dir/Xauthority"
# The container has a different hostname, so its copy uses FamilyWild.
xauth nlist "$DISPLAY" | sed 's/^..../ffff/' | xauth -f "$bridge_dir/Xauthority" nmerge -
if [[ ! -s $bridge_dir/Xauthority ]]; then
    printf 'No X11 authorization cookie is available for %s.\n' "$DISPLAY" >&2
    exit 2
fi

sign_in_origin=${AMO_STAFF_SIGN_IN_URL:-https://${AMO_SERVER_HOST}:9444}
sign_in_origin=${sign_in_origin%/}
(
    while IFS= read -r url <&3; do
        case "$url" in
            "$sign_in_origin"/desktop-sign-in\?*) xdg-open "$url" </dev/null >/dev/null 2>&1 & ;;
        esac
    done
) 3<>"$bridge_dir/request" &
relay_pid=$!

config_dir=${XDG_CONFIG_HOME:-$HOME/.config}/AMoDE
mkdir -p -- "$config_dir"
docker run --rm --init --network host --user "$(id -u):$(id -g)" \
    --cap-drop ALL --security-opt no-new-privileges \
    --mount type=bind,source=/tmp/.X11-unix,target=/tmp/.X11-unix,readonly \
    --mount "type=bind,source=$bridge_dir,target=/run/amo-browser,readonly" \
    --mount "type=bind,source=$config_dir,target=/home/amo/.config/AMoDE" \
    --mount "type=bind,source=$AMO_LAN_CA_FILE,target=/run/amo-ca.pem,readonly" \
    -e HOME=/home/amo -e XDG_CACHE_HOME=/tmp/amo-desktop-cache \
    -e DISPLAY -e XAUTHORITY=/run/amo-browser/Xauthority \
    -e AMO_LAN_CA_FILE=/run/amo-ca.pem \
    -e "AMO_STAFF_SIGN_IN_URL=$sign_in_origin" \
    -e "AMO_FMS_API=https://${AMO_SERVER_HOST}:9443" -e AMO_FMS_TCP_PORT=18487 \
    -e "AMO_ADMIN_TCP_HOST=$AMO_SERVER_HOST" -e AMO_ADMIN_TCP_PORT=18489 \
    -e "AMO_SCENARIO_REVIEW=${AMO_SCENARIO_REVIEW:-0}" \
    "$desktop_image" "amo-$app"
