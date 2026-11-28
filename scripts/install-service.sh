#!/bin/sh
set -eu

repo=$(cd "$(dirname "$0")/.." && pwd)
node_bin=$(dirname "$(command -v node)")
unit="$HOME/.config/systemd/user/summa.service"

[ -d "$repo/web/node_modules" ] || "$node_bin/npm" --prefix "$repo/web" ci

mkdir -p "$(dirname "$unit")" "$HOME/.local/bin"
cat > "$unit" <<EOF
[Unit]
Description=summa YouTube summarizer

[Service]
WorkingDirectory=$repo
Environment=PATH=$node_bin:/usr/local/bin:/usr/bin:/bin
ExecStartPre=$node_bin/npm --prefix web run build
ExecStart=$repo/.venv/bin/summa serve
Restart=on-failure

[Install]
WantedBy=default.target
EOF

ln -sf "$repo/.venv/bin/summa" "$HOME/.local/bin/summa"
systemctl --user daemon-reload
systemctl --user enable summa
systemctl --user restart summa
echo "summa is running at http://127.0.0.1:8000"
