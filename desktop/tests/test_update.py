#!/usr/bin/python3
"""Updating, against a small web server and a git repository of its own. Nothing on this computer is changed."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

HOME = Path(tempfile.mkdtemp())
for name, folder in (("HOME", ""), ("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache"), ("XDG_DATA_HOME", "data")):
    os.environ[name] = str(HOME / folder)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
FILES, HITS = {}, []


class Server(BaseHTTPRequestHandler):
    def do_GET(self):
        HITS.append((self.path, dict(self.headers)))
        body = FILES.get(self.path)
        self.send_response(200 if body is not None else 404)
        self.send_header("Content-Length", str(len(body or b"")))
        self.end_headers()
        self.wfile.write(body or b"")

    def log_message(self, *_):
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=server.serve_forever, daemon=True).start()
WEB = f"http://127.0.0.1:{server.server_port}"
os.environ.update(WIN11_UPDATE_API=WEB + "/latest", WIN11_UPDATE_FILES=WEB + "/", WIN11_UPDATE_GIT=str(HOME / "origin"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from win11desktop import parts, update  # noqa: E402


def release(version, body=b"a package", **more):
    name = f"win11-desktop_{version}_all.deb"
    FILES["/" + name] = body
    asset = {"name": name, "size": len(body), "digest": "sha256:" + hashlib.sha256(body).hexdigest(), "browser_download_url": f"{WEB}/{name}"}
    asset.update(more)
    sig = f"signature of {version}".encode()
    FILES[f"/{name}.sig"] = sig
    signature = {"name": name + ".sig", "size": len(sig), "digest": "sha256:" + hashlib.sha256(sig).hexdigest(), "browser_download_url": f"{WEB}/{name}.sig"}
    FILES["/latest"] = json.dumps({"tag_name": "v" + version, "body": "## New\n- Things", "assets": [asset, signature]}).encode()


class Looking(unittest.TestCase):
    def setUp(self):
        update.NOTES.unlink(missing_ok=True)
        self.enterContext(mock.patch.object(update, "version", lambda: "1.9.0"))
        self.kind = "package"
        self.enterContext(mock.patch.object(update, "kind", lambda: self.kind))
        HITS.clear()

    def test_compares_as_numbers(self):
        for a, b, more in (("1.10.0", "1.9", True), ("1.9.0", "1.9", False), ("1.9", "1.10", False), ("2", "1.9.9", True), ("1.9.0; rm", "1", False), ("", "1", False)):
            self.assertEqual(update.newer(a, b), more, (a, b))

    def test_finds_a_newer_one_only(self):
        release("1.10.0")
        self.assertEqual(update.look()["version"], "1.10.0")
        self.assertEqual(update.offered()["version"], "1.10.0")
        release("1.9.0")
        self.assertIsNone(update.look())
        self.assertIsNone(update.offered())

    def test_sends_nothing_about_the_user(self):
        release("1.10.0")
        update.look()
        self.assertEqual(HITS[0][1]["User-Agent"], "win11-desktop")
        self.assertLessEqual(set(HITS[0][1]), {"User-Agent", "Accept", "Accept-Encoding", "Host", "Connection"})

    def test_strange_answers(self):
        for text in (b"", b"[]", b"{}", b'{"tag_name": "../../x"}', b'{"tag_name": "v2.0.0", "prerelease": true}', b"<html>", b'{"tag_name": 5}'):
            FILES["/latest"] = text
            with self.assertRaises(update.Trouble, msg=text):
                update.look()
        del FILES["/latest"]
        with self.assertRaises(update.Trouble):
            update.look()

    def test_only_a_package_from_the_project(self):
        for bad in ({"browser_download_url": "https://example.com/x.deb"}, {"digest": None}, {"digest": "md5:1"}, {"size": 10 ** 12}):
            release("1.10.0", **bad)
            new = update.look()
            self.assertNotIn("url", new)
            with self.assertRaises(update.Trouble):
                update.download(new)

    def test_download(self):
        body = os.urandom(300000)
        release("1.10.0", body)
        seen = []
        path = update.download(update.look(), seen.append)
        self.assertEqual(path.read_bytes(), body)
        self.assertEqual(seen[-1], 1)
        self.assertEqual(update.signature_of(path).read_bytes(), b"signature of 1.10.0")
        latest = FILES["/latest"]
        FILES["/latest"] = latest.replace(b".deb.sig", b".deb.txt")
        with self.assertRaisesRegex(update.Trouble, "no package"):
            update.download(update.look())          # a release that is not signed
        FILES["/latest"] = latest
        update.look()
        del FILES["/win11-desktop_1.10.0_all.deb.sig"]
        with self.assertRaises(update.Trouble):
            update.download(update.offered())
        self.assertEqual(list(update.FOLDER.iterdir()), [])
        for wrong in (body[:-1], body + b"x", body[:-1] + bytes([body[-1] ^ 1])):
            FILES["/win11-desktop_1.10.0_all.deb"] = wrong
            with self.assertRaises(update.Trouble):
                update.download(update.offered())
            self.assertEqual(list(update.FOLDER.iterdir()), [])
        with self.assertRaises(update.Trouble) as stopped:
            update.download(update.offered(), stopped=lambda: True)
        self.assertEqual(str(stopped.exception), "")

    def test_the_copy_of_the_installer(self):
        """It takes the installer from the release and runs it, as long as it is the right file."""
        self.kind = "bundle"
        release("1.10.0")
        with self.assertRaises(update.Trouble):
            update.download(update.look())          # a release without an installer
        mark = HOME / "ran"
        body = f'#!/bin/bash\n[[ "$*" == --update ]] && echo yes > "{mark}"\n'.encode()
        latest = json.loads(FILES["/latest"])
        latest["assets"].append({"name": update.INSTALLER, "size": len(body), "digest": "sha256:" + hashlib.sha256(body).hexdigest(),
                                 "browser_download_url": f"{WEB}/{update.INSTALLER}"})
        FILES["/latest"], FILES["/" + update.INSTALLER] = json.dumps(latest).encode(), body
        path = update.download(update.look())
        update.install_bundle(path)
        self.assertEqual(mark.read_text(), "yes\n")
        self.assertFalse(path.exists())
        FILES["/" + update.INSTALLER] = body[:-2] + b"x\n"
        with self.assertRaises(update.Trouble):
            update.download(update.offered())
        path = update.FOLDER / "win11-desktop_1.run"
        path.write_text("echo no space >&2; exit 1")
        with self.assertRaises(update.Trouble) as failed:
            update.install_bundle(path)
        self.assertIn("no space", str(failed.exception))


class Telling(unittest.TestCase):
    def setUp(self):
        update.NOTES.unlink(missing_ok=True)
        self.told, self.opened, self.answer = [], [], None
        on = mock.Mock(is_on=lambda: True)
        for where, name, what in ((update, "version", lambda: "1.0.0"), (parts, "PARTS", (on,)), (update, "tell", self.tell),
                                  (update, "open_window", lambda *a: self.opened.append(a))):
            self.enterContext(mock.patch.object(where, name, what))
        self.on = on
        release("1.1.0")

    def tell(self, new):
        self.told.append(new["version"])
        return self.answer

    def later(self, hours):
        data = update.load()
        data["looked"] -= hours * 3600
        if data.get("told"):
            data["told"]["when"] -= hours * 3600
        update.save(**data)

    def test_once_then_the_next_day(self):
        for hours, times in ((0, 1), (6, 1), (12, 1), (8, 2)):
            self.later(hours) if hours else None
            update.background()
            self.assertEqual(len(self.told), times, hours)

    def test_later_means_three_days(self):
        self.answer = "later"
        update.background()
        for _ in range(2):
            self.later(25)
            update.background()
        self.assertEqual(len(self.told), 1)
        self.later(30)
        update.background()
        self.assertEqual(len(self.told), 2)

    def test_a_newer_one_is_told_at_once(self):
        update.background()
        release("1.2.0")
        self.later(21)
        update.background()
        self.assertEqual(self.told, ["1.1.0", "1.2.0"])

    def test_answers_open_the_window(self):
        for answer, args in (("default", ()), ("install", ("--now",))):
            self.answer = answer
            update.save(told={})
            update.background()
            self.assertEqual(self.opened.pop(), args)

    def test_quiet_when_switched_off(self):
        HITS.clear()
        update.save(automatic=False)
        update.background()
        update.save(automatic=True)
        self.on.is_on = lambda: False
        update.background()
        self.assertEqual((self.told, HITS), ([], []))

    def test_looks_once_a_day_and_survives_no_network(self):
        HITS.clear()
        update.background()
        update.background()
        self.assertEqual(len(HITS), 1)
        self.later(21)
        FILES.pop("/latest")
        self.assertEqual(update.background(), 0)


class Folder(unittest.TestCase):
    """A copy made with git, as in "Development"."""

    def git(self, where, *args):
        return subprocess.run(["git", "-C", where, "-c", "user.name=x", "-c", "user.email=x@x", *args], check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, version):
        (self.origin / "VERSION").write_text(version + "\n")
        (self.origin / "install.sh").write_text('#!/bin/sh\ncat "$(dirname "$0")/VERSION" > "$HOME/installed"; echo "$1" >> "$HOME/installed"\n')
        (self.origin / "install.sh").chmod(0o755)
        self.git(self.origin, "add", ".")
        self.git(self.origin, "commit", "-qm", version)
        self.git(self.origin, "tag", "v" + version)

    def setUp(self):
        self.origin, self.copy = HOME / "origin", HOME / "my copy"
        for f in (self.origin, self.copy):
            shutil.rmtree(f, ignore_errors=True)
        (HOME / "installed").unlink(missing_ok=True)
        update.PENDING.unlink(missing_ok=True)
        self.origin.mkdir()
        self.git(self.origin, "init", "-qb", "main")
        self.commit("1.0.0")
        subprocess.run(["git", "clone", "-q", self.origin, self.copy], check=True)
        self.commit("1.1.0")
        (self.origin / "VERSION").write_text("1.2.0-unfinished\n")
        self.git(self.origin, "commit", "-qam", "work after the release")
        self.enterContext(mock.patch.object(parts, "ROOT", self.copy))
        self.enterContext(mock.patch.object(parts, "PACKAGED", False))
        self.enterContext(mock.patch.object(parts, "HERE", self.copy / "desktop/win11desktop"))
        self.enterContext(mock.patch.object(parts, "command", lambda *_: "true"))
        release("1.1.0")

    def test_gets_the_release_and_installs_it(self):
        self.assertEqual(update.kind(), "folder")
        update.install(update.look())
        self.assertEqual(update.version(), "1.1.0")
        self.assertEqual((HOME / "installed").read_text(), "1.1.0\n--off\n")
        self.assertIsNone(update.offered())

    def test_a_failed_installation_is_offered_again(self):
        new, run = update.look(), update._run

        def fails(args, **more):
            return (1, "Missing packages.") if args[0].endswith("install.sh") else run(args, **more)
        with mock.patch.object(update, "_run", fails), self.assertRaisesRegex(update.Trouble, "installation failed"):
            update.install(new)
        self.assertEqual(update.version(), "1.1.0")
        self.assertEqual(update.offered()["version"], "1.1.0")
        update.install(update.look())
        self.assertEqual((HOME / "installed").read_text(), "1.1.0\n--off\n")
        self.assertIsNone(update.offered())

    def test_leaves_changed_files_alone(self):
        (self.copy / "VERSION").write_text("mine\n")
        with self.assertRaisesRegex(update.Trouble, "were changed"):
            update.install_folder(update.understand(json.loads(FILES["/latest"])))
        self.assertEqual((self.copy / "VERSION").read_text(), "mine\n")

    def test_leaves_own_commits_alone(self):
        (self.copy / "mine").write_text("x")
        self.git(self.copy, "add", ".")
        self.git(self.copy, "commit", "-qm", "mine")
        head = self.git(self.copy, "rev-parse", "HEAD")
        with self.assertRaisesRegex(update.Trouble, "commits of its own"):
            update.install(update.look())
        self.assertEqual(self.git(self.copy, "rev-parse", "HEAD"), head)
        self.assertFalse((HOME / "installed").exists())


class Window(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt5.QtGui import QIcon
        from PyQt5.QtWidgets import QApplication
        cls.app = QApplication(["test"])
        cls.app.setStyle("Fusion")
        from win11desktop.controls import T, app_stylesheet
        T.start(os.environ.get("LOOK", "dark"))
        cls.app.setStyleSheet(app_stylesheet())
        cls.app.setFont(T.font())
        from win11desktop.updatewindow import UpdateWindow
        cls.make = staticmethod(lambda **more: UpdateWindow(QIcon(str(Path(__file__).parents[1] / "icon.svg")), **more).open())

    def setUp(self):
        update.NOTES.unlink(missing_ok=True)
        self.enterContext(mock.patch.object(update, "version", lambda: "1.0.0"))
        self.enterContext(mock.patch.object(update, "kind", lambda: "package"))

    def until(self, what, seconds=5):
        end = time.monotonic() + seconds
        while not what() and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(.01)
        for _ in range(5):
            self.app.processEvents()
        return self.assertTrue(what())

    def shot(self, w, name):
        if os.environ.get("SHOTS"):
            w.grab().save(f"{os.environ['SHOTS']}/{name}.png")

    def test_up_to_date(self):
        release("1.0.0")
        w = self.make()
        self.until(lambda: "up to date" in w.title.text())
        self.assertFalse(w.go.isVisible())
        self.shot(w, "none")
        w.close()

    def test_no_connection(self):
        FILES.pop("/latest", None)
        w = self.make()
        self.until(lambda: w.again.isVisible())
        self.shot(w, "trouble")
        release("1.1.0")
        w.again.click()
        self.until(lambda: w.go.isVisible())
        w.close()

    def test_offer_then_install(self):
        release("1.1.0", os.urandom(400000))
        data = json.loads(FILES["/latest"])
        data["body"] = ("The taskbar can now move.\n\n## New\n- **Snap layouts** with [a link](https://github.com) and more text so that this line is long enough to wrap\n"
                        "- <img src='x'>Pictures are left out ![x](http://127.0.0.1/x.png)\n\n## Fixed\n" + "- One more thing\n" * 9 + "\n## Install (Ubuntu)\nsudo apt")
        FILES["/latest"] = json.dumps(data).encode()
        w = self.make()
        self.until(lambda: w.go.isVisible())
        self.assertNotIn("sudo", w.notes.toPlainText())
        self.shot(w, "offer")
        got, hold = [], threading.Event()

        def package(path):
            got.append(path.stat().st_size)
            hold.wait(5)
            update.version = lambda: "1.1.0"
        with mock.patch.object(update, "install_package", package), mock.patch.object(update, "_run", lambda *a: (0, "")):
            w.go.click()
            self.until(lambda: w.locked)
            self.shot(w, "installing")
            w.close()
            self.assertTrue(w.isVisible())          # not in the middle of it
            hold.set()
            self.until(lambda: w.logout.isVisible())
        self.assertEqual(got, [400000])
        self.shot(w, "done")
        w.close()

    def test_wrong_password_changes_nothing(self):
        release("1.1.0")
        w = self.make()
        self.until(lambda: w.go.isVisible())
        with mock.patch.object(update.shutil, "which", lambda n: n), mock.patch.object(update, "_run", lambda *a: (127, "Error executing command as another user: Not authorized")):
            w.go.click()
            self.until(lambda: "not installed" in w.title.text())
        self.assertIn("password", w.line.text())
        self.assertEqual(w.go.text(), "Try again")
        w.close()

    def test_closed_password_prompt_goes_back(self):
        release("1.1.0")
        w = self.make(now=True)
        with mock.patch.object(update.shutil, "which", lambda n: n), mock.patch.object(update, "_run", lambda *a: (126, "Error executing command as another user: Request dismissed")):
            self.until(lambda: w.job.isFinished() and w.go.isVisible())
        self.assertIn("is available", w.title.text())
        w.close()


if __name__ == "__main__":
    try:
        unittest.main()
    finally:
        shutil.rmtree(HOME, ignore_errors=True)
