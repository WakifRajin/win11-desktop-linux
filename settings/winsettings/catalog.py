"""Which pages there are, how they hang together, and what the search finds."""

# id: (title, parent, module, class)
PAGES = {
    "home": ("Home", None, "home", "Home"),
    "system": ("System", None, "home", "System"),
    "devices": ("Bluetooth & devices", None, "devices", "Devices"),
    "network": ("Network & internet", None, "network", "Network"),
    "personalization": ("Personalization", None, "personalization", "Personalization"),
    "apps": ("Apps", None, "apps", "Apps"),
    "accounts": ("Accounts", None, "accounts", "Accounts"),
    "time-language": ("Time & language", None, "timelang", "TimeLanguage"),
    "accessibility": ("Accessibility", None, "accessibility", "Accessibility"),
    "privacy": ("Privacy & security", None, "privacy", "Privacy"),
    "update": ("System Update", None, "update", "Update"),

    "display": ("Display", "system", "display", "Display"),
    "night-light": ("Night light", "display", "display", "NightLight"),
    "color-profiles": ("Color profiles", "display", "colorprofiles", "Profiles"),
    "sound": ("Sound", "system", "sound", "Sound"),
    "volume-mixer": ("Volume mixer", "sound", "sound", "Mixer"),
    "sound-device": ("Sound device", "sound", "sounddevice", "Properties"),
    "notifications": ("Notifications", "system", "notifications", "Notifications"),
    "focus": ("Focus", "system", "focus", "Focus"),
    "power": ("Power & battery", "system", "power", "Power"),
    "battery": ("Battery details", "power", "battery", "Battery"),
    "storage": ("Storage", "system", "storage", "Storage"),
    "temporary-files": ("Temporary files", "storage", "storage", "Temporary"),
    "disks": ("Disks & volumes", "storage", "disks", "Disks"),
    "multitasking": ("Multitasking", "system", "multitasking", "Multitasking"),
    "remote-desktop": ("Remote Desktop", "system", "remote", "Remote"),
    "developers": ("For developers", "system", "developers", "Developers"),
    "about": ("About", "system", "about", "About"),

    "mouse": ("Mouse", "devices", "devices", "Mouse"),
    "touchpad": ("Touchpad", "devices", "devices", "Touchpad"),
    "pen": ("Pen & touch", "devices", "pen", "Pen"),
    "autoplay": ("AutoPlay", "devices", "devices", "AutoPlay"),
    "printers": ("Printers & scanners", "devices", "printers", "Printers"),

    "wifi": ("Wi-Fi", "network", "wifi", "Wifi"),
    "known-networks": ("Manage known networks", "wifi", "wifi", "Known"),
    "ethernet": ("Ethernet", "network", "connection", "Ethernet"),
    "vpn": ("VPN", "network", "vpn", "Vpn"),
    "hotspot": ("Mobile hotspot", "network", "hotspot", "Hotspot"),
    "proxy": ("Proxy", "network", "network", "Proxy"),
    "wifi-properties": ("Network properties", "wifi", "connection", "Properties"),
    "vpn-properties": ("VPN options", "vpn", "vpn", "VpnProperties"),
    "airplane": ("Airplane mode", "network", "network", "Airplane"),
    "cellular": ("Cellular", "network", "cellular", "Cellular"),
    "network-status": ("Advanced network settings", "network", "adapters", "Advanced"),
    "data-usage": ("Data usage", "network-status", "adapters", "Usage"),
    "hardware": ("Hardware and connection properties", "network-status", "adapters", "Hardware"),
    "network-reset": ("Network reset", "network-status", "adapters", "Reset"),

    "background": ("Background", "personalization", "personalization", "Background"),
    "colors": ("Colors", "personalization", "personalization", "Colors"),
    "lockscreen": ("Lock screen", "personalization", "personalization", "LockScreen"),
    "taskbar": ("Taskbar", "personalization", "personalization", "TaskbarPage"),
    "themes": ("Themes", "personalization", "themes", "Themes"),
    "start": ("Start", "personalization", "startmenu", "StartPage"),
    "fonts": ("Fonts", "personalization", "fonts", "Fonts"),

    "installed-apps": ("Installed apps", "apps", "apps", "Installed"),
    "app-options": ("App options", "installed-apps", "appoptions", "Options"),
    "default-apps": ("Default apps", "apps", "apps", "Defaults"),
    "startup": ("Startup", "apps", "apps", "Startup"),

    "your-info": ("Your info", "accounts", "accounts", "YourInfo"),
    "email-accounts": ("Email & accounts", "accounts", "online", "Online"),
    "sign-in": ("Sign-in options", "accounts", "accounts", "SignIn"),
    "other-users": ("Other users", "accounts", "users", "Users"),

    "time": ("Date & time", "time-language", "timelang", "DateTime"),
    "language": ("Language & region", "time-language", "timelang", "Language"),
    "typing": ("Typing", "time-language", "timelang", "Typing"),
    "shortcuts": ("Keyboard shortcuts", "time-language", "shortcuts", "Shortcuts"),

    "text-size": ("Text size", "accessibility", "accessibility", "TextSize"),
    "visual-effects": ("Visual effects", "accessibility", "accessibility", "VisualEffects"),
    "pointer": ("Mouse pointer and touch", "accessibility", "accessibility", "Pointer"),
    "magnifier": ("Magnifier", "accessibility", "accessibility", "Magnifier"),
    "contrast": ("Contrast", "accessibility", "accessibility", "Contrast"),
    "narrator": ("Screen reader", "accessibility", "accessibility", "Reader"),
    "a11y-audio": ("Audio", "accessibility", "accessibility", "Audio"),
    "a11y-keyboard": ("Keyboard", "accessibility", "accessibility", "Keyboard"),
    "a11y-mouse": ("Mouse keys and clicking", "accessibility", "accessibility", "MouseHelp"),

    "location": ("Location", "privacy", "privacy", "Location"),
    "firewall": ("Firewall", "privacy", "firewall", "Firewall"),
    "device-security": ("Device security", "privacy", "security", "Security"),
    "camera": ("Camera", "privacy", "privacy", "Camera"),
    "microphone": ("Microphone", "privacy", "privacy", "Microphone"),
    "other-permissions": ("Other permissions", "privacy", "permissions", "Others"),
    "file-history": ("File history & trash", "privacy", "privacy", "History"),
    "screen-lock": ("Screen lock", "privacy", "privacy", "ScreenLock"),
    "diagnostics": ("Diagnostics & feedback", "privacy", "privacy", "Diagnostics"),

    "update-history": ("Update history", "update", "update", "History"),
}

