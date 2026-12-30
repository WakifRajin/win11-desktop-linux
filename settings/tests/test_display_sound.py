"""Display, Sound, the volume mixer, device properties and color profiles, with made-up screens, sound cards and colord."""
import copy
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
import wave

HOME = tempfile.mkdtemp(prefix="win11-display-sound-test-")
os.environ.update(HOME=HOME, XDG_CONFIG_HOME=HOME + "/.config", XDG_DATA_HOME=HOME + "/.local/share", XDG_CACHE_HOME=HOME + "/.cache", XDG_RUNTIME_DIR=HOME,
                  QT_QPA_PLATFORM=os.environ.get("WIN11_TEST_PLATFORM", "offscreen"), GSETTINGS_BACKEND="memory", WIN11_SETTINGS_DRY="1", LC_ALL="C.UTF-8", XDG_SESSION_TYPE="wayland")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from PyQt5.QtCore import QTimer
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from settle import settle  # noqa: E402
from winsettings import audio, catalog, displays, soundtools, system
from winsettings.app import create_app
from winsettings.controls import Row
from winsettings.pages import colorprofiles
from winsettings.system import INTERFACE, MUTTER, G
from winsettings.widgets import FluentDialog, PushButton


def pump(ms=30):
    settle(ms)


def wait(what, seconds=4):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        pump(10)
    return what()


# ------------------------------------------------------------------------- screens
def mode(w, h, rate, now=False, best=False, vrr=False):
    p = {"is-current": now, "is-preferred": best}
    if vrr:
        p["refresh-rate-mode"] = "variable"
    return (f"{w}x{h}@{rate}" + ("+vrr" if vrr else ""), w, h, rate, 1.0, [1.0, 1.25, 1.5, 2.0], p)


def screens():
    """A laptop's own display and a television with HDR, variable refresh rate and underscanning."""
    own = (("eDP-1", "ACM", "Panel", "0x00000000"), [mode(1920, 1080, 60.0, True, True)], {"is-builtin": True, "display-name": "Built-in display"})
    tv = (("HDMI-1", "TVS", "Big screen", "AB12"), [mode(3840, 2160, 120.0, True, True), mode(3840, 2160, 60.0), mode(3840, 2160, 120.0, vrr=True), mode(1920, 1080, 60.0)],
          {"is-builtin": False, "display-name": "TVS 55″", "width-mm": 1210, "height-mm": 680, "is-underscanning": False, "color-mode": 0,
           "supported-color-modes": [0, 1], "rgb-range": 1})
    logical = [(0, 0, 1.0, 0, True, [("eDP-1", "ACM", "Panel", "0x00000000")], {}), (1920, 0, 1.0, 0, False, [("HDMI-1", "TVS", "Big screen", "AB12")], {})]
    return (3, [own, tv], logical, {"layout-mode": displays.LOGICAL, "supports-changing-layout-mode": True})


XRANDR = """eDP-1 connected primary 1920x1080+0+0 (0x4a) normal (normal left inverted right x axis y axis) 344mm x 194mm
HDMI-1 connected 3840x2160+1920+0 (0x5b) normal (normal left inverted right x axis y axis) 1210mm x 680mm
DP-1 disconnected (normal left inverted right x axis y axis)
"""


# --------------------------------------------------------------------------- sound
def card(id_, name, title, bus, profiles, now, routes=(), current=()):
    listed = [{"index": i, "name": n, "description": d, "priority": pr, "available": a} for i, n, d, pr, a in profiles]
    return {"id": id_, "type": "PipeWire:Interface:Device", "info": {
        "props": {"media.class": "Audio/Device", "device.name": name, "device.description": title, "device.bus": bus, "device.api": "alsa"},
        "params": {"EnumProfile": listed, "Profile": [listed[now]], "EnumRoute": list(routes), "Route": list(current)}}}


def route(index, way, description, device, available="yes"):
    return {"index": index, "direction": way, "description": description, "devices": [device], "available": available}


def node(id_, kind, name, description, levels, device=None, profile_device=None, **more):
    props = {"media.class": kind, "node.name": name, "node.description": description, "object.serial": id_ + 1000, **more}
    if device:
        props.update({"device.id": device, "card.profile.device": profile_device})
    return {"id": id_, "type": "PipeWire:Interface:Node", "info": {"props": props, "params": {
        "Props": [{"channelVolumes": [v ** 3 for v in levels], "channelMap": ["FL", "FR"][:len(levels)], "mute": False}],
        "EnumFormat": [{"format": {"default": "S24_32LE"}, "rate": 48000, "channels": 2}], "Format": []}}}


