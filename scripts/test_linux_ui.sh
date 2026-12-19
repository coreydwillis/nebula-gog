#!/bin/bash
set -euo pipefail
export GDK_BACKEND=x11 GSK_RENDERER=cairo GTK_A11Y=none
export HOME="$(mktemp -d)"
mkdir -p captures
python3 nebula >captures/application.log 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
for attempt in {1..30}; do
    if ! kill -0 "$pid" 2>/dev/null; then
        cat captures/application.log
        exit 1
    fi
    window=$(xdotool search --onlyvisible --pid "$pid" 2>/dev/null | head -1 || true)
    if [[ -n "$window" ]]; then
        sleep 3
        import -window "$window" captures/linux.png
        read -r width height colors < <(identify -format '%w %h %k\n' captures/linux.png)
        if (( width < 500 || height < 360 || colors < 32 )); then
            echo "Unexpected GTK window: $width x $height, $colors colors"
            exit 1
        fi
        if grep -q 'Traceback (most recent call last)' captures/application.log; then
            cat captures/application.log
            exit 1
        fi
        exit 0
    fi
    sleep 1
done
cat captures/application.log
exit 1