NAV = (("home", "home"), ("system", "system"), ("devices", "bluetooth"), ("network", "network"), ("personalization", "personalization"), ("apps", "apps"),
       ("accounts", "accounts"), ("time-language", "time"), ("accessibility", "accessibility"), ("privacy", "privacy"), ("update", "update"))

# Other names for a page: short ones, and those of Windows' ms-settings: addresses.
OTHER = {
    "": "home", "bluetooth": "devices", "bluetooth-and-devices": "devices", "connecteddevices": "devices", "mousetouchpad": "mouse", "devices-touchpad": "touchpad",
    "wi-fi": "wifi", "network-wifi": "wifi", "network-wifisettings": "known-networks", "network-ethernet": "ethernet", "network-vpn": "vpn",
    "network-mobilehotspot": "hotspot", "network-proxy": "proxy", "network-airplanemode": "airplane", "network-cellular": "cellular", "datausage": "data-usage", "network-status-reset": "network-reset", "network-advancedsettings": "network-status",
    "nightlight": "night-light", "apps-volume": "volume-mixer", "powersleep": "power", "batterysaver": "power", "storagesense": "storage",
    "quiethours": "focus", "remotedesktop": "remote-desktop", "emailandaccounts": "email-accounts", "windowsdefender": "device-security", "disksandvolumes": "disks", "personalization-background": "background", "personalization-colors": "colors", "personalization-start": "start", "personalization-themes": "themes", "otherusers": "other-users",
    "colours": "colors", "appsfeatures": "installed-apps", "defaultapps": "default-apps", "startupapps": "startup", "startup-apps": "startup",
    "yourinfo": "your-info", "signinoptions": "sign-in", "dateandtime": "time", "date": "time", "regionlanguage": "language", "keyboard": "typing",
    "region": "language", "easeofaccess": "accessibility", "easeofaccess-display": "text-size", "easeofaccess-magnifier": "magnifier",
    "easeofaccess-visualeffects": "visual-effects", "easeofaccess-highcontrast": "contrast", "easeofaccess-narrator": "narrator", "easeofaccess-keyboard": "a11y-keyboard",
    "privacy-location": "location", "privacy-webcam": "camera", "privacy-microphone": "microphone", "windowsupdate": "update", "windowsupdate-history": "update-history",
    "updates": "update", "lock-screen": "lockscreen", "lock": "screen-lock", "multi-tasking": "multitasking", "volume": "sound",
}