def metadata(name, *entries):
    return {"id": 30 + len(name), "type": "PipeWire:Interface:Metadata", "props": {"metadata.name": name},
            "metadata": [{"subject": s, "key": k, "value": v} for s, k, v in entries]}


ROUTES = [route(3, "Output", "Speaker", 3), route(4, "Output", "Headphones", 3), route(6, "Input", "Digital Microphone", 5)]
DUMP = [
    card(48, "alsa_card.builtin", "Built-in Audio", "pci", [(0, "off", "Off", 0, "yes"), (1, "HiFi", "Play HiFi quality Music", 8000, "yes"), (2, "pro-audio", "Pro Audio", 1, "unknown")], 1,
         ROUTES, [{**ROUTES[0], "device": 3}, {**ROUTES[2], "device": 5}]),
    card(49, "alsa_card.hdmi", "Graphics card audio", "pci", [(0, "off", "Off", 0, "yes"), (1, "output:hdmi-stereo", "Digital Stereo (HDMI) Output", 5900, "yes")], 0),
    node(55, "Audio/Sink", "speakers", "Built-in Audio Speaker", [0.6, 0.6], 48, 3),
    node(56, "Audio/Sink", "usb", "USB Headset", [0.8, 0.4]),
    node(57, "Audio/Source", "mic", "Built-in Audio Microphone", [0.7, 0.7], 48, 5),
    node(60, "Stream/Output/Audio", "Player", "", [1.0, 1.0], **{"application.name": "Player", "media.name": "A song"}),
    metadata("default", (0, "default.audio.sink", {"name": "speakers"}), (0, "default.audio.source", {"name": "mic"}), (60, "target.object", 1056)),
    metadata("route-settings", (0, audio.SYSTEM_SOUNDS, {"volume": 1.0, "mute": False, "channelVolumes": [0.125, 0.125], "channelMap": ["FL", "FR"]})),
    metadata("sm-settings", (0, audio.MONO, False)),
]


# --------------------------------------------------------------------------- colord
def profile(title, filename, kind="display-device", **more):
    return {"Title": title, "Filename": filename, "Kind": kind, "Colorspace": "rgb", "Metadata": {}, "Created": 1700000000, "IsSystemWide": False, "HasVcgt": False, "Warnings": [], **more}


COLORD = {
    "/d/screen": {"Kind": "display", "Embedded": True, "Vendor": "ACM", "Model": "Panel", "Enabled": True, "Colorspace": "rgb", "Profiles": ["/p/own"], "Metadata": {}},
    "/d/printer": {"Kind": "printer", "Vendor": "Ink", "Model": "Jet 5", "Enabled": True, "Colorspace": "rgb", "Profiles": [], "Metadata": {}},
    "/p/own": profile("Panel", "/home/x/.local/share/icc/edid-1.icc", Metadata={"DATA_source": "edid"}),
    "/p/srgb": profile("sRGB", "/usr/share/color/icc/colord/sRGB.icc", IsSystemWide=True),
    "/p/adobe": profile("Compatible with Adobe RGB (1998)", "/usr/share/color/icc/colord/AdobeRGB1998.icc"),
    "/p/paper": profile("Glossy paper", "/usr/share/color/icc/paper.icc", "output-device"),
}
HAVE = {"wpctl", "pw-dump", "pw-cli", "pw-metadata", "pw-play", "pw-record", "xrandr", "colormgr"}
real_get_all = system.get_all


def get_all(kind, name, path, iface, done):
    if name == colorprofiles.NAME:
        QTimer.singleShot(0, lambda: done(copy.deepcopy(COLORD[path]), None))
    elif name == displays.NAME:
        QTimer.singleShot(0, lambda: done(dict(CONFIG), None))
    else:
        QTimer.singleShot(0, lambda: done({"Brightness": 40} if "Screen" in iface else {}, None))


