#!/usr/bin/env bash
# screentime-linux installer for KDE Plasma (Wayland or X11). Usage:
#   curl -fsSL https://raw.githubusercontent.com/Nova123gf/screentime-linux/main/install_kde.sh | bash
#   bash install_kde.sh --uninstall
set -e
REPO="Nova123gf/screentime-linux"
BRANCH="main"
BIN="$HOME/.local/bin"
AUTO="$HOME/.config/autostart"
QD="$(command -v qdbus-qt6 || command -v qdbus6 || command -v qdbus || true)"

if [ "$1" = "--uninstall" ]; then
  pkill -f "screentime (track|widget)" 2>/dev/null || true
  [ -n "$QD" ] && "$QD" org.kde.KWin /Scripting org.kde.kwin.Scripting.unloadScript screentime >/dev/null 2>&1 || true
  rm -f "$BIN/screentime" "$AUTO/screentime-tracker.desktop" "$AUTO/screentime-widget.desktop" "$HOME/.local/share/applications/screentime.desktop"
  echo "Removed. Your data in ~/.local/share/screentime was kept."
  exit 0
fi

missing=""
python3 -c "import gi; gi.require_version('Gtk','3.0')" 2>/dev/null || missing="$missing python3-gi+GTK3"
[ -n "$QD" ] || missing="$missing qdbus(qt6)"
if [ -n "$missing" ]; then
  echo "Missing:$missing"
  exit 1
fi
command -v kwin_wayland >/dev/null || command -v kwin_x11 >/dev/null || echo "Warning: KWin not found, this edition is for KDE Plasma."

mkdir -p "$BIN" "$AUTO"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd)"
if [ -f "$HERE/screentime_kde.py" ]; then
  cp "$HERE/screentime_kde.py" "$BIN/screentime"
else
  curl -fsSL "https://raw.githubusercontent.com/$REPO/$BRANCH/screentime_kde.py" -o "$BIN/screentime"
fi
chmod +x "$BIN/screentime"

for arg in track widget; do
  cat > "$AUTO/screentime-$arg.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Screentime $arg
Exec=sh -c "sleep 5; exec $BIN/screentime $arg"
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
setsid nohup "$BIN/screentime" track  >/dev/null 2>&1 &
setsid nohup "$BIN/screentime" widget >/dev/null 2>&1 &
echo "Done. Widget is on your desktop (top-right) and starts at every login."
echo "Click the widget (or open \"Screen Time\" from the menu) for past days."
echo "Terminal: screentime today | screentime week | screentime off"