# What the search knows beside the pages: page, title of the row, more words for it.
ITEMS = [
    ("display", "Brightness", "screen dim backlight"),
    ("display", "Night light", "blue light warm evening"),
    ("display", "Scale", "size zoom bigger dpi text apps"),
    ("display", "Display resolution", "pixels screen size"),
    ("display", "Display orientation", "rotate portrait landscape"),
    ("display", "Refresh rate", "hertz hz frequency"),
    ("display", "Multiple displays", "monitor second screen extend duplicate projector main"),
    ("night-light", "Strength", "warm color temperature night"),
    ("night-light", "Schedule night light", "sunset sunrise hours"),
    ("sound", "Choose where to play sound", "output speaker headphones hdmi"),
    ("sound", "Volume", "loud output"),
    ("sound", "Choose a device for speaking or recording", "input microphone"),
    ("sound", "Input volume", "microphone gain"),
    ("sound", "Volume mixer", "per app volume"),
    ("sound", "Alert sounds", "system beep"),
    ("notifications", "Notifications", "banners alerts apps"),
    ("notifications", "Do not disturb", "quiet focus silence"),
    ("update", "Windows 11 Desktop version", "update taskbar new version release github automatic"),
    ("power", "Power mode", "performance balanced battery saver efficiency"),
    ("power", "Screen, sleep & lid", "timeout turn off suspend close lid power button"),
    ("power", "Battery percentage", "charge remaining"),
    ("power", "Energy saver", "battery saver low"),
    ("storage", "Temporary files", "clean up free space cache trash"),
    ("storage", "Installed apps", "size disk space"),
    ("storage", "Clean up automatically", "storage sense old files"),
    ("multitasking", "Snap windows", "tile side by side layouts"),
    ("multitasking", "Alt + Tab", "switch windows"),
    ("multitasking", "Title bar window shake", "aero shake minimize other windows"),
    ("multitasking", "Windows keyboard shortcuts", "hotkeys super win key"),
    ("multitasking", "Desktops", "virtual workspaces"),
    ("about", "Device specifications", "processor ram memory graphics serial"),
    ("about", "Rename this PC", "computer name hostname"),
    ("devices", "Bluetooth", "pair headphones wireless"),
    ("mouse", "Primary mouse button", "left right handed"),
    ("mouse", "Mouse pointer speed", "sensitivity"),
    ("mouse", "Scrolling direction", "natural wheel"),
    ("touchpad", "Taps", "tap to click"),
    ("touchpad", "Touchpad", "disable enable laptop"),
    ("network", "Wi-Fi", "wireless internet wlan"),
    ("network", "Airplane mode", "radio off flight"),
    ("network", "Mobile hotspot", "share internet tether"),
    ("network", "VPN", "virtual private network"),
    ("network", "Proxy", "server port"),
    ("wifi", "Show available networks", "connect join wifi wireless internet"),
    ("wifi", "Share this network with a QR code", "wifi password phone scan"),
    ("wifi", "Hidden network", "ssid not shown connect"),
    ("wifi", "Manage known networks", "forget wifi password saved"),
    ("known-networks", "Add a new network", "wifi ssid by hand"),
    ("wifi-properties", "View Wi-Fi security key", "password share qr code show"),
    ("wifi-properties", "Random hardware addresses", "mac address privacy track"),
    ("wifi-properties", "Metered connection", "data limit save"),
    ("wifi-properties", "IP assignment", "static ip address dhcp manual gateway ipv4 ipv6 subnet"),
    ("wifi-properties", "DNS server assignment", "name server dns over tls encrypted resolver"),
    ("wifi-properties", "Priority", "prefer network order"),
    ("wifi-properties", "Network band", "2.4 5 ghz frequency"),
    ("wifi-properties", "Routes", "static route gateway"),
    ("wifi-properties", "IPv6", "disable turn off"),
    ("wifi-properties", "Largest packet (MTU)", "size jumbo"),
    ("ethernet", "Network profiles", "wired connection add static"),
    ("ethernet", "Authentication settings", "802.1x wired sign in certificate"),
    ("vpn", "VPN connections", "add import openvpn wireguard ovpn l2tp pptp ikev2"),
    ("hotspot", "Properties", "hotspot name password band"),
    ("proxy", "Use setup script", "pac automatic configuration"),
    ("proxy", "Use a proxy server", "http https socks port"),
    ("network-status", "Data usage", "traffic bytes sent received"),
    ("network-status", "Hardware and connection properties", "ip address mac address gateway driver firmware"),
    ("network-status", "Network reset", "repair forget everything factory"),
    ("network-status", "Virtual adapters", "docker bridge tunnel"),
    ("network-status", "Check the internet connection", "connectivity captive portal"),
    ("background", "Personalize your background", "wallpaper picture solid color desktop"),
    ("background", "Choose a fit for your desktop image", "fill stretch center tile span"),
    ("colors", "Choose your mode", "dark light theme"),
    ("colors", "Transparency effects", "acrylic mica blur translucent glass see through"),
    ("colors", "Accent color", "blue orange app color"),
    ("lockscreen", "Notifications on the lock screen", "privacy"),
    ("taskbar", "Taskbar alignment", "center left start"),
    ("taskbar", "Search", "taskbar item button"),
    ("taskbar", "Task view", "taskbar item button"),
    ("your-info", "Choose a picture", "account avatar photo"),
    ("your-info", "Account name", "user full name"),
    ("sign-in", "Password", "change login"),
    ("themes", "Saved themes", "own look save"),
    ("themes", "Icon theme", "icons folder look"),
    ("themes", "Desktop icon settings", "recycle bin this pc computer user files network control panel show hide"),
    ("themes", "Mouse cursor theme", "pointer arrow look"),
    ("start", "Show recently opened files", "recommended history documents"),
    ("start", "Show most used apps", "frequent recommended"),
    ("start", "Open Start with the Windows key", "super key button"),
    ("start", "Pinned apps", "start menu pin unpin"),
    ("start", "Reset pinned apps", "start menu default"),
    ("fonts", "Fonts used by the desktop", "interface monospace document typeface"),
    ("printers", "Add a printer or scanner", "install network usb scan"),
    ("sign-in", "Sign in automatically", "login without password"),
    ("sign-in", "Require sign-in after being away", "lock screen timeout"),
    ("sign-in", "Lock when this PC goes to sleep", "suspend lock"),
    ("shortcuts", "Add your own shortcut", "custom hotkey key binding command"),
    ("shortcuts", "Reset all shortcuts", "default keys hotkeys"),
    ("other-users", "Add account", "family new user administrator"),
    ("time", "Time zone", "clock region"),
    ("time", "Set time automatically", "ntp internet clock sync"),
    ("time", "24-hour clock", "am pm format"),
    ("language", "System language", "display language locale"),
    ("language", "Regional format", "date currency number"),
    ("typing", "Keyboards", "layout input language add"),
    ("typing", "Repeat keys", "delay rate"),
    ("text-size", "Text size", "bigger font large"),
    ("visual-effects", "Animation effects", "motion reduce"),
    ("visual-effects", "Always show scrollbars", "scroll"),
    ("pointer", "Size", "cursor big mouse pointer"),
    ("magnifier", "Magnifier", "zoom screen"),
    ("contrast", "High contrast", "theme colors"),
    ("narrator", "Screen reader", "narrator orca speak blind"),
    ("a11y-audio", "Flash the screen for alerts", "visual alerts deaf"),
    ("a11y-keyboard", "Sticky keys", "modifier shift ctrl one at a time"),
    ("a11y-keyboard", "Filter keys", "slow bounce repeated"),
    ("a11y-keyboard", "On-screen keyboard", "touch keyboard"),
    ("a11y-mouse", "Mouse keys", "numeric keypad pointer"),
    ("location", "Location services", "gps where"),
    ("camera", "Camera access", "webcam"),
    ("microphone", "Microphone access", "recording mic"),
    ("file-history", "Recent files", "history privacy clear"),
    ("file-history", "Delete old trash automatically", "recycle bin"),
    ("screen-lock", "Lock automatically", "password timeout"),
]

