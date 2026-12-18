#!/usr/bin/env python3
"""screentime (KDE Plasma / Wayland edition) - Digital-Wellbeing-style screen time for Linux.

  screentime track    background tracker (autostart)
  screentime widget   desktop card with total + per-app time (click it for details)
  screentime detail   window with any past day, per-app list
  screentime today    print today's numbers in the terminal
  screentime week     last 7 days, totals only
  screentime off      turn the screen off now (programs keep running)

Time counts only while the screen is ON and unlocked, so a screen that is off
(or locked) is not counted. Data: ~/.local/share/screentime/YYYY-MM.tsv
"""
import datetime
import fcntl
import glob
import os
import re
import signal
import subprocess
import sys
import time

os.environ.setdefault("GDK_BACKEND", "x11")  # XWayland for the GTK3 windows

DATA_DIR = os.path.join(
    os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share")), "screentime")
TICK = float(os.environ.get("SCREENTIME_TICK", 5))      # sample every N sec
FLUSH = float(os.environ.get("SCREENTIME_FLUSH", 60))   # write to disk every N sec
TOP_N = int(os.environ.get("SCREENTIME_TOP", 5))        # apps shown in widget
TRUST_CLOCK = os.environ.get("SCREENTIME_TRUST_CLOCK") == "1"

SHORT = {
    "brave-browser": "Brave", "code": "VS Code", "nemo": "Files",
    "gnome-terminal-server": "Terminal", "nemo-desktop": "Desktop",
    "cinnamon": "Desktop", "vlc": "VLC", "discord": "Discord",
}


def run(cmd, timeout=3):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return ""


# ---------------------------------------------------------------- clock ----
def clock_synced():
    """No-battery laptops start with a wrong clock; wait until NTP fixed it."""
    if TRUST_CLOCK:
        return True
    return run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"]).strip() == "yes"


# ----------------------------------------------------------------- data ----
def log_path(d):
    return os.path.join(DATA_DIR, d.strftime("%Y-%m") + ".tsv")


def read_day(d):
    """{app: seconds} for one date. Damaged lines (power cut) are skipped."""
    totals = {}
    try:
        with open(log_path(d), encoding="utf-8", errors="ignore") as f:
            for line in f:
                p = line.rstrip("\n").split("\t")
                if len(p) != 3 or p[0] != d.isoformat():
                    continue
                try:
                    totals[p[1]] = totals.get(p[1], 0) + int(p[2])
                except ValueError:
                    pass
    except OSError:
        pass
    return totals


def fmt(sec):
    m = int(sec // 60)
    return f"{m // 60}h {m % 60}m" if m >= 60 else f"{m}m"


# ------------------------------------------------------------ app names ----
_NAMES = None


def load_desktop_names():
    names = {}
    dirs = ["/usr/share/applications", "/var/lib/flatpak/exports/share/applications",
            os.path.expanduser("~/.local/share/applications"),
            os.path.expanduser("~/.local/share/flatpak/exports/share/applications")]
    for d in dirs:
        for path in glob.glob(os.path.join(d, "*.desktop")):
            name = wm = None
            try:
                with open(path, encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        if line.startswith("Name=") and name is None:
                            name = line[5:].strip()
                        elif line.startswith("StartupWMClass="):
                            wm = line[15:].strip()
            except OSError:
                continue
            if name:
                names[(wm or os.path.basename(path)[:-8]).lower()] = name
    return names


def friendly(wm_class):
    global _NAMES
    key = wm_class.lower()
    if key in SHORT:
        return SHORT[key]
    if _NAMES is None:
        _NAMES = load_desktop_names()
    return _NAMES.get(key) or wm_class.replace("-", " ").replace("_", " ").title()


# --------------------------------------------------------- screen state ----
def active_app():
    raw = _cur["app"] or "Desktop"
    key = raw.lower()
    if key in KDE_SHORT:
        return KDE_SHORT[key]
    return friendly(raw)


def screen_on():
    seen = False
    for d in glob.glob("/sys/class/drm/card*-*/"):
        try:
            if open(d + "status").read().strip() != "connected":
                continue
            seen = True
            if open(d + "dpms").read().strip() == "On":
                return True
        except OSError:
            continue
    return not seen


def locked():
    out = _qdbus("org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver.GetActive")
    if out:
        return out == "true"
    sid = os.environ.get("XDG_SESSION_ID")
    if sid:
        return run(["loginctl", "show-session", sid, "-p", "LockedHint", "--value"]).strip() == "yes"
    return False


def screen_off_now():
    _qdbus("org.kde.kglobalaccel", "/component/org_kde_powerdevil",
           "org.kde.kglobalaccel.Component.invokeShortcut", "Turn Off Screen")


# ---------------------------------------------------- KDE Plasma (Wayland) ----
# Active window: a tiny KWin script calls back over D-Bus when focus changes.
# Screen on/off: sysfs. Lock state: org.freedesktop.ScreenSaver.
import shutil
import threading

_QD = next((q for q in ("qdbus-qt6", "qdbus6", "qdbus") if shutil.which(q)), "qdbus-qt6")
_cur = {"app": "Desktop"}
KDE_SHORT = {
    "org.kde.konsole": "Terminal", "org.kde.dolphin": "Files", "org.kde.kate": "Kate",
    "org.kde.spectacle": "Spectacle", "org.kde.plasmashell": "Desktop", "plasmashell": "Desktop",
    "org.kde.krunner": "Desktop", "krunner": "Desktop", "brave-browser": "Brave",
}
KWIN_JS = """function send(w) {
    callDBus("org.screentime.Tracker", "/", "org.screentime.Tracker", "SetActive",
             w ? (w.resourceClass || w.desktopFileName || "?") : "Desktop");
}
workspace.windowActivated.connect(send);
send(workspace.activeWindow);
"""
_DBUS_XML = '<node><interface name="org.screentime.Tracker"><method name="SetActive"><arg type="s" direction="in"/></method></interface></node>'


def _qdbus(*args):
    return run([_QD] + list(args)).strip()


def _serve(ready):
    import warnings
    warnings.filterwarnings("ignore", category=DeprecationWarning)
    from gi.repository import Gio, GLib
    node = Gio.DBusNodeInfo.new_for_xml(_DBUS_XML)

    def on_call(conn, sender, path, iface, method, params, inv):
        _cur["app"] = params.unpack()[0]
        inv.return_value(None)

    def on_bus(conn, name):
        conn.register_object("/", node.interfaces[0], on_call, None, None)

    def on_name(conn, name):
        ready.set()

    Gio.bus_own_name(Gio.BusType.SESSION, "org.screentime.Tracker", Gio.BusNameOwnerFlags.NONE,
                     on_bus, on_name, None)
    GLib.MainLoop().run()


def kwin_ensure(force=False):
    """Load the KWin script (again if KWin restarted or force)."""
    if not force and _qdbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.isScriptLoaded", "screentime") == "true":
        return
    path = os.path.join(DATA_DIR, "kwin_active.js")
    with open(path, "w", encoding="utf-8") as f:
        f.write(KWIN_JS)
    _qdbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", "screentime")
    sid = _qdbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", path, "screentime")
    if sid.isdigit():
        _qdbus("org.kde.KWin", "/Scripting/Script" + sid, "org.kde.kwin.Script.run")


def kde_start():
    ready = threading.Event()
    threading.Thread(target=_serve, args=(ready,), daemon=True).start()
    ready.wait(5)
    kwin_ensure(force=True)


# -------------------------------------------------------------- locking ----
def single_instance(name):
    path = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), f"screentime-{name}.lock")
    f = open(path, "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit(0)
    return f


# --------------------------------------------------------------- tracker ----
def track():
    _lock = single_instance("track")
    os.makedirs(DATA_DIR, exist_ok=True)
    kde_start()
    buf = {}
    state = {"first": True}

    def flush():
        """Append whole seconds to the log. Waits (in memory) for clock sync."""
        if not buf or not clock_synced():
            return
        today = datetime.date.today()
        lines = []
        for app in list(buf):
            whole = int(buf[app])
            if whole > 0:
                lines.append(f"{today.isoformat()}\t{app}\t{whole}\n")
                buf[app] -= whole
        if not lines:
            return
        text = ("\n" if state["first"] else "") + "".join(lines)  # guards a torn last line
        with open(log_path(today), "a", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())          # survive a sudden power cut
        state["first"] = False

    def bye(*_):
        flush()
        sys.exit(0)

    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)

    last = last_flush = time.monotonic()
    while True:
        time.sleep(TICK)
        now = time.monotonic()
        dt = now - last
        last = now
        if dt > TICK * 3:                 # suspend / hiccup: don't count the gap
            dt = 0
        try:
            if dt and screen_on() and not locked():
                app = active_app()
                buf[app] = buf.get(app, 0) + dt
            if now - last_flush >= FLUSH:
                kwin_ensure()
                flush()
                last_flush = now
        except Exception:
            pass


# ---------------------------------------------------------------- widget ----
CSS = b"""
window { background: transparent; }
.card { background: rgba(24,26,32,0.93); border-radius: 28px; padding: 18px 20px; }
.title { color: #c9ccd3; font-size: 14px; }
.total { color: #ffffff; font-size: 44px; font-weight: 700; }
.name { color: #e6e8ee; font-size: 14px; }
.note { color: #9aa0ac; font-size: 13px; }
.pill { border-radius: 20px; padding: 6px 10px; font-weight: 600; font-size: 13px; color: #15171c; }
.p0 { background: #f1f1f4; }
.p1 { background: #9a9ca8; }
.p2 { background: #d6e0ff; }
.p3 { background: #7f8396; }
.p4 { background: #b9c3e6; }
window.detailwin, .detailwin viewport, .detailwin scrolledwindow { background: #181a20; }
.daylabel { color: #e6e8ee; font-size: 16px; font-weight: 600; }
.navbtn { background-image: none; background-color: #262a33; color: #e6e8ee;
          border: none; border-radius: 18px; box-shadow: none; padding: 2px 16px; font-size: 18px; }
.navbtn:disabled { color: #4a4e59; }
"""

_css_loaded = [False]


def _ensure_css(Gtk, Gdk):
    if _css_loaded[0]:
        return
    prov = Gtk.CssProvider()
    prov.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    _css_loaded[0] = True


def _label(Gtk, text, cls, xalign=0):
    l = Gtk.Label(label=text, xalign=xalign)
    l.get_style_context().add_class(cls)
    return l


def _row(Gtk, Pango, pill_text, name_text, i):
    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    pill = _label(Gtk, pill_text, "pill", xalign=0.5)
    pill.get_style_context().add_class(f"p{i % 5}")
    pill.set_size_request(72, -1)
    name = _label(Gtk, name_text, "name")
    name.set_ellipsize(Pango.EllipsizeMode.END)
    name.set_max_width_chars(18)
    row.pack_start(pill, False, False, 0)
    row.pack_start(name, True, True, 0)
    return row


def days_with_data():
    days = set()
    for path in glob.glob(os.path.join(DATA_DIR, "*.tsv")):
        try:
            with open(path, encoding="utf-8", errors="ignore") as f:
                for line in f:
                    p = line.split("\t")
                    if len(p) == 3:
                        try:
                            days.add(datetime.date.fromisoformat(p[0]))
                        except ValueError:
                            pass
        except OSError:
            pass
    return sorted(days)


def day_label(d):
    today = datetime.date.today()
    if d == today:
        return "Today"
    if d == today - datetime.timedelta(days=1):
        return "Yesterday"
    return f"{d.strftime('%a, %b')} {d.day}"


_detail = {"win": None}


def open_detail(standalone=False):
    """Window: pick a day with < >, see its total and every app."""
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk, Pango

    if _detail["win"] is not None:
        _detail["win"].present()
        return _detail["win"]
    _ensure_css(Gtk, Gdk)

    st = {"day": datetime.date.today()}
    win = Gtk.Window(title="Screen time")
    win.set_default_size(380, 620)
    win.get_style_context().add_class("detailwin")
    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    outer.set_border_width(20)
    win.add(outer)

    nav = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    prev = Gtk.Button(label="\u2039")
    nxt = Gtk.Button(label="\u203a")
    for b in (prev, nxt):
        b.get_style_context().add_class("navbtn")
        b.set_relief(Gtk.ReliefStyle.NONE)
    datel = _label(Gtk, "", "daylabel", xalign=0.5)
    nav.pack_start(prev, False, False, 0)
    nav.pack_start(datel, True, True, 0)
    nav.pack_end(nxt, False, False, 0)
    outer.pack_start(nav, False, False, 0)
    outer.pack_start(_label(Gtk, "Screen time", "title"), False, False, 0)
    total = _label(Gtk, "--", "total")
    outer.pack_start(total, False, False, 0)
    scroller = Gtk.ScrolledWindow()
    scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroller.set_vexpand(True)
    rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    rows.set_margin_top(10)
    scroller.add(rows)
    outer.pack_start(scroller, True, True, 0)

    def refresh():
        today = datetime.date.today()
        days = days_with_data()
        first = min(days[0], today) if days else today
        d = st["day"]
        prev.set_sensitive(d > first)
        nxt.set_sensitive(d < today)
        datel.set_text(day_label(d))
        for c in rows.get_children():
            rows.remove(c)
        if not clock_synced():
            total.set_text("--")
            rows.pack_start(_label(Gtk, "Waiting for clock sync...", "note"), False, False, 0)
        else:
            t = read_day(d)
            total.set_text(fmt(sum(t.values())))
            items = sorted(t.items(), key=lambda x: -x[1])
            if not items:
                rows.pack_start(_label(Gtk, "No data for this day", "note"), False, False, 0)
            for i, (app, sec) in enumerate(items):
                rows.pack_start(_row(Gtk, Pango, "<1m" if sec < 60 else fmt(sec), app, i),
                                False, False, 0)
        rows.show_all()
        return True

    def go(delta):
        st["day"] += datetime.timedelta(days=delta)
        refresh()

    prev.connect("clicked", lambda *_: go(-1))
    nxt.connect("clicked", lambda *_: go(1))
    sid = GLib.timeout_add_seconds(30, refresh)

    def on_destroy(*_):
        GLib.source_remove(sid)
        _detail["win"] = None
        if standalone:
            Gtk.main_quit()

    def on_key(_w, ev):
        if ev.keyval == Gdk.KEY_Escape:
            win.destroy()

    win.connect("destroy", on_destroy)
    win.connect("key-press-event", on_key)
    _detail["win"] = win
    refresh()
    win.show_all()
    return win


def run_detail():
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    _lock = single_instance("detail")
    open_detail(standalone=True)
    Gtk.main()


def widget():
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk, Pango

    _lock = single_instance("widget")
    W = 280

    win = Gtk.Window()
    win.set_title("Screen time")
    win.set_decorated(False)
    win.set_resizable(False)
    win.set_skip_taskbar_hint(True)
    win.set_skip_pager_hint(True)
    win.set_accept_focus(False)
    win.set_keep_below(True)
    win.stick()
    win.set_app_paintable(True)
    visual = win.get_screen().get_rgba_visual()
    if visual:
        win.set_visual(visual)

    _ensure_css(Gtk, Gdk)

    def label(text, cls, **kw):
        return _label(Gtk, text, cls, kw.get("xalign", 0))

    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    card.get_style_context().add_class("card")
    card.set_size_request(W, -1)
    card.pack_start(label("Screen time", "title"), False, False, 0)
    total = label("--", "total")
    card.pack_start(total, False, False, 0)
    rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    rows.set_margin_top(10)
    card.pack_start(rows, False, False, 0)
    win.add(card)

    def update():
        for child in rows.get_children():
            rows.remove(child)
        if not clock_synced():
            total.set_text("--")
            rows.pack_start(label("Waiting for clock sync...", "note"), False, False, 0)
        else:
            t = read_day(datetime.date.today())
            total.set_text(fmt(sum(t.values())))
            top = [(a, s) for a, s in sorted(t.items(), key=lambda x: -x[1]) if s >= 60][:TOP_N]
            if not top:
                rows.pack_start(label("Nothing tracked yet", "note"), False, False, 0)
            for i, (app, sec) in enumerate(top):
                rows.pack_start(_row(Gtk, Pango, fmt(sec), app, i), False, False, 0)
        rows.show_all()
        return True

    def on_click(_w, ev):
        if ev.button == 1:
            open_detail()

    win.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
    win.connect("button-press-event", on_click)
    update()
    win.show_all()
    disp = Gdk.Display.get_default()
    mon = disp.get_primary_monitor() or disp.get_monitor(0)
    area = mon.get_workarea()
    win.move(area.x + area.width - W - 24, area.y + 24)
    GLib.timeout_add_seconds(30, update)
    Gtk.main()


# ------------------------------------------------------------------- cli ----
def cli_today():
    if not clock_synced():
        print("Clock not synced yet - waiting for the time to settle.")
        return
    t = read_day(datetime.date.today())
    print(f"Screen time today: {fmt(sum(t.values()))}")
    for app, sec in sorted(t.items(), key=lambda x: -x[1]):
        if sec >= 60:
            print(f"  {fmt(sec):>7}  {app}")


def cli_week():
    if not clock_synced():
        print("Clock not synced yet - waiting for the time to settle.")
        return
    today = datetime.date.today()
    for i in range(6, -1, -1):
        d = today - datetime.timedelta(days=i)
        print(f"{d.strftime('%a %d %b')}  {fmt(sum(read_day(d).values())):>7}")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "today"
    if cmd == "track":
        track()
    elif cmd == "widget":
        widget()
    elif cmd == "detail":
        run_detail()
    elif cmd == "today":
        cli_today()
    elif cmd == "week":
        cli_week()
    elif cmd == "off":
        screen_off_now()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
