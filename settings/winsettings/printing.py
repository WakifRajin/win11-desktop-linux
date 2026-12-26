"""Printers and scanners through the CUPS commands and SANE. No widgets in here."""
import os
import re

from . import system

# (option names CUPS drivers use, title)
OPTIONS = ((("PageSize", "media"), "Paper size"), (("Duplex", "sides"), "Two-sided printing"), (("ColorModel", "print-color-mode", "ColorMode"), "Color"),
           (("InputSlot",), "Paper source"), (("MediaType",), "Paper type"), (("cupsPrintQuality", "print-quality"), "Print quality"))
WORDS = {"None": "Off", "DuplexNoTumble": "On, flip on long edge", "DuplexTumble": "On, flip on short edge", "one-sided": "Off",
         "two-sided-long-edge": "On, flip on long edge", "two-sided-short-edge": "On, flip on short edge", "Gray": "Black and white", "Grayscale": "Black and white",
         "DeviceGray": "Black and white", "KGray": "Black and white", "monochrome": "Black and white", "RGB": "Color", "sRGB": "Color", "DeviceRGB": "Color",
         "CMYK": "Color", "color": "Color", "3": "Draft", "4": "Normal", "5": "Best", "auto": "Automatic", "Auto": "Automatic"}
TEST_PAGES = ("/usr/share/cups/data/testprint", "/usr/share/cups/data/default-testpage.pdf")


class Printer:
    def __init__(self, name):
        self.name, self.title = name, name.replace("_", " ")
        self.state, self.reason, self.location, self.uri = "found", "", "", ""
        self.default, self.jobs = False, 0

    @property
    def added(self):
        return self.state != "found"

    @property
    def status(self):
        text = {"idle": "Idle", "printing": "Printing", "stopped": "Paused", "found": "Found on the network"}[self.state]
        if self.jobs:
            text += f", {self.jobs} document{'s' * (self.jobs != 1)} in the queue"
        if self.state == "stopped" and self.reason:
            text += f": {self.reason}"
        return text


def installed():
    return "lpstat" in system.fakes or system.has("lpstat")


def gather(commands, done):
    """Runs the commands side by side; done([(text, error)]) in the order given."""
    out, left = [None] * len(commands), [len(commands)]

    def one(i, text, error):
        out[i] = (text, error)
        left[0] -= 1
        if not left[0]:
            done(out)
    for i, c in enumerate(commands):
        system.run(c, lambda t, e, i=i: one(i, t, e))


def parse_printers(long_list, default, every, jobs, devices=""):
    found, last = {}, None
    for line in long_list.splitlines():
        m = re.match(r"printer (\S+) (.*)", line)
        if m:
            last = p = found[m.group(1)] = Printer(m.group(1))
            rest = m.group(2)
            p.state = "stopped" if rest.startswith("disabled") else "printing" if "now printing" in rest else "idle"
        elif last and line.startswith("\t"):
            key, colon, value = line.strip().partition(":")
            if colon and key == "Description" and value.strip():
                last.title = value.strip()
            elif colon and key == "Location":
                last.location = value.strip()
            elif not colon and last.state == "stopped" and not last.reason and key != "Paused":
                last.reason = key
    for name in every.split():
        found.setdefault(name, Printer(name))
    for line in devices.splitlines():
        m = re.match(r"device for (\S+): (.*)", line)
        if m and m.group(1) in found:
            found[m.group(1)].uri = m.group(2)
    for job in parse_jobs(jobs):
        if job["printer"] in found:
            found[job["printer"]].jobs += 1
    m = re.search(r"system default destination: (\S+)", default)
    if m and m.group(1) in found:
        found[m.group(1)].default = True
    return sorted(found.values(), key=lambda p: (not p.added, p.title.casefold()))


def parse_jobs(text):
    """Lines of `lpstat -o`: name-12  user  1024  date."""
    out = []
    for line in text.splitlines():
        m = re.match(r"(\S+)-(\d+)\s+(\S+)\s+(\d+)\s+(.*)", line)
        if m:
            out.append({"printer": m.group(1), "id": f"{m.group(1)}-{m.group(2)}", "number": m.group(2), "user": m.group(3), "size": int(m.group(4)),
                        "when": m.group(5).strip(), "name": ""})
    return out


def parse_names(text):
    """Job number -> document name, from `lpq`."""
    return {m.group(1): m.group(2).strip() for m in re.finditer(r"^\S+\s+\S+\s+(\d+)\s+(.*?)\s+\d+ bytes$", text, re.M)}


def parse_options(text):
    """`lpoptions -l` -> [(key, title, [(value, shown)], current)] for the options people know."""
    have = {}
    for line in text.splitlines():
        head, colon, values = line.partition(":")
        if not colon:
            continue
        key = head.split("/")[0].strip()
        words = [w for w in values.split() if not w.lstrip("*").startswith("Custom.")]
        have[key] = ([w.lstrip("*") for w in words], next((w[1:] for w in words if w.startswith("*")), None))
    out = []
    for names, title in OPTIONS:
        key = next((n for n in names if n in have and len(have[n][0]) > 1), None)
        if key:
            values, now = have[key]
            out.append((key, title, [(v, WORDS.get(v, v.replace("_", " "))) for v in values], now))
    return out


def parse_scanners(text):
    return [(m.group(1), m.group(2).strip()) for m in re.finditer(r"device [`'](.+?)' is an? (.+)$", text, re.M)]


def load(done):
    """done(state, printers); state: ok, missing or stopped."""
    if not installed():
        done("missing", [])
        return

    def running(text, error):
        if "not running" in (text or "") or (error and not text):
            done("stopped", [])
            return
        gather([["lpstat", "-l", "-p"], ["lpstat", "-d"], ["lpstat", "-e"], ["lpstat", "-o"], ["lpstat", "-v"]],
               lambda r: done("ok", parse_printers(*(t or "" for t, _ in r))))
    system.run(["lpstat", "-r"], running)


def jobs(name, done):
    commands = [["lpstat", "-o", name]] + ([["lpq", "-P", name]] if "lpq" in system.fakes or system.has("lpq") else [])

    def have(r):
        found, names = parse_jobs(r[0][0] or ""), parse_names(r[1][0] or "") if len(r) > 1 else {}
        for j in found:
            j["name"] = names.get(j["number"], "") or f"Document {j['number']}"
        done(found)
    gather(commands, have)


def options(name, done):
    system.run(["lpoptions", "-p", name, "-l"], lambda t, e: done(parse_options(t or ""), e))


def set_option(name, key, value, done):
    system.run(["lpoptions", "-p", name, "-o", f"{key}={value}"], lambda t, e: done(e), write=True)


def set_default(name, done):
    system.run(["lpoptions", "-d", name], lambda t, e: done(e), write=True)


def test_page(name, done):
    path = next((p for p in TEST_PAGES if os.path.exists(p)), TEST_PAGES[0])
    system.run(["lp", "-d", name, "-t", "Test page", path], lambda t, e: done(e), write=True)


def cancel(job, done):
    system.run(["cancel", job], lambda t, e: done(e), write=True)


def remove(name, done):
    """Members of the printer administrators may do it directly; others are asked for a password."""
    def first(_, error):
        if error:
            system.as_admin(["lpadmin", "-x", name], lambda t, e: done(e))
        else:
            done(None)
    system.run(["lpadmin", "-x", name], first, write=True)


def scanners(done):
    if not ("scanimage" in system.fakes or system.has("scanimage")):
        done([])
        return
    system.run(["scanimage", "-L"], lambda t, e: done(parse_scanners(t or "")))
