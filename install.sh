#!/bin/sh
set -eu
cd "$(dirname "$0")"
app="$HOME/.local/share/veyra"
menu="$HOME/.local/share/applications"
mkdir -p "$app/icons" "$menu"
install -m 644 Main.qml engine.py main.py LICENSE "$app/"
install -m 644 icons/*.svg "$app/icons/"
cat > "$menu/io.github.VoxMain212.Veyra.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Veyra
Comment=ClamAV desktop scanner
Comment[ru]=Проверка файлов и системы с ClamAV
Exec=/usr/bin/python3 "$app/main.py"
Icon=$app/icons/logo.svg
Terminal=false
Categories=System;Security;
Keywords=ClamAV;Scanner;Антивирус;
DESKTOP
