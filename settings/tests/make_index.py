"""Writes winsettings/rows.json: every setting on every page, so that the search finds it. Run it after adding rows.

The names come from two places: the pages themselves, opened once, and the code, for what needs hardware or programs that this
PC lacks. Only words that stand in the code are taken, so nothing of this computer (networks, devices, people) gets into the file.
"""
import ast
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.join(HERE, "..", "winsettings")
FILE = os.path.join(CODE, "rows.json")
# What a page says when there is nothing to show is no setting.
STATE = re.compile(r"(No|Not|Nothing|Looking for|Installing|Choose an app$|Updates? available|Your |Status$|The SIM card is|An app is holding|"
                   r"Closing the lid$|Check again|You're|There)\b|.*\b(yet|failed|needs? a Wayland session|need a Wayland session)$")
# These show one thing that was chosen elsewhere, and are empty without it; or only list what will be removed.
# These list apps, packages or services: a name on them is only a setting when the page itself says it.
LISTS = {"notifications", "update", "update-history", "startup", "installed-apps", "usb", "troubleshoot"}
# Fields of windows and messages.
SKIP = {"When", "Others may", "Shared folder", "Profile", "Address", "Zone shown below", "This camera cannot be opened", "This account needs attention", "Reading the history",
        "Signing in by finger is not set up", "Only your own programs' messages are shown", "Terminal", "Remove this VPN", "Remove this connection", "VPN type", "Network adapter"}
# Shared with the pages of Wi-Fi networks, where these are; for a cable they stay hidden.
WIFI_ONLY = {"View Wi-Fi security key", "Share this network", "Random hardware addresses"}
NEEDS_CHOICE = {"vpn-properties", "dialup-properties", "app-options", "network-reset", "home"}
MAKERS = {"row": (0, 1), "link": (1,), "expander": (1,), "switch": (1,), "choice": (1,), "slider": (1,), "button_row": (1,), "inner_link": (1,), "_switch": (0,), "Row": (1,), "Expander": (1,)}


def constants():
    """Every text in the code."""
    out = {t for titles in COMPOSED.values() for t in titles}
    for folder, _, files in os.walk(CODE):
        for name in files:
            if name.endswith(".py"):
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    out |= {n.value for n in ast.walk(ast.parse(f.read())) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    return out


# Names the code puts together from parts.
COMPOSED = {"power": ("On battery power, make my device sleep after", "On battery power, when that time is up", "When plugged in, make my device sleep after", "When plugged in, when that time is up"),
            "pen": ("Left edge", "Right edge", "Top edge", "Bottom edge"), "proxy": ("HTTP proxy", "HTTPS proxy", "SOCKS proxy")}
_code = {}


def _said(page):
    if not _code:
        from winsettings import catalog
        for p, title, _, _ in from_code(catalog):
            _code.setdefault(p, set()).add(title)
    return _code.get(page, ())


def wanted(page, title):
    # Programs and packages are written small; settings are not.
    return page not in NEEDS_CHOICE and len(title) > 1 and not title[0].islower() and title not in SKIP and not (page == "ethernet" and title in WIFI_ONLY) and (page not in LISTS or title in _said(page)) and not STATE.match(title)


def from_code(catalog):
    """[page, title, description, heading] of the rows a page makes with fixed words."""
    out = []
    for page, (_, _, module, cls) in catalog.PAGES.items():
        with open(os.path.join(CODE, "pages", module + ".py"), encoding="utf-8") as f:
            body = next(n for n in ast.parse(f.read()).body if isinstance(n, ast.ClassDef) and n.name == cls)
        for n in ast.walk(body):
            name = getattr(n.func, "attr", getattr(n.func, "id", "")) if isinstance(n, ast.Call) else ""
            if name not in MAKERS:
                continue
            args = [a.value if isinstance(a, ast.Constant) and isinstance(a.value, str) else None for a in n.args]
            at = MAKERS[name][-1]
            if name == "row" and not (isinstance(n.func.value, ast.Name) and n.func.value.id == "self"):
                at = 0          # a line of an expander has no picture
            if len(args) > at and args[at]:
                out.append([page, args[at], (args + [None] * 2)[at + 1] or "", ""])
    return out


def on_pages(win, catalog, known, pause):
    """The same from the pages as they are on this computer."""
    from winsettings.controls import Expander, Row
    out = []
    for page in catalog.PAGES:
        win.go(page)
        pause()
        for r in win.pages[page].sheet.findChildren(Row):
            title, text, heading, p = r.a.text(), r.b.text(), "", r.parentWidget()
            while p is not None:
                if isinstance(p, Expander) and p.head is not r:
                    heading = p.head.a.text()
                    break
                p = p.parentWidget()
            if title in known:
                out.append([page, title, text if text in known else "", heading if heading in known else ""])
    return out


def main():
    os.environ.update(QT_QPA_PLATFORM="offscreen", GSETTINGS_BACKEND="memory", WIN11_SETTINGS_DRY="1", XDG_SESSION_TYPE="wayland", XDG_CONFIG_HOME=tempfile.mkdtemp(), LC_ALL="C.UTF-8")
    sys.path.insert(0, os.path.join(HERE, ".."))
    from PyQt5.QtTest import QTest
    from winsettings import catalog
    from winsettings.app import create_app
    app = create_app(["settings"])
    from winsettings.window import SettingsWindow
    win = SettingsWindow("home")
    win.show()
    found = {}
    pages = {catalog.PAGES[p][0].casefold() for p in catalog.PAGES}
    seen = on_pages(win, catalog, constants(), lambda: QTest.qWait(250))
    for page, title, text, heading in seen + from_code(catalog):
        if wanted(page, title) and title.casefold() not in pages:
            old = found.setdefault((page, title.casefold()), [page, title, text, heading])
            old[2], old[3] = old[2] or text, old[3] or heading
    for page, titles in COMPOSED.items():
        for title in titles:
            found.setdefault((page, title.casefold()), [page, title, "", ""])
    from winsettings import keys
    for group, _, lines in keys.GROUPS:     # those of closed groups are not on the page yet
        for _, _, name in lines:
            found.setdefault(("shortcuts", name.casefold()), ["shortcuts", name, "", group])
    order = list(catalog.PAGES)
    rows = sorted(found.values(), key=lambda r: (order.index(r[0]), r[1]))
    with open(FILE, "w", encoding="utf-8") as f:
        f.write("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n]\n")
    print(len(rows), "rows")
    if "-v" in sys.argv:
        here = {(p, t.casefold()) for p, t, _, _ in seen}
        print("only in the code:", [(r[0], r[1]) for r in rows if (r[0], r[1].casefold()) not in here])
    sys.stdout.flush()
    del app
    os._exit(0)


if __name__ == "__main__":
    main()