# More words for whole pages.
WORDS = {"printers": "print printer scanner default queue", "themes": "theme icons cursor sounds look", "start": "pinned apps groups category list recommended", "fonts": "font typeface install", "shortcuts": "hotkeys keys key combination custom", "other-users": "family add account user", "installed-apps": "uninstall remove program", "default-apps": "browser mail music video photo", "startup": "apps autostart sign in login", "update": "check for updates upgrade software apt",
         "update-history": "installed packages", "about": "version specifications", "devices": "add device pair", "sign-in": "password login"}
# Where the row is called something else than what people look for.
ROWS = {"Share this network with a QR code": "Show available networks", "Screen, sleep & lid": "Screen, sleep & lid timeouts", "Rename this PC": "Device specifications", "Choose a picture": "Choose a file",
        "24-hour clock": "Time format", "Keyboards": "Installed keyboards", "Flash the screen for alerts": "Flash the screen during audio notifications"}


def resolve(name):
    """A page id from what was asked for, or None."""
    name = (name or "").strip().casefold()
    for prefix in ("ms-settings:", "win11-settings:"):
        if name.startswith(prefix):
            name = name[len(prefix):].strip("/")
    name = OTHER.get(name, name)
    return name if name in PAGES else None


called = {}         # pages that show one of several things carry its name while they do


