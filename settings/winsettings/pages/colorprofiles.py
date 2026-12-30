"""Display > Color profiles: which profile each display and printer uses, as kept by colord."""
import os
import shutil
import time

from gi.repository import GLib
from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QFileDialog

from .. import system
from ..controls import DropButton, InfoBar, Page, Switch
from ..forms import Facts, Form
from ..system import SYSTEM
from ..widgets import FlatButton, FluentDialog, PushButton, Radio

NAME, ROOT = "org.freedesktop.ColorManager", "/org/freedesktop/ColorManager"
DEVICE, PROFILE = NAME + ".Device", NAME + ".Profile"
KINDS = {"display": "Display", "printer": "Printer", "scanner": "Scanner", "camera": "Camera", "webcam": "Camera"}
CLASS = {"display": "display-device", "printer": "output-device", "scanner": "input-device", "camera": "input-device", "webcam": "input-device"}
CLASS_TEXT = {"display-device": "Display", "output-device": "Printer or other output", "input-device": "Scanner or camera", "colorspace-conversion": "Color space",
              "abstract": "Abstract", "named-color": "Named colors", "device-link": "Device link"}
NO_COLORD = "Color management is not available: its service (colord) is not installed or does not run."


def icc_folder():
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "icc")


def device_name(d):
    if d.get("Embedded") and d.get("Kind") == "display":
        return "Built-in display"
    name = " ".join(x for x in (d.get("Vendor"), d.get("Model")) if x)
    return name or d.get("Metadata", {}).get("XRANDR_name") or d.get("DeviceId", "")


def profile_title(p):
    name = os.path.basename(p.get("Filename", ""))
    if p.get("Metadata", {}).get("DATA_source") == "edid":
        return "Made from what the display says about itself"
    return p.get("Title") or name or p.get("ProfileId", "")


def fits(profile, device):
    """Whether a profile is meant for this kind of device."""
    want, have = CLASS.get(device.get("Kind")), profile.get("Kind", "")
    space = device.get("Colorspace", "")
    return have == want and (not space or space == "unknown" or profile.get("Colorspace") in (space, "", None))


def install(source):
    """Copies a profile to the user's own folder, where the desktop finds it. Gives the new path."""
    folder = icc_folder()
    name = os.path.basename(source)
    target = os.path.join(folder, name)
    with open(source, "rb") as f:
        head = f.read(40)
    if len(head) < 40 or head[36:40] != b"acsp":
        raise ValueError("This file is not a color profile.")
    if system.DRY:
        system.log.append(["install profile", source, target])
        return target
    os.makedirs(folder, exist_ok=True)
    stem, ext = os.path.splitext(name)
    n = 1
    while os.path.exists(target) and not os.path.samefile(source, target):
        with open(source, "rb") as a, open(target, "rb") as b:
            if a.read() == b.read():
                return target           # it is already there
        n += 1
        target = os.path.join(folder, f"{stem} ({n}){ext}")
    if not os.path.exists(target):
        shutil.copyfile(source, target)
    return target


