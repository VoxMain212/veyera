#!/bin/sh
set -eu
cd "$(dirname "$0")"
app="$HOME/.local/share/veyra"
menu="$HOME/.local/share/applications"
mkdir -p "$app/icons" "$menu"
install -m 644 BUILD_VERSION VERSION en.json update.py localize.py audit.py health.py security.py access.py appimage.py preferences.py events.py tray.py planner.py Main.qml engine.py main.py guard.py power.py LICENSE "$app/"
install -m 644 icons/*.svg "$app/icons/"
cat > "$menu/io.github.VoxMain212.Veyra.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Veyera
Comment=ClamAV desktop scanner
Comment[ru]=Проверка файлов и системы с ClamAV
Exec=/usr/bin/python3 "$app/main.py"
Icon=$app/icons/logo.svg
Terminal=false
Categories=System;Security;
Keywords=Veyra;ClamAV;Scanner;Антивирус;
Actions=GameOn;GameOff;

[Desktop Action GameOn]
Name=Game mode
Name[ru]=Включить игровой режим
Exec=/usr/bin/python3 "$app/power.py" on

[Desktop Action GameOff]
Name=Resume scans
Name[ru]=Возобновить проверки
Exec=/usr/bin/python3 "$app/power.py" off
DESKTOP
if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ -S "$XDG_RUNTIME_DIR/bus" ]; then
    (cd "$app" && /usr/bin/python3 -c 'import events; events.configure()')
    if systemctl --user is-active --quiet veyra-downloads.service; then
        if grep -q '"scanning": false' "$HOME/.local/state/veyra/monitor.json"; then
            systemctl --user restart veyra-downloads.service
        fi
    fi
fi