def title(page):
    return called.get(page) or PAGES[page][0]


def parents(page):
    """From the outermost down to the page itself."""
    out = [page]
    while PAGES[out[0]][1]:
        out.insert(0, PAGES[out[0]][1])
    return out


def entries_json():
    """All that can be found: [page, title, other words to find it by, where it is]."""
    import json

    def where(page, row=False):
        way = [title(p) for p in parents(page) if p != page] + ([title(page)] if row else [])
        return " › ".join(way) or "Settings"
    pages = [[p, title(p), WORDS.get(p, ""), where(p)] for p in PAGES]
    names = {t.casefold() for _, t, _, _ in pages}
    return json.dumps(pages + [[p, t, more, where(p, True)] for p, t, more in ITEMS if t.casefold() not in names])


def search(text, most=8):
    """Best matches first: (page, row title or None, shown title)."""
    words = text.casefold().split()
    if not words:
        return []
    found = {}
    entries = [(p, None, PAGES[p][0], WORDS.get(p, "")) for p in PAGES] + [(p, t, t, more) for p, t, more in ITEMS]
    for page, row, shown, more in entries:
        name = shown.casefold()
        hay = f"{name} {more} {' '.join(title(x) for x in parents(page)).casefold()}"
        parts = hay.split()
        if not all(any(x.startswith(w) for x in parts) or (len(w) > 3 and w in hay) for w in words):
            continue
        score = (0 if name.startswith(text.casefold().strip()) else 1 if all(any(x.startswith(w) for x in name.split()) for w in words) else 2,
                 0 if row is None else 1, len(name))
        key = (shown.casefold(), page if row else None)
        if row and (shown.casefold(), None) in found:
            continue            # the page with this very name says it all
        if key not in found or score < found[key][0]:
            found[key] = (score, (page, ROWS.get(row, row), shown))
    return [x for _, x in sorted(found.values(), key=lambda f: f[0])][:most]
