#!/bin/sh
set -eu
cd "$(dirname "$0")"
deps=python3
if [ "${1:-}" != "--local" ]; then deps="$deps node npm espeak-ng ffmpeg"; fi
for dep in $deps; do
    command -v "$dep" >/dev/null || { echo "Missing $dep" >&2; exit 1; }
done
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else "Requires Python 3.11+")'
chmod +x away.py
python3 -m unittest >/dev/null
if [ "${1:-}" != "--local" ]; then
    node -e 'if(parseInt(process.versions.node)<20) throw Error("Requires Node 20+")'
    node filter.test.mjs
    node --check bridge.mjs
    export npm_config_fetch_retries=2 npm_config_fetch_retry_mintimeout=1500 npm_config_fetch_retry_maxtimeout=5000
    if [ -f package-lock.json ]; then
        npm ci --include=optional --no-audit --no-fund
    else
        npm install --include=optional --no-audit --no-fund
    fi
    node --input-type=module -e "import {default as socket,useMultiFileAuthState,DisconnectReason,jidNormalizedUser} from 'baileys'; import 'qrcode-terminal'; import 'pino'"
    node --input-type=module -e "import {createCallManager,createAudioPlayer,createAudioResource,entersState,CallStatus} from 'baileys-voip'; import 'node-datachannel'" || echo "Voice calling unavailable. Check optional npm packages." >&2
fi
mkdir -p "$HOME/.local/bin"
target="$HOME/.local/bin/away"
if [ "$(readlink "$target" || true)" != "$PWD/away.py" ]; then
    if [ -e "$target" ] || [ -L "$target" ]; then
        echo "$target already exists. Keeping it unchanged. Launch $PWD/away.py directly." >&2
        exit 1
    fi
    ln -s "$PWD/away.py" "$target"
fi
echo "Installed $target. Keep this project folder in place."
