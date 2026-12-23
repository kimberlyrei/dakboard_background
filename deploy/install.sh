#!/usr/bin/env bash
# Sets up the dashboard on a Raspberry Pi: a systemd service that runs
# `make_background.py --serve` at boot, and a Chromium kiosk that opens it on login.
# Run from anywhere:  bash deploy/install.sh
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
USER_NAME="$(id -un)"
PORT=8765

# --- server -----------------------------------------------------------------
sudo tee /etc/systemd/system/dakboard.service >/dev/null <<EOF
[Unit]
Description=Dakboard background page server
After=network-online.target
Wants=network-online.target

[Service]
User=${USER_NAME}
WorkingDirectory=${REPO}
ExecStart=/usr/bin/python3 ${REPO}/make_background.py --serve ${PORT}
Restart=always
RestartSec=15

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now dakboard.service

# --- kiosk browser ----------------------------------------------------------
mkdir -p "${HOME}/.config/autostart"
cat > "${HOME}/.config/autostart/dakboard-kiosk.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Dakboard kiosk
Exec=${REPO}/deploy/kiosk.sh ${PORT}
EOF
chmod +x "${REPO}/deploy/kiosk.sh"

echo
echo "Done. Check the server with:  systemctl status dakboard"
echo "Reboot to start the kiosk:    sudo reboot"
