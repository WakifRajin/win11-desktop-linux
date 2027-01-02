#!/usr/bin/python3
"""Installing over an older installation, and the step of an update that runs as root. Everything is made up in a
temporary folder: the commands that would change this computer are stand-ins, and apt is never run."""
import contextlib
import hashlib
import io
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
APPS = (("file-explorer", "win11-file-explorer", "file-explorer"), ("task-manager", "win11-task-manager", "task-manager"),
        ("settings", "win11-settings", "settings"), ("desktop", "win11-desktop", "win11-desktop"))


def script(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/bash\n" + text + "\n")
    path.chmod(0o755)


class Temporary(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)


class Script(Temporary):
    """install.sh, in a copy of the project whose switches only write down what they were asked."""

    def setUp(self):
        super().setUp()
        self.project, self.home, self.stubs = self.tmp / "project", self.tmp / "home", self.tmp / "stubs"
        self.home.mkdir()
        (self.project / "taskbar/extension/schemas").mkdir(parents=True)
        (self.project / "taskbar/extension/schemas/gschemas.compiled").touch()
        shutil.copytree(ROOT / "lockscreen", self.project / "lockscreen")
        (self.project / "LICENSE").touch()
        shutil.copy(ROOT / "install.sh", self.project)
        for folder, name, command in APPS:
            script(self.project / folder / command, 'echo "$@" >> "$HOME/asked"' if folder == "desktop" else "")
            (self.project / folder / "icon.svg").touch()
            (self.project / folder / f"{name}.desktop").write_text(f"Exec={name}\n")
        for name in ("service", "timer"):
            (self.project / f"desktop/win11-desktop-update.{name}").touch()
        script(self.project / "taskbar/win11-taskbar", "")
        for name in ("gnome-shell", "glib-compile-schemas", "update-desktop-database", "gtk-update-icon-cache"):
            script(self.stubs / name, "")

    def install(self, *options):
        env = {"HOME": str(self.home), "PATH": f"{self.stubs}:/usr/bin:/bin", "XDG_DATA_HOME": str(self.home / "data"),
               "XDG_CONFIG_HOME": str(self.home / "config")}
        subprocess.run([self.project / "install.sh", *options], env=env, check=True, capture_output=True)
        asked = self.home / "asked"
        return asked.read_text().split() if asked.exists() else []

    def test_only_a_first_installation_switches_on(self):
        self.assertEqual(self.install(), ["on"])
        self.assertEqual(self.install(), ["on"])        # not a second time

    def test_after_off_it_stays_off(self):
        self.assertEqual(self.install("--off"), [])
        self.assertEqual(self.install(), [])

    def test_a_first_installation_that_did_not_finish(self):
        self.install("--off")
        (self.home / ".local/bin/win11-taskbar").unlink()
        self.assertEqual(self.install(), ["on"])


class Package(Temporary):
    """The installer on a system with apt, with stand-ins for everything it could change something with."""

    def run_installer(self, status):
        stubs, tmp = self.tmp / "stubs", self.tmp
        stubs.mkdir(exist_ok=True)
        for tool in ("bash", "id", "readlink", "sha256sum", "tar", "gzip", "tail", "mktemp", "rm", "chmod"):
            if not (stubs / tool).exists():
                (stubs / tool).symlink_to(shutil.which(tool))
        script(stubs / "apt-get", "")
        script(stubs / "sudo", "")                  # the install is not run at all
        script(stubs / "gnome-shell", "")
        script(stubs / "win11-desktop", f'echo "$@" >> "{tmp}/asked"')
        script(stubs / "dpkg-query", f'[[ -n "{status}" ]] && echo -n "{status}"')
        (tmp / "content/package").mkdir(parents=True, exist_ok=True)
        subprocess.run(["tar", "-czf", tmp / "all.tar.gz", "-C", tmp / "content", "package"], check=True)
        body = (tmp / "all.tar.gz").read_bytes()
        head = (ROOT / "packaging/installer-head.sh").read_text()
        for mark, value in (("@VERSION@", "9.0"), ("@LINES@", str(head.count("\n"))), ("@SUM@", hashlib.sha256(body).hexdigest())):
            head = head.replace(mark, value)
        (tmp / "run").write_bytes(head.encode() + body)
        (tmp / "asked").unlink(missing_ok=True)
        env = {"HOME": str(tmp / "home"), "PATH": str(stubs), "XDG_CURRENT_DESKTOP": "GNOME", "TMPDIR": str(tmp)}
        done = subprocess.run([stubs / "bash", tmp / "run", "--yes"], env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return (tmp / "asked").exists()

    @unittest.skipUnless(os.path.getsize("/var/lib/dpkg/status") if os.path.exists("/var/lib/dpkg/status") else 0, "no dpkg")
    def test_only_a_first_installation_switches_on(self):
        for status, on in (("", True), ("deinstall ok config-files", True), ("install ok installed", False), ("hold ok installed", False)):
            self.assertEqual(self.run_installer(status), on, status)


class Helper(Temporary):
    """desktop/install-update, with a shell script in the place of apt-get."""

    def sign(self, who, *files):
        """A key made for this test only. Signs the files, and returns the public half."""
        home = self.tmp / who
        home.mkdir(mode=0o700)
        gpg = ["gpg", "--homedir", str(home), "--batch", "--quiet", "--passphrase", ""]
        self.addCleanup(subprocess.run, ["gpgconf", "--homedir", str(home), "--kill", "all"], check=False)
        for _ in range(5):      # its agent is not always up in time
            made = subprocess.run([*gpg, "--quick-gen-key", who, "ed25519", "sign", "never"], check=False, capture_output=True, text=True)
            if not made.returncode:
                break
            time.sleep(1)
        self.assertEqual(made.returncode, 0, made.stderr)
        for f in files:
            subprocess.run([*gpg, "--yes", "--output", f"{f}.sig", "--detach-sign", str(f)], check=True, capture_output=True)
        key = self.tmp / f"{who}.gpg"
        subprocess.run([*gpg, "--output", str(key), "--export"], check=True, capture_output=True)
        return str(key)

    def run_helper(self, apt, spoil=lambda package: None):
        helper = types.ModuleType("install_update")
        helper.__file__ = str(ROOT / "desktop/install-update")
        source = (ROOT / "desktop/install-update").read_text().replace("sys.exit(main(sys.argv[1:]))", "")
        exec(compile(source, "install-update", "exec"), helper.__dict__)
        helper.LOG = str(self.tmp / "log")
        package = self.tmp / "new.deb"
        package.write_bytes(b"a package")
        helper.KEY = self.sign("owner", package)
        spoil(package)
        real, make = subprocess.run, tempfile.mkdtemp

        def run(args, **more):
            if args[0] == "gpgv":
                return real(args, **more)
            if args[0] == "apt-get":
                return real(["/bin/bash", "-c", apt], **more)
            return subprocess.CompletedProcess(args, 0)     # dpkg --compare-versions: it is newer
        for sig in (signal.SIGPIPE, signal.SIGHUP):
            self.addCleanup(signal.signal, sig, signal.getsignal(sig))
        heard = io.StringIO()
        with mock.patch.object(helper, "ask", lambda *a: helper.NAME if a[-1] == "Package" else "1"), \
                mock.patch.object(helper.os, "geteuid", lambda: 0), mock.patch.object(helper.subprocess, "run", run), \
                mock.patch.object(helper.tempfile, "mkdtemp", lambda **_: make(dir=self.tmp)), \
                contextlib.redirect_stderr(heard):
            code = helper.main([str(package), f"{package}.sig"])
        return code, heard.getvalue(), (self.tmp / "log").read_text()

    def test_apt_writes_to_the_log_and_ignores_the_logout(self):
        code, heard, log = self.run_helper("echo working; grep SigIgn /proc/$$/status; echo warned >&2")
        self.assertEqual((code, heard), (0, ""))
        self.assertIn("working", log)
        self.assertIn("warned", log)
        ignored = int(log.split("SigIgn:")[1].split()[0], 16)
        for sig in (signal.SIGPIPE, signal.SIGHUP):
            self.assertTrue(ignored & 1 << (sig - 1), sig.name)

    def test_the_error_reaches_the_user(self):
        code, heard, _ = self.run_helper("echo 'E: no room'; echo more; exit 100")
        self.assertEqual((code, heard), (4, "E: no room\n"))

    def test_only_what_the_project_signed(self):
        spoils = {"changed": lambda p: p.write_bytes(b"b package"),
                  "signed by someone else": lambda p: self.sign("stranger", p),
                  "no signature": lambda p: Path(f"{p}.sig").write_bytes(b""),
                  "its own key sent along": lambda p: Path(f"{p}.sig").write_bytes(Path(self.sign("other", p)).read_bytes())}
        for name, spoil in spoils.items():
            with self.subTest(name), self.assertRaises(SystemExit) as stopped:
                shutil.rmtree(self.tmp / "owner", ignore_errors=True)
                (self.tmp / "owner.gpg").unlink(missing_ok=True)
                self.run_helper("echo installed", spoil)
            self.assertEqual(stopped.exception.code, 3, name)
            self.assertFalse((self.tmp / "log").exists(), name)     # apt was not started

    def test_the_key_is_the_one_of_the_project(self):
        shown = subprocess.run(["gpg", "--show-keys", "--with-colons", str(ROOT / "desktop/release.gpg")], capture_output=True, text=True, check=True).stdout
        self.assertEqual([line.split(":")[9] for line in shown.splitlines() if line.startswith("fpr")], ["AAAB2DEF859F3E9BE0A4DE6C5F728C5A43CFA74D"])


if __name__ == "__main__":
    unittest.main()