CONFIG = {"NightLightSupported": True}
system.get_all = get_all
system.has = lambda p: p in HAVE
system.fakes.update({
    "pw-dump": lambda a: json.dumps(DUMP), "wpctl": lambda a: "", "pw-cli": lambda a: "", "pw-metadata": lambda a: "", "pw-play": lambda a: "", "xrandr": lambda a: XRANDR,
    "org.gnome.Mutter.DisplayConfig.GetCurrentState": lambda a: screens(),
    "org.gnome.Mutter.DisplayConfig.ApplyMonitorsConfig": lambda a: (),
    "org.freedesktop.ColorManager.GetDevices": lambda a: (["/d/printer", "/d/screen"],),
    "org.freedesktop.ColorManager.GetProfiles": lambda a: (["/p/srgb", "/p/adobe", "/p/paper"],),
    "org.freedesktop.ColorManager.FindProfileByFilename": lambda a: ("/p/adobe",),
})
app = create_app(["settings"])
G(INTERFACE).set("enable-animations", False)
errors, told = [], []
sys.excepthook = lambda t, v, tb: (errors.append(repr(v)), sys.__excepthook__(t, v, tb))

from winsettings.window import SettingsWindow

win = SettingsWindow("home")
win.show()
win.resize(1100, 900)


def sent(word):
    return [x for x in system.log if x and (x[0] == word or str(x[0]).endswith("." + word))]


def answer(do):
    """Acts on the next window that opens."""
    def look():
        d = next((w for w in QApplication.topLevelWidgets() if isinstance(w, FluentDialog) and w.isVisible()), None)
        if d is None:
            QTimer.singleShot(20, look)
        else:
            try:
                do(d)
            finally:
                if d.isVisible():
                    d.reject()
    QTimer.singleShot(20, look)


def press(d, text):
    next(b for b in d.findChildren(PushButton) if b.text() == text).click()


def row(page, title):
    return next(r for r in page.sheet.findChildren(Row) if r.a.text() == title)


def go(name):
    win.go(name)
    pump(20)
    return win.pages[name]


class Screens(unittest.TestCase):
    def test_nothing_reported_is_left_out_of_a_change(self):
        s = displays.State(screens())
        _, method, logical, extra = s.request(displays.PERSISTENT).unpack()
        sent_for = {m[0]: m[2] for l in logical for m in l[5]}
        self.assertEqual(sent_for, {"eDP-1": {}, "HDMI-1": {"underscanning": False, "color-mode": 0, "rgb-range": 1}})
        self.assertEqual(extra, {"layout-mode": displays.LOGICAL})
        raw = screens()
        raw[1][1][2]["is-for-lease"] = True
        self.assertEqual(displays.State(raw).request(displays.PERSISTENT).unpack()[3]["monitors-for-lease"], [("HDMI-1", "TVS", "Big screen", "AB12")])

    def test_variable_rate_and_hdr(self):
        s = displays.State(screens())
        tv = s.by_connector("HDMI-1")
        self.assertTrue(tv.can_vary() and tv.can_hdr)
        self.assertEqual([m.rate for m in tv.rates()], [120.0, 60.0], "variable modes are not listed as rates")
        s.set_variable(tv, True)
        self.assertTrue(tv.mode.id.endswith("+vrr"))
        s.set_variable(tv, False)
        self.assertEqual(tv.mode.id, "3840x2160@120.0")
        self.assertFalse(s.by_connector("eDP-1").can_vary() or s.by_connector("eDP-1").can_hdr)

    def test_reading_xrandr(self):
        self.assertEqual(displays.sizes(XRANDR), {"eDP-1": (344, 194), "HDMI-1": (1210, 680)})
        self.assertEqual((displays.inches((344, 194)), displays.inches((16, 9)), displays.connection("HDMI-1-0"), displays.connection("eDP-1")), ("15.5″", "", "HDMI", "Internal"))

    def test_page(self):
        p = go("display")
        self.assertTrue(wait(lambda: p.state))
        p._picked(p.state.by_connector("eDP-1"))
        self.assertTrue(p.hdr_row.isHidden())
        self.assertFalse(p.bright_row.isHidden())
        p._picked(p.state.by_connector("HDMI-1"))
        self.assertFalse(p.hdr_row.isHidden())
        self.change(p, p.hdr.click, "color-mode", 1)

    def change(self, p, how, key, value):
        """how() asks the desktop for this value, for the television."""
        p._picked(p.state.by_connector("HDMI-1")) if hasattr(p, "_picked") else p.choose(p.state.by_connector("HDMI-1"))
        how()
        tv = next(m for l in sent("ApplyMonitorsConfig")[-1][2][2] for m in l[5] if m[0] == "HDMI-1")
        self.assertEqual(tv[1] if key == "mode" else tv[2][key], value)
        old = p.state
        self.assertTrue(wait(lambda: p.state is not old))

    def test_advanced_page(self):
        p = go("advanced-display")
        self.assertTrue(wait(lambda: p.state))
        self.assertFalse(p.which_row.isHidden())
        p.which._pick("eDP-1")
        self.assertEqual(p.selected.connector, "eDP-1")
        self.assertTrue(all(w.isHidden() for w in p.optional() if w is not p.which_row))
        self.assertIn("only one refresh rate", p.rate_row.b.text())
        p.which._pick("HDMI-1")
        self.assertFalse(any(w.isHidden() for w in p.optional() if w is not p.privacy_row))
        facts = dict(p.facts.pairs)
        self.assertEqual((facts["Connection"], facts["Screen size"], facts["Color space"]), ("HDMI (HDMI-1)", "54.6″ (1210 × 680 mm)", "Standard dynamic range (SDR)"))
        for how, key, value in ((lambda: p.rate._pick("3840x2160@60.0"), "mode", "3840x2160@60.0"), (p.vary.click, "mode", "3840x2160@120.0+vrr"), (p.under.click, "underscanning", True),
                                (lambda: p.colors._pick(1), "color-mode", 1), (lambda: p.range._pick(3), "rgb-range", 3)):
            self.change(p, how, key, value)
        q = go("display")
        self.assertTrue(wait(lambda: q.selected))
        self.assertEqual(q.selected.connector, "HDMI-1", "the display chosen on one page is the chosen one on the other")

    def test_backlight_and_night_light(self):
        p = go("display")
        self.assertTrue(wait(lambda: p.state))
        CONFIG.update(Backlight=(9, [{"connector": "HDMI-1", "active": True, "min": 0, "max": 200, "value": 100}]), NightLightSupported=False)
        try:
            p.config.refresh()
            pump()
            p._picked(p.state.by_connector("HDMI-1"))
            self.assertEqual((p.bright.value, p.bright_row.isHidden()), (50, False))
            p.set_brightness(25)
            self.assertEqual(sent("SetBacklight")[-1][2], (9, "HDMI-1", 50))
            self.assertFalse(p.night.controls[0].isEnabled())
        finally:
            CONFIG.pop("Backlight")
            CONFIG["NightLightSupported"] = True
            p.night.controls[0].setEnabled(True)
            p.config.values.pop("Backlight", None)

    def test_fractional_scaling_keeps_other_words(self):
        if not displays.fraction_feature(False):
            self.skipTest("this desktop has no such switch")
        G(MUTTER).set("experimental-features", ["kms-modifiers"])
        p = go("display")
        self.assertTrue(wait(lambda: p.state))
        p.fraction.click()
        self.assertEqual(G(MUTTER).get("experimental-features"), ["kms-modifiers", "scale-monitor-framebuffer"])
        p.fraction.click()
        self.assertEqual(G(MUTTER).get("experimental-features"), ["kms-modifiers"])


