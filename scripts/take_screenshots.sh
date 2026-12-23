#!/bin/sh
# Capture the README screenshots from the running dashboard (docker compose up) with headless Chrome.
set -eu
cd "$(dirname "$0")/.."
CHROME="${CHROME:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}"
URL="${URL:-http://localhost:5173}"
PROFILE="$(mktemp -d)"
mkdir -p docs/images
shot() {
    # Reduced motion makes the flight view show finished paths instead of the first animation frame.
    "$CHROME" --headless=new --user-data-dir="$PROFILE" --force-prefers-reduced-motion --hide-scrollbars \
        --window-size="$3" --virtual-time-budget=6000 --screenshot="docs/images/$1.png" "$URL/$2" 2>/dev/null
    echo "docs/images/$1.png"
}
shot overview "?run=high_wind&view=touchdowns" 1360,1500
shot case "?run=high_wind&view=case&case=3189" 1360,1650
shot drivers "?run=high_wind&view=drivers" 1360,1260
shot compare "?run=high_wind&view=compare&with=nominal" 1360,2050
