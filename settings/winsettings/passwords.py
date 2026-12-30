"""Changing your own password with the system's `passwd` program, over a pseudo terminal as GNOME's settings do.

The passwords are only written to that program: not to arguments, files or logs. No Qt in here.
"""
import fcntl
import os
import pty
import re
import select
import signal
import subprocess
import termios
import time

from . import system

# What passwd and PAM ask for, with LC_ALL=C.
PRESENT = re.compile(r"(\(current\)[^\n:]*password|current( [a-z]+)? password|old password)\s*:\s*$", re.I)
AGAIN = re.compile(r"(retype|re-?enter|repeat|confirm)[^\n:]*password\s*:\s*$", re.I)
NEW = re.compile(r"(new|enter)[^\n:]*password\s*:\s*$", re.I)
ANY = re.compile(r"password\s*:\s*$", re.I)
RULE = re.compile(r"BAD PASSWORD:\s*(.+)|(You must choose a longer password.*|Bad: new and old password are too similar.*|Bad: new password.*|"
                  r"You must wait longer.*|You may not (view or )?modify.*|Password has been already used.*)", re.I)
DONE = re.compile(r"(updated|changed) successfully|successfully (updated|changed)|all authentication tokens updated", re.I)


class Refused(system.Failed):
    """reason: present (the present password is wrong), rule (the system does not take the new one) or other."""

    def __init__(self, text, reason="other"):
        super().__init__(text)
        self.reason = reason


def _terminal():
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)


def change(present, new, command=None, timeout=40):
    """Blocks until passwd is done. Raises Refused."""
    if command is None:
        if system.DRY:
            system.log.append(["passwd"])
            return
        program = system.tool("passwd")
        if not program:
            raise Refused("The program that changes passwords was not found.")
        command = [program]
    for text in (present, new):
        if "\n" in text or "\r" in text:
            raise Refused("A password cannot have more than one line.")
    main, side = pty.openpty()
    try:
        p = subprocess.Popen(command, stdin=side, stdout=side, stderr=side, start_new_session=True, preexec_fn=_terminal,
                             env={**os.environ, "LC_ALL": "C", "LANG": "C", "LANGUAGE": "C"})
    except OSError as e:
        os.close(main)
        raise Refused(str(e))
    finally:
        os.close(side)
    try:
        _talk(p, main, present, new, time.monotonic() + timeout)
    finally:
        if p.poll() is None:
            try:
                os.killpg(p.pid, signal.SIGKILL)        # its own group, so nothing else is touched
            except OSError:
                pass
        p.wait()
        os.close(main)


def _talk(p, main, present, new, end):
    said, line, asked, rule = "", "", set(), ""
    while True:
        if time.monotonic() > end:
            raise Refused("The system did not answer in time. The password may not have been changed.")
        ready = select.select([main], [], [], 0.1)[0]
        data = b""
        if ready:
            try:
                data = os.read(main, 1024)
            except OSError:
                data = b""          # the program closed the terminal
        if data:
            text = data.decode("utf-8", "replace").replace("\r", "")
            said += text
            line = (line + text).rsplit("\n", 1)[-1]
            found = RULE.search(said)
            if found:
                rule = (found.group(1) or found.group(2)).strip()
            if PRESENT.search(line) or (ANY.search(line) and not NEW.search(line) and not AGAIN.search(line) and "present" not in asked):
                if "present" in asked:
                    raise Refused("The present password is not correct.", "present")
                key, answer = "present", present
            elif AGAIN.search(line):
                key, answer = "again", new
            elif NEW.search(line):
                if "new" in asked:          # asked a second time: it was not taken
                    raise Refused(_rule(rule), "rule")
                key, answer = "new", new
            else:
                continue
            asked.add(key)
            os.write(main, answer.encode() + b"\n")
            line = ""
        elif p.poll() is not None:
            break
    if p.returncode == 0 or DONE.search(said):
        return
    if "new" not in asked and "present" in asked and not rule:
        raise Refused("The present password is not correct.", "present")
    if rule:
        raise Refused(_rule(rule), "rule")
    last = [x for x in said.splitlines() if x.strip()]
    raise Refused(last[-1].removeprefix("passwd: ") if last else "The password was not changed.")


def _rule(text):
    if not text:
        return "The system did not accept the new password."
    return "The system did not accept the new password: " + text.rstrip(".") + "."
