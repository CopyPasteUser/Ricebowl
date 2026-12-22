#!/usr/bin/env bash
# Einmal ausführen: bash setup.sh – holt Zeichen-Bibliothek, Symbole, Schrift, Stimme und Trend-Werkzeug.
set -e
cd "$(dirname "$0")"
fehlt=""
for p in node npm ffmpeg python3; do command -v "$p" >/dev/null || fehlt="$fehlt $p"; done
if [ -n "$fehlt" ]; then echo "Bitte zuerst installieren:$fehlt"; echo "Ubuntu/Debian: sudo apt install nodejs npm ffmpeg python3-venv"; echo "Arch: sudo pacman -S nodejs npm ffmpeg python"; exit 1; fi
if [ "$(node -p 'process.versions.node.split(".")[0]')" -lt 18 ]; then echo "Node ist zu alt ($(node -v)), nötig ist 18 oder neuer."; exit 1; fi
npm install --silent --no-fund --no-audit
[ -x .venv/bin/pip ] || { rm -rf .venv; python3 -m venv .venv; } || { echo "Python-Umgebung ging nicht. Ubuntu/Debian: sudo apt install python3-venv"; exit 1; }
.venv/bin/pip install -q --disable-pip-version-check -U edge-tts yt-dlp
# Lokale Stimmen (Phonon, Kokoro) samt Wortzeiten und Betonung; ohne sie nimmt vv die Online-Stimme
.venv/bin/pip install -q --disable-pip-version-check -U ptts onnxruntime huggingface_hub praat-parselmouth kokoro-onnx || echo "Hinweis: Die lokalen Stimmen ließen sich nicht einrichten, vv nutzt die Online-Stimme."
touch .venv/fertig
node -e "import('./bild.mjs').then(b => console.log('Bereit: ' + b.SETS.length + ' Schauplätze, ' + b.LOOKS.length + ' Looks'))"
