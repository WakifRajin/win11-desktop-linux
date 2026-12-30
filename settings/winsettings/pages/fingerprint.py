"""Fingerprint sign-in, through fprintd (net.reactivated.Fprint) on the system bus."""
import glob

from gi.repository import Gio, GLib
from PyQt5.QtCore import QTimer
from PyQt5.QtGui import QFont

from .. import system
from ..controls import Bar, DropButton
from ..widgets import FluentDialog

NAME, DEVICE = "net.reactivated.Fprint", "net.reactivated.Fprint.Device"
MANAGER = ("/net/reactivated/Fprint/Manager", "net.reactivated.Fprint.Manager")
FINGERS = [("right-index-finger", "Right index finger"), ("right-thumb", "Right thumb"), ("right-middle-finger", "Right middle finger"), ("right-ring-finger", "Right ring finger"),
           ("right-little-finger", "Right little finger"), ("left-index-finger", "Left index finger"), ("left-thumb", "Left thumb"), ("left-middle-finger", "Left middle finger"),
           ("left-ring-finger", "Left ring finger"), ("left-little-finger", "Left little finger")]
HINTS = {"enroll-retry-scan": "That did not read well. Try again.", "enroll-swipe-too-short": "The swipe was too short. Try again.",
         "enroll-finger-not-centered": "Put your finger in the middle of the reader.", "enroll-remove-and-retry": "Lift your finger and try again.",
         "verify-retry-scan": "That did not read well. Try again.", "verify-swipe-too-short": "The swipe was too short. Try again.",
         "verify-finger-not-centered": "Put your finger in the middle of the reader.", "verify-remove-and-retry": "Lift your finger and try again."}
ENDED = {"enroll-failed": "The fingerprint could not be saved. Try again.", "enroll-data-full": "The reader has no room for another fingerprint.",
         "enroll-disconnected": "The fingerprint reader was disconnected.", "enroll-duplicate": "This finger is already registered.",
         "enroll-unknown-error": "Something went wrong with the reader.", "verify-disconnected": "The fingerprint reader was disconnected.",
         "verify-unknown-error": "Something went wrong with the reader."}


def readers(done):
    """done(path of the fingerprint reader or None)"""
    system.call(system.SYSTEM, NAME, *MANAGER, "GetDevices", None, lambda v, e: done(v[0][0] if v and v[0] else None))


def method(path, name, args=None, done=None, write=True):
    system.call(system.SYSTEM, NAME, path, DEVICE, name, args, done, write=write, timeout=120000)


def enrolled(path, done):
    """done([finger names]); none is an error to fprintd."""
    method(path, "ListEnrolledFingers", GLib.Variant("(s)", ("",)), lambda v, e: done(list(v[0]) if v else []), write=False)


def pam_module():
    """Without it a registered finger cannot be used to sign in."""
    return bool(glob.glob("/usr/lib*/security/pam_fprintd.so") or glob.glob("/usr/lib/*/security/pam_fprintd.so") or glob.glob("/lib/*/security/pam_fprintd.so"))


