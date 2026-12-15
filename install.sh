#!/usr/bin/env bash
# screentime-linux installer. Usage:
#   curl -fsSL https://raw.githubusercontent.com/Nova123gf/screentime-linux/main/install.sh | bash
#   bash install.sh --uninstall
set -e
REPO="Nova123gf/screentime-linux"
BRANCH="main"
BIN="$HOME/.local/bin"
AUTO="$HOME/.config/autostart"

if [ "$1" = "--uninstall" ]; then
  pkill -f "screentime (track|widget)" 2>/dev/null || true
  rm -f "$BIN/screentime" "$AUTO/screentime-tracker.desktop" "$AUTO/screentime-widget.desktop" "$HOME/.local/share/applications/screentime.desktop"
  echo "Removed. Your data in ~/.local/share/screentime was kept."
  exit 0
fi

missing=""
command -v xprop >/dev/null || missing="$missing x11-utils"
command -v xset  >/dev/null || missing="$missing x11-xserver-utils"
python3 -c "import gi; gi.require_version('Gtk','3.0')" 2>/dev/null || missing="$missing python3-gi gir1.2-gtk-3.0"
if [ -n "$missing" ]; then
  echo "Install these first:  sudo apt install$missing"
  exit 1
fi

mkdir -p "$BIN" "$AUTO"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd)"
if [ -f "$HERE/screentime.py" ]; then
  cp "$HERE/screentime.py" "$BIN/screentime"
else
  curl -fsSL "https://raw.githubusercontent.com/$REPO/$BRANCH/screentime.py" -o "$BIN/screentime"
fi
chmod +x "$BIN/screentime"

for mode in tracker widget; do
  arg="${mode%er}"; [ "$mode" = "tracker" ] && arg="track"
  cat > "$AUTO/screentime-$mode.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Screentime $mode
Exec=$BIN/screentime $arg
X-GNOME-Autostart-Delay=5
NoDisplay=true
DESK
done

mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/screentime.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Screen Time
Comment=Daily screen time per app
Exec=$BIN/screentime detail
Icon=preferences-system-time
Categories=Utility;
Terminal=false
DESK

pkill -f "screentime (track|widget)" 2>/dev/null || true
nohup "$BIN/screentime" track  >/dev/null 2>&1 &
nohup "$BIN/screentime" widget >/dev/null 2>&1 &
echo "Done. Widget is on your desktop (top-right) and starts at every login."
echo "Click the widget (or open \"Screen Time\" from the menu) for past days."
echo "Terminal: screentime today | screentime week | screentime off"
