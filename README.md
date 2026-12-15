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
- Wayland is not supported yet (no generic active-window API).

## Tested on
- Linux Mint Cinnamon (X11)

Everything else is untested. XFCE/MATE/KDE-on-X11 should work (they use the same X11 tools); please open an issue with your result.

Uninstall: `bash install.sh --uninstall` (data is kept).

## Screenshots
Desktop widget (today's total + top apps):

![Widget](screenshots/widget.png)

Click the widget for any past day:

![Detail view](screenshots/detail.png)

Full desktop (widget top-right, detail window open):

![Full desktop](screenshots/desktop.jpg)
