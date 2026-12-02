#!/bin/sh
set -eu

repo=$(cd "$(dirname "$0")/.." && pwd)
node_bin=$(dirname "$(command -v node)")
unit="$HOME/.config/systemd/user/summa.service"

mkdir -p "$(dirname "$unit")" "$HOME/.local/bin"
cat > "$unit" <<EOF
[Unit]
Description=summa YouTube summarizer

[Service]
WorkingDirectory=$repo
Environment=PATH=$node_bin:/usr/local/bin:/usr/bin:/bin
ExecStart=$repo/.venv/bin/summa serve
Restart=on-failure

[Install]
WantedBy=default.target
EOF

# Keep the YouTube libraries current: YouTube changes often, and old versions stop working.
units=$(dirname "$unit")
cat > "$units/summa-update.service" <<EOF
[Unit]
Description=Upgrade summa's YouTube libraries

[Service]
Type=oneshot
ExecStart=$repo/scripts/update-youtube-libs.sh
EOF
cat > "$units/summa-update.timer" <<EOF
[Unit]
Description=Upgrade summa's YouTube libraries daily

[Timer]
OnCalendar=daily
RandomizedDelaySec=1h
Persistent=true

[Install]
WantedBy=timers.target
EOF

ln -sf "$repo/.venv/bin/summa" "$HOME/.local/bin/summa"
systemctl --user daemon-reload
systemctl --user enable summa
systemctl --user enable --now summa-update.timer
systemctl --user restart summa
echo "summa is running at http://127.0.0.1:8000"
