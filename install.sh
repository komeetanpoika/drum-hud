#!/bin/bash
# Sets everything up for the current user. Safe to run again.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
APP=org.hydrogenmusic.Hydrogen
MODELS=https://github.com/nomadkaraoke/python-audio-separator/releases/download/model-configs
SHA=d2a4aa53eb584d21eead358a4e66d1882ad182911be018f052b5da73be9096d0

models() {
    [ -f models/drumsep.yaml ] || curl -fL "$MODELS/config_drumsep_mdx23c.yaml" -o models/drumsep.yaml
    [ -f models/drumsep.ckpt ] || curl -fL "$MODELS/MDX23C-DrumSep-aufr33-jarredou.ckpt" -o models/drumsep.ckpt
    echo "$SHA  models/drumsep.ckpt" | sha256sum -c -
}

launcher() {    # file, name, comment, command
    printf '[Desktop Entry]\nType=Application\nName=%s\nComment=%s\nExec=%s\nPath=%s\nIcon=%s\nCategories=AudioVideo;Audio;\nTerminal=false\n' \
        "$2" "$3" "$4" "$PWD" "$APP" > "$HOME/.local/share/applications/$1.desktop"
}

[ "${1:-}" = "--models" ] && { models; exit; }
models
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
flatpak info "$APP" > /dev/null 2>&1 || {
    flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
    flatpak install --user -y flathub "$APP"
}
flatpak override --user --env=PIPEWIRE_LATENCY=256/48000 "$APP"
python3 make_kit.py
mkdir -p "$HOME/.local/share/applications"
launcher nitro-drums "Nitro Drums" "Hydrogen drum sampler set up for the Alesis Nitro" "$PWD/nitro-drums.sh"
launcher drum-hud "Drum HUD" "Scrolling drum notes for YouTube Music in Firefox" "$PWD/.venv/bin/python $PWD/hud.py"
echo "Done: open Nitro Drums, then Drum HUD, from the app menu."