class Reading(FluentDialog):
    """Registers a finger (finger given) or checks one. The reader is let go when the window closes."""

    def __init__(self, win, path, finger=None):
        super().__init__("Fingerprint setup" if finger else "Fingerprint test", win, width=420)
        self.path, self.finger, self.kind = path, finger, "Enroll" if finger else "Verify"
        self.stage, self.stages, self.claimed, self.over, self.subscription = 0, 0, False, False, None
        self.title = self.text("Getting the reader ready", 20, QFont.DemiBold)
        self.hint = self.text("")
        self.progress = Bar(None)
        self.body.addWidget(self.progress)
        self.close_button = self.button("Cancel")
        self.finished.connect(lambda _: self.let_go())
        system.bus(system.SYSTEM, self.listen)

    def listen(self, con):
        if self.over:
            return
        if con is not None:
            self.subscription = (con, con.signal_subscribe(NAME, DEVICE, self.kind + "Status", self.path, None, Gio.DBusSignalFlags.NONE,
                                                           lambda c, sender, path, i, s, params: self.status(*params.unpack())))
        method(self.path, "Claim", GLib.Variant("(s)", ("",)), self.on_claimed)

    def on_claimed(self, _, error):
        if self.over:           # closed meanwhile: give the reader back at once
            if not error:
                method(self.path, "Release")
            return
        if error:
            self.fail(error)
            return
        self.claimed = True
        args = GLib.Variant("(s)", (self.finger or "any",))
        method(self.path, self.kind + "Start", args, self.on_started)

    def on_started(self, _, error):
        if self.over:
            return
        if error:
            self.fail(error)
            return

        def got(values, error):
            values = values or {}
            self.stages = max(0, values.get("num-enroll-stages", 0))
            how = "Swipe your finger across" if values.get("scan-type") == "swipe" else "Place your finger on"
            if not self.over:
                self.title.setText(f"{how} the fingerprint reader")
                self.hint.setText("Lift it and repeat until the bar is full." if self.finger else "")
                if self.finger and self.stages:
                    self.progress.set_value(self.stage / self.stages)
        system.get_all(system.SYSTEM, NAME, self.path, DEVICE, got)

    def status(self, result, done):
        if self.over:
            return
        if result == "enroll-stage-passed":
            self.stage += 1
            self.hint.setText("Good. Lift your finger and put it on the reader again.")
            if self.stages:
                self.progress.set_value(min(1.0, self.stage / self.stages))
        elif result == "enroll-completed":
            self.end("All set!", "Use this finger to unlock this PC.")
        elif result == "verify-match":
            self.end("Recognized", "The reader knows this finger.")
        elif result == "verify-no-match":
            self.end("Not recognized", "This finger does not match a registered one.")
        elif result in HINTS:
            self.hint.setText(HINTS[result])
        elif done or result in ENDED:
            self.end("That did not work", ENDED.get(result, "Something went wrong with the reader."))

    def end(self, title, text):
        self.title.setText(title)
        self.hint.setText(text)
        self.progress.hide()
        self.close_button.setText("Close")
        self.let_go()
        QTimer.singleShot(0, self.fit_size)

    def fail(self, error):
        if not str(error):          # the password window was closed
            self.finish(None)
            return
        words = "Another program is using the reader." if "AlreadyInUse" in str(error) or "already claimed" in str(error).lower() else str(error)
        self.end("That did not work", words)

    def let_go(self):
        """Stops reading and gives the reader back; only once."""
        if self.over:
            return
        self.over = True
        if self.subscription:
            con, number = self.subscription
            con.signal_unsubscribe(number)
        if self.claimed:
            method(self.path, self.kind + "Stop", None, lambda v, e: method(self.path, "Release"))


def choose(win, path, have):
    """Asks which finger, then registers it."""
    left = [(k, v) for k, v in FINGERS if k not in have]
    d = FluentDialog("Add a finger", win, width=400)
    d.text("Which finger are you going to use?")
    finger = DropButton(left, left[0][0])
    finger.setAccessibleName("Finger")
    d.body.addWidget(finger)
    d.button("Next", accent=True, fn=lambda: d.finish(finger.value))
    d.button("Cancel")
    chosen = d.run()
    if chosen:
        Reading(win, path, chosen).run()


def delete(path, finger, done):
    """finger None: all of them. done(error)"""
    def claimed(_, error):
        if error:
            done(error)
            return

        def removed(_, error):
            method(path, "Release", None, lambda v, e: done(error))
        if finger:
            method(path, "DeleteEnrolledFinger", GLib.Variant("(s)", (finger,)), removed)
        else:
            method(path, "DeleteEnrolledFingers2", None, removed)
    method(path, "Claim", GLib.Variant("(s)", ("",)), claimed)
