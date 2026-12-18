# screentime-linux

Digital-Wellbeing-style screen time for Linux desktops (X11, tested target: Linux Mint Cinnamon).
A small desktop card shows today's total and the top apps; click it to browse past days. No graphs, no cloud, no database.

## Install
    curl -fsSL https://raw.githubusercontent.com/Nova123gf/screentime-linux/main/install.sh | bash

Needs: `sudo apt install x11-utils x11-xserver-utils python3-gi gir1.2-gtk-3.0`

## Use
    screentime today    # total + per-app
    screentime week     # last 7 days
    screentime detail   # window: pick any past day, see every app
    screentime off      # screen off, programs keep running (not counted)

## How it works
- Samples every 5 s: screen on + unlocked -> adds time to the active window's app.
- Writes to `~/.local/share/screentime/YYYY-MM.tsv` every 60 s with fsync, so a sudden power cut loses at most a minute.
- Waits for NTP clock sync before writing (for machines whose clock is wrong at boot). Set `SCREENTIME_TRUST_CLOCK=1` to skip that.
- Wayland: supported on KDE Plasma only (see the KDE section below). GNOME/Wayland is not supported yet (no generic active-window API).

## KDE Plasma edition (Wayland or X11)
A separate file, `screentime_kde.py`, for KDE Plasma. Same data files and same widget, but the X11 tools are replaced.

    curl -fsSL https://raw.githubusercontent.com/Nova123gf/screentime-linux/main/install_kde.sh | bash

Needs Python 3 with GTK 3 (`python3-gi`) and `qdbus` (Qt6). Both are already present on Bazzite. Everything installs under `~/.local` and `~/.config/autostart`, so it survives immutable-OS updates. Uninstall: `bash install_kde.sh --uninstall`.

How it differs from the X11 edition:
- Active app: a tiny KWin script reports focus changes over D-Bus (the tracker loads it and reloads it if KWin restarts).
- Screen on/off: `/sys/class/drm/*/dpms`. Locked: `org.freedesktop.ScreenSaver`.
- `screentime off` uses PowerDevil's "Turn Off Screen" action.
- The widget and detail window run through XWayland so they can be pinned to the desktop.

## Tested on
- Linux Mint Cinnamon (X11)
- Bazzite (KDE Plasma 6.7, Wayland) with screentime_kde.py

Everything else is untested. XFCE/MATE/KDE-on-X11 should work (they use the same X11 tools); please open an issue with your result.

Uninstall: `bash install.sh --uninstall` (data is kept).

## Screenshots
Desktop widget (today's total + top apps):

![Widget](screenshots/widget.png)

Click the widget for any past day:

![Detail view](screenshots/detail.png)

Full desktop (widget top-right, detail window open):

![Full desktop](screenshots/desktop.jpg)