class Sound(unittest.TestCase):
    def setUp(self):
        go("sound")
        self.assertTrue(wait(lambda: audio.A.output and win.pages["sound"].cards.drops))
        audio.A.quiet.stop()
        audio.A.read()
        pump(30)
        del system.log[:]

    def test_reading(self):
        out, _, _, _, _ = audio.understand(DUMP)
        speakers, usb = out
        self.assertEqual((speakers.channels, speakers.port, speakers.ports), ([("Left", 60), ("Right", 60)], 3, [(3, "Speaker"), (4, "Headphones")]))
        self.assertEqual((speakers.format, usb.balanced, usb.volume), ("2 channels, 24 bit, 48000 Hz", False, 80))
        cards, targets, alerts, mono = audio.read_rest(DUMP)
        self.assertEqual(([c.is_off for c in cards], targets, mono), ([False, True], {60: "1056"}, False))
        self.assertEqual(audio.read_rest([])[1:], ({}, None, None))

    def test_balance_is_kept(self):
        a = audio.A
        speakers, usb = a.node("speakers"), a.node("usb")
        a.set_volume(usb, 40)
        pump(80)
        name, _, id_, param, value = sent("pw-cli")[-1]
        self.assertEqual((id_, param), ("56", "Props"))
        self.assertEqual([round(audio.shown_volume(v)) for v in json.loads(value)["channelVolumes"]], [40, 20])
        a.set_channel(speakers, 1, 30)
        pump(80)
        _, _, id_, param, value = sent("pw-cli")[-1]
        value = json.loads(value)
        self.assertEqual((id_, param, value["index"], value["device"]), ("48", "Route", 3, 3))
        self.assertEqual([round(audio.shown_volume(v)) for v in value["props"]["channelVolumes"]], [60, 30])
        a.quiet.stop()

    def test_cards_alerts_and_mono(self):
        p = win.pages["sound"]
        p.cards.drops["alsa_card.hdmi"].chosen.emit(1)
        self.assertEqual(sent("wpctl")[-1], ["wpctl", "set-profile", "49", "1"])
        self.assertFalse(p.mono.isHidden())
        p.mono.sw.click()
        self.assertEqual(sent("wpctl")[-1], ["wpctl", "settings", "--save", audio.MONO, "true"])
        self.assertEqual(p.alert_level.value, 50)
        p.alert_level.moved.emit(100)
        call = sent("pw-metadata")[-1]
        self.assertEqual((call[1:5], json.loads(call[5])["channelVolumes"]), (["-n", "route-settings", "0", audio.SYSTEM_SOUNDS], [1.0, 1.0]))
        audio.A.quiet.stop()

    def test_alert_sound(self):
        folder = tempfile.mkdtemp(dir=HOME)
        for n, _ in soundtools.ALERT_NAMES:
            open(f"{folder}/{n}.ogg", "w").close()
        old, soundtools.ALERTS = soundtools.ALERTS, folder
        sounds = G(soundtools.SOUND)
        sounds.set("theme-name", "freedesktop")
        try:
            system.DRY = False          # the theme is written below the made-up home
            self.assertEqual(soundtools.set_alert("swing"), "")
            self.assertEqual((sounds.get("theme-name"), soundtools.alert(), soundtools.scheme()), ("__custom", "swing", "freedesktop"))
            soundtools.set_scheme("Yaru")
            self.assertEqual((soundtools.alert(), soundtools.scheme(), sounds.get("theme-name")), ("swing", "Yaru", "__custom"))
            soundtools.set_alert("")
            self.assertEqual((sounds.get("theme-name"), soundtools.alert()), ("Yaru", ""))
        finally:
            system.DRY, soundtools.ALERTS = True, old
            sounds.set("theme-name", "freedesktop")

    def test_left_then_right(self):
        path = os.path.join(HOME, "test.wav")
        soundtools.stereo_test(path)
        with wave.open(path) as w:
            self.assertEqual(w.getnchannels(), 2)
            data = soundtools.array.array("h", w.readframes(w.getnframes()))
        half = len(data) // 4 * 2
        left, right = data[0::2], data[1::2]
        self.assertTrue(any(left[:half // 4]) and not any(right[:half // 4]))
        self.assertTrue(any(right[-half // 4:]) and not any(left[-half // 4:]))
        row(win.pages["sound"], "Test your speakers").button.click()
        self.assertEqual(sent("pw-play")[-1][:3], ["pw-play", "--target", "speakers"])
        self.assertTrue(wait(lambda: not [f for f in os.listdir(HOME) if f.startswith("win11-settings-")]), "the file is removed")

    def test_meter(self):
        m = win.pages["sound"].meter
        self.assertEqual(m.node, "mic")
        m.feed(b"\x00\x40" * 100 + b"\x00")
        self.assertGreater(m.level, .8)
        go("home")
        self.assertEqual((m.node, m.level), (None, 0.0))

    def test_properties(self):
        sound = win.pages["sound"]
        next(r for r in sound.sheet.findChildren(Row) if r.a.text() == "Speaker").properties.click()
        p = win.pages["sound-device"]
        self.assertEqual((win.current, catalog.title("sound-device")), ("sound-device", "Speaker"))
        self.assertTrue(wait(lambda: p.sliders))
        self.assertFalse(p.port_row.isHidden() or p.balance.isHidden() or p.test_row.isHidden())
        self.assertTrue(p.meter_row.isHidden())
        p.port.chosen.emit(4)
        self.assertEqual(json.loads(sent("pw-cli")[-1][4]), {"index": 4, "device": 3, "save": True})
        p.profile.chosen.emit(2)
        self.assertEqual(sent("wpctl")[-1], ["wpctl", "set-profile", "48", "2"])
        asked = []
        answer(lambda d: (asked.append(d.windowTitle()), press(d, "Turn off")))
        p.disable.click()
        self.assertEqual((asked, sent("wpctl")[-1]), (["Turn off this device?"], ["wpctl", "set-profile", "48", "0"]))
        p.show_one(audio.A.node("usb"))
        self.assertTrue(p.port_row.isHidden() and p.disable_row.isHidden() and p.profile_row.isHidden())
        self.assertTrue(p.default.isEnabled())
        p.default.click()
        self.assertEqual(sent("wpctl")[-1], ["wpctl", "set-default", "56"])
        p.show_one(audio.A.node("mic"))
        self.assertTrue(p.test_row.isHidden() and not p.meter_row.isHidden())
        self.assertEqual(p.meter.node, "mic")
        p.name = "gone"
        p.sync()
        self.assertFalse(p.gone.isHidden() or p.gone_drop.isHidden())
        self.assertTrue(p.default_row.isHidden())
        go("home")
        self.assertIsNone(p.meter.node)

    def test_mixer(self):
        p = go("volume-mixer")
        self.assertTrue(wait(lambda: p.rows))
        app_row = p.rows[60]
        self.assertEqual((app_row.output.value, p.alert_level.value), ("usb", 50))
        app_row.output.chosen.emit("speakers")
        self.assertEqual(sent("pw-metadata")[-1], ["pw-metadata", "60", "target.object", "1055", "Spa:Id"])
        app_row.output.chosen.emit("")
        self.assertEqual(sent("pw-metadata")[-1], ["pw-metadata", "60", "target.object", "-1", "Spa:Id"])


class Color(unittest.TestCase):
    def test_page(self):
        p = go("color-profiles")
        self.assertTrue(wait(lambda: p.devices))
        self.assertEqual(p.chosen, "/d/screen", "displays come first")
        self.assertEqual([t for _, t in p.pick.choices], ["Display: Built-in display", "Printer: Ink Jet 5"])
        self.assertEqual(p.list.head.b.text(), "Made from what the display says about itself")
        del system.log[:]

        def add(d):
            self.assertEqual([v for v, _ in d.fields["profile"][1].choices], ["/p/adobe", "/p/srgb"])
            d.fields["profile"][1]._pick("/p/srgb")
            press(d, "Add")
        answer(add)
        p.add_button.click()
        self.assertTrue(wait(lambda: sent("MakeProfileDefault")))
        self.assertEqual([(x[0].rsplit(".")[-1], x[1], x[2]) for x in system.log],
                         [("AddProfile", "/d/screen", ("hard", "/p/srgb")), ("MakeProfileDefault", "/d/screen", ("/p/srgb",))])
        self.assertTrue(wait(lambda: p.seen))
        first = next(r for r in p.list.body.findChildren(Row) if hasattr(r, "remove"))
        first.remove.click()
        self.assertEqual(sent("RemoveProfile")[-1][2], ("/p/own",))
        p.use.click()
        self.assertEqual(sent("SetEnabled")[-1][2], (False,))
        seen = []
        answer(lambda d: (seen.extend(d.facts.pairs), press(d, "Set for all users")))
        p.details("/p/adobe")
        self.assertIn(("Made for", "Display"), seen)
        self.assertEqual(sent("InstallSystemWide")[-1][1], "/p/adobe")

    def test_add_from_file(self):
        p = go("color-profiles")
        self.assertTrue(wait(lambda: p.devices))
        good, bad = os.path.join(HOME, "my.icc"), os.path.join(HOME, "not.icc")
        with open(good, "wb") as f:
            f.write(bytes(36) + b"acsp" + bytes(90))
        with open(bad, "wb") as f:
            f.write(b"hello")
        old, win.tell = win.tell, lambda *a: told.append(a)
        try:
            p.import_file(bad)
            self.assertIn("not a color profile", told[-1][2])
            del system.log[:]
            p.import_file(good)
            self.assertTrue(wait(lambda: sent("MakeProfileDefault")))
            self.assertEqual(sent("install profile")[0][2], colorprofiles.icc_folder() + "/my.icc")
            system.DRY = False
            self.assertEqual(colorprofiles.install(good), colorprofiles.install(good))
        finally:
            system.DRY, win.tell = True, old

    def test_no_colord(self):
        p = go("color-profiles")
        key = "org.freedesktop.ColorManager.GetDevices"
        old = system.fakes[key]
        system.fakes[key] = lambda a: None
        try:
            p.load()
            pump()
            self.assertEqual(p.trouble.label.text(), colorprofiles.NO_COLORD)
            self.assertTrue(p.list.isHidden())
        finally:
            system.fakes[key] = old
            p.load()
            pump()


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    if errors:
        print("errors in the program:", errors)
    shutil.rmtree(HOME, ignore_errors=True)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0 if result.wasSuccessful() and not errors else 1)