class Profiles(Page):
    def build(self):
        self.devices, self.profiles, self.chosen = {}, {}, None
        self.listening, self.seen, self.round = False, None, 0
        self.trouble = self.add(InfoBar())
        self.pick = DropButton(most=360)
        self.pick.chosen.connect(self.choose)
        self.pick_row = self.row("display", "Device", "Choose the display or printer whose colors you want to set up", self.pick)
        self.use = Switch()
        self.use.clicked.connect(self.set_enabled)
        self.use_row = self.row("palette", "Use color management", "Apply the chosen profile to this device", self.use)
        self.title = self.section("Profiles for this device")
        self.list = self.expander("palette", "Profiles", "", open_=True)
        self.add_button = PushButton("Add profile")
        self.add_button.clicked.connect(self.add_profile)
        self.add_row = self.row("add", "Add a profile", "Choose one of the profiles that are installed", self.add_button)
        self.file_button = PushButton("Browse")
        self.file_button.clicked.connect(self.browse)
        self.file_row = self.row("folder", "Add from a file", "An .icc or .icm file is copied to your own color profiles", self.file_button)
        self.parts = [self.pick_row, self.use_row, self.title, self.list, self.add_row, self.file_row]
        for w in self.parts:
            w.hide()
        self.later = QTimer(self, singleShot=True, interval=200, timeout=self.load)

    def opened(self):
        if not self.listening:
            self.listening = True
            system.bus(SYSTEM, self.listen)
        self.load()

    def listen(self, con):
        if con:
            con.signal_subscribe(NAME, None, None, None, None, 0, lambda *a: self.isVisible() and self.later.start())

    # -- reading
    def load(self):
        """The devices, their profiles and all other profiles; shown once everything has answered."""
        self.round += 1
        turn = self.round

        def got_devices(value, error):
            if turn != self.round:
                return
            if error or value is None:
                self.trouble.say(NO_COLORD, "caution")
                for w in self.parts:
                    w.hide()
                return
            system.call(SYSTEM, NAME, ROOT, NAME, "GetProfiles", None, lambda v, e: got_profiles(list(value[0]), list(v[0]) if v else []))

        def got_profiles(devices, profiles):
            if turn != self.round:
                return
            found, waiting = {DEVICE: {}, PROFILE: {}}, [1]

            def one(iface, path):
                waiting[0] += 1

                def got(values, error):
                    if values:
                        found[iface][path] = values
                        for p in values.get("Profiles", []) if iface == DEVICE else []:
                            if p not in found[PROFILE] and p not in profiles:
                                profiles.append(p)
                                one(PROFILE, p)
                    finish()
                system.get_all(SYSTEM, NAME, path, iface, got)

            def finish():
                waiting[0] -= 1
                if not waiting[0] and turn == self.round:
                    self.devices = {p: found[DEVICE][p] for p in devices if p in found[DEVICE]}
                    self.profiles = found[PROFILE]
                    self.show_all()
            for path in devices:
                one(DEVICE, path)
            for path in list(profiles):
                one(PROFILE, path)
            finish()
        system.call(SYSTEM, NAME, ROOT, NAME, "GetDevices", None, got_devices)

    def show_all(self):
        order = sorted(self.devices, key=lambda p: (list(KINDS).index(self.devices[p].get("Kind")) if self.devices[p].get("Kind") in KINDS else 9,
                                                    not self.devices[p].get("Embedded"), device_name(self.devices[p])))
        self.trouble.say("" if order else "No display or printer is known to color management.")
        for w in self.parts:
            w.setVisible(bool(order))
        if not order:
            return
        if self.chosen not in self.devices:
            self.chosen = order[0]
        names = [device_name(self.devices[p]) for p in order]
        choices = []
        for i, p in enumerate(order):
            kind = KINDS.get(self.devices[p].get("Kind"), "Device")
            twice = f" {names[:i].count(names[i]) + 1}" if names.count(names[i]) > 1 else ""
            choices.append((p, f"{kind}: {names[i]}{twice}"))
        self.pick.set_choices(choices, self.chosen)
        self.show_device()

    def choose(self, path):
        self.chosen = path
        self.show_device()

    def show_device(self):
        d = self.devices[self.chosen]
        self.pick_row.set_icon("printer" if d.get("Kind") == "printer" else "camera" if d.get("Kind") in ("camera", "webcam") else "display")
        self.use.setChecked(bool(d.get("Enabled", True)))
        mine = [p for p in d.get("Profiles", []) if p in self.profiles]
        state = (self.chosen, [(p, self.profiles[p]) for p in mine])
        self.list.set_title(device_name(d))
        self.list.set_text(profile_title(self.profiles[mine[0]]) if mine else "No profile")
        if state == self.seen:          # open details stay open
            return
        self.seen = state
        self.list.clear()
        self.radios = []
        for i, path in enumerate(mine):
            p = self.profiles[path]
            details = PushButton("Details")
            details.clicked.connect(lambda _, x=path: self.details(x))
            remove = FlatButton("delete", "", "Remove this profile from the device", height=32, mono=True, pad=8)
            remove.clicked.connect(lambda _, x=path: self.device_call("RemoveProfile", x))
            row = self.list.row(profile_title(p), "Default" if i == 0 else "", [details, remove])
            mark = Radio("")
            mark.setAccessibleName(f"Use {profile_title(p)}")
            mark.setAutoExclusive(False)
            mark.setChecked(i == 0)
            mark.setFixedWidth(24)
            mark.clicked.connect(lambda _, x=path: self.make_default(x))
            row.lay.insertWidget(0, mark)
            row.lay.setContentsMargins(16, 8, 16, 8)
            row.path, row.details, row.remove, row.mark = path, details, remove, mark
            self.radios.append((path, mark))
        if not mine:
            self.list.row("No profile is set for this device", "Add one below.")

    # -- changing
    def device_call(self, method, profile, relation=None, then=None):
        args = GLib.Variant("(so)", (relation, profile)) if relation else GLib.Variant("(o)", (profile,))

        def done(_, error):
            if error:
                self.win.complain(error, "The color profile could not be changed.")
            elif then:
                then()
            self.seen = None
            self.load()
        system.call(SYSTEM, NAME, self.chosen, DEVICE, method, args, done, write=True)

    def make_default(self, path):
        for other, b in self.radios:
            b.setChecked(other == path)
        self.device_call("MakeProfileDefault", path)

    def set_enabled(self, on):
        def done(_, error):
            if error:
                self.win.complain(error, "Color management could not be changed.")
            self.load()
        system.call(SYSTEM, NAME, self.chosen, DEVICE, "SetEnabled", GLib.Variant("(b)", (on,)), done, write=True)

    def use_profile(self, path):
        """Adds a profile to the chosen device and makes it the one in use."""
        if path in self.devices[self.chosen].get("Profiles", []):
            self.device_call("MakeProfileDefault", path)
        else:
            self.device_call("AddProfile", path, "hard", lambda: self.device_call("MakeProfileDefault", path))

    def add_profile(self):
        d = self.devices[self.chosen]
        have = set(d.get("Profiles", []))
        choices = sorted(((p, profile_title(v)) for p, v in self.profiles.items() if p not in have and fits(v, d)), key=lambda c: c[1].casefold())
        if not choices:
            self.win.tell("Add a profile", "There is no other installed profile for this device.", "You can add one from a file.")
            return
        form = Form(self.win, "Add a profile", "Add", f"Profiles that fit “{device_name(d)}”.")
        form.choice("profile", "Profile", choices, choices[0][0])
        got = form.run()
        if got:
            self.use_profile(got["profile"])

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self.win, "Add a color profile", "", "Color profiles (*.icc *.icm *.ICC *.ICM);;All files (*)")
        if path:
            self.import_file(path)

    def import_file(self, source):
        try:
            target = install(source)
        except (OSError, ValueError) as e:
            self.win.tell("Add a color profile", "The file could not be added.", str(e))
            return
        device, end = self.chosen, time.monotonic() + 6

        def look():
            def found(value, error):
                if value and not error:
                    system.get_all(SYSTEM, NAME, value[0], PROFILE, lambda v, e: ready(value[0], v or {}))
                elif time.monotonic() < end:
                    QTimer.singleShot(400, look)        # the desktop needs a moment to notice the new file
                else:
                    self.win.tell("Add a color profile", "The file was copied, but color management has not taken it up yet.",
                                  "Sign out and in again; it then appears under Add profile.")
            system.call(SYSTEM, NAME, ROOT, NAME, "FindProfileByFilename", GLib.Variant("(s)", (target,)), found)

        def ready(path, values):
            self.profiles[path] = values
            if self.chosen == device:
                self.use_profile(path)
        look()

    def details(self, path):
        p = self.profiles[path]
        about = p.get("Metadata", {})
        created = p.get("Created", 0)
        pairs = [("Name", profile_title(p)), ("Made for", CLASS_TEXT.get(p.get("Kind"), p.get("Kind", ""))), ("Color space", (p.get("Colorspace") or "").upper()),
                 ("Created", time.strftime("%Y-%m-%d %H:%M", time.localtime(created)) if created > 0 else ""), ("File", p.get("Filename", "")),
                 ("Calibration curves", "Yes" if p.get("HasVcgt") else "No"), ("For all users", "Yes" if p.get("IsSystemWide") else "No"),
                 ("License", about.get("License", "")), ("Problems found", ", ".join(w.replace("-", " ") for w in p.get("Warnings", [])))]
        box = FluentDialog("Color profile", self.win, width=560)
        facts = Facts()
        facts.inside = False
        facts.layout().setContentsMargins(16, 12, 12, 14)
        facts.set_pairs([(k, v) for k, v in pairs if v])
        box.body.addWidget(facts)
        box.everyone = None
        if not p.get("IsSystemWide") and p.get("Filename"):
            box.everyone = box.button("Set for all users", "everyone")
        box.facts = facts
        box.button("Close", accent=True)
        if box.run() == "everyone":
            def done(_, error):
                if error:
                    self.win.complain(error, "The profile could not be set for all users.")
                self.load()
            system.call(SYSTEM, NAME, path, PROFILE, "InstallSystemWide", None, done, write=True)
