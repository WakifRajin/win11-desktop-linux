"""Printers and scanners through the CUPS commands and SANE. No widgets in here."""
import os
import re
from urllib.parse import quote, unquote, urlsplit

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
    commands = [["lpstat", "-l", "-o", name]] + ([["lpq", "-P", name]] if "lpq" in system.fakes or system.has("lpq") else [])

    def have(r):
        found, names = parse_jobs(r[0][0] or ""), parse_names(r[1][0] or "") if len(r) > 1 else {}
        held = parse_held(r[0][0] or "")
        for j in found:
            j["name"] = names.get(j["number"], "") or f"Document {j['number']}"
            j["held"] = j["id"] in held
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


# ------------------------------------------------------------------ changes that may need a password
def exe(program):
    """The command's name, or its path where only administrators have it on theirs."""
    return program if program in system.fakes or system.has(program) else system.tool(program) or program


def refused(error):
    return bool(re.search(r"forbidden|unauthorized|not authorized|authentication|password|not allowed|permission denied", str(error), re.I))


def admin(args, done):
    """Members of the printer administrators may do it directly; others are asked for a password. done(error)"""
    command = [exe(args[0])] + list(args[1:])

    def first(error):
        if error and refused(error):
            system.as_admin(command, lambda t, e: done(e))
        else:
            done(error)
    as_user(command, first)


def as_user(command, done):
    # Without a terminal of its own, CUPS cannot stop to ask for a password on one that nobody sees.
    alone = ["setsid", "-w"] if not system.DRY and command[0] not in system.fakes and system.has("setsid") else []
    system.run(alone + command, lambda _, e: done(e), write=True)


def cancel(job, done):
    admin(["cancel", job], done)


def cancel_all(jobs, done):
    """One password window at most: each is tried as this user, then those that were refused go together."""
    left, locked, errors = set(jobs), set(), []

    def tried(job, error):
        if error and refused(error):
            locked.add(job)
        elif error:
            errors.append(error)
        left.discard(job)
        if left:
            return
        other = errors[0] if errors else None
        if locked:
            system.as_admin([exe("cancel"), *(j for j in jobs if j in locked)], lambda t, e: done(e or other))
        else:
            done(other)
    for job in jobs:
        as_user([exe("cancel"), job], lambda e, job=job: tried(job, e))


def hold(job, on, done):
    admin(["lp", "-i", job, "-H", "hold" if on else "resume"], done)


def pause(name, on, done):
    admin(["cupsdisable" if on else "cupsenable", name], done)


def remove(name, done):
    admin(["lpadmin", "-x", name], done)


def add(name, uri, model, title, location, done):
    admin(["lpadmin", "-p", name, "-v", uri, "-m", model, "-D", title, "-L", location, "-o", "printer-is-shared=false", "-E"], done)


def modify(name, changes, done):
    """changes: lpadmin's own arguments, such as ["-D", "Office"]."""
    admin(["lpadmin", "-p", name, *changes], done)


def server_shares(done):
    """done(True if this PC's print service offers shared printers to others)."""
    system.run([exe("cupsctl")], lambda t, e: done("_share_printers=1" in (t or "")))


def share_server(done):
    admin(["cupsctl", "--share-printers"], done)


# ----------------------------------------------------------------------------------------- details
def details(name, done):
    """done({option: value}) of everything CUPS says about one printer."""
    system.run(["lpoptions", "-p", name], lambda t, e: done(parse_details(t or "")))


def parse_details(text):
    """`lpoptions -p` puts quotes around a value with spaces, and leaves the quotes inside it as they are."""
    # So a quoted value ends only at a quote that the next option or the end follows.
    found = re.findall(r"""([^\s=]+)(?:=('.*?'(?=\s+[A-Za-z][\w.-]*(?:=|\s|$)|\s*$)|\S*))?""", text.strip())
    return {k: v[1:-1] if len(v) > 1 and v[0] == v[-1] == "'" else v for k, v in found}


def supplies(d):
    """[(name, percent or None, colour or "")] of ink and toner, where the printer reports them."""
    def split(key):
        return [x.replace("\\", "") for x in re.split(r"(?<!\\),", d.get(key, ""))] if d.get(key) else []
    names, levels, colours = split("marker-names"), split("marker-levels"), split("marker-colors")
    out = []
    for i, name in enumerate(names):
        try:
            level = int(levels[i])
        except (IndexError, ValueError):
            level = -1
        colour = colours[i] if i < len(colours) and re.fullmatch(r"#[0-9a-fA-F]{6}", colours[i]) else ""
        out.append((name, level if 0 <= level <= 100 else None, colour))
    return out


# ------------------------------------------------------------------------------------ new printers
SCHEMES = ("ipp", "ipps", "http", "https", "socket", "lpd", "smb", "usb", "dnssd", "hp", "serial", "parallel", "cups-pdf")


class Found:
    def __init__(self, uri, title="", model="", ident="", location=""):
        self.uri, self.model, self.ident, self.location = uri, "" if model == "Unknown" else model, ident, location
        self.title = title or model or unquote(urlsplit(uri).netloc.split("._")[0]) or uri

    @property
    def way(self):
        scheme = self.uri.split(":")[0]
        if scheme in ("usb", "hp", "serial", "parallel"):
            return "Connected to this PC"
        return "Network printer" if scheme != "cups-pdf" else "Prints into a PDF file"


def driverless_capable(uri):
    """Printers that say themselves how they want to be printed to (IPP Everywhere)."""
    return uri.split(":")[0] in ("ipp", "ipps") or (uri.startswith("dnssd:") and re.search(r"_ipps?\._tcp", uri) is not None)


def parse_devices(text):
    """`lpinfo -l -v` -> [Found], without the bare names of the ways to connect."""
    out = []
    for block in re.split(r"^Device: ", text, flags=re.M)[1:]:
        have = dict(re.findall(r"^\s*([\w-]+) = ?(.*)$", block, re.M))
        uri = have.get("uri", "").strip()
        if ":/" in uri and uri.split(":")[0] in SCHEMES:
            info = have.get("info", "").strip()
            out.append(Found(uri, info, have.get("make-and-model", "").strip(), have.get("device-id", "").strip(), have.get("location", "").strip()))
    return out


def parse_driverless(text):
    """Lines of `driverless`: an address each."""
    return [Found(line.strip()) for line in text.splitlines() if re.match(r"(ipps?|dnssd)://\S+$", line.strip())]


def find(done):
    """done([Found]) of the printers that are connected or announce themselves."""
    commands = [[exe("lpinfo"), "--timeout", "8", "-l", "-v"]]
    if "driverless" in system.fakes or system.has("driverless"):
        commands.append(["driverless"])

    def have(r):
        out = parse_devices(r[0][0] or "")
        titles = {f.title.casefold() for f in out}
        for f in parse_driverless(r[1][0] or "") if len(r) > 1 else []:
            if f.uri not in {x.uri for x in out} and f.title.casefold() not in titles:
                out.append(f)
        done(sorted(out, key=lambda f: f.title.casefold()))
    gather(commands, have)


def parse_models(text):
    """`lpinfo -m` -> [(driver, what it is for)]."""
    out = []
    for line in text.splitlines():
        model, _, title = line.strip().partition(" ")
        if model and model not in ("everywhere", "raw"):
            out.append((model, title.strip() or model))
    return out


def models(done, ident=""):
    """done([(driver, title)], error). ident: the printer's own description, to get what fits it."""
    command = [exe("lpinfo")] + (["--device-id", ident] if ident else []) + ["-m"]

    def have(text, error):
        if error and refused(error):
            system.as_admin(command, lambda t, e: done(parse_models(t or ""), e))
        else:
            done(parse_models(text or ""), error)
    system.run(command, have)


def queue_name(title, taken=()):
    """CUPS names have no spaces, slashes or “#”."""
    base = re.sub(r"[\s/#\\'\"\x00-\x1f\x7f]+", "_", title).strip("_-")[:100] or "Printer"
    name, n = base, 1
    have = {x.casefold() for x in taken}
    while name.casefold() in have:
        n += 1
        name = f"{base}_{n}"
    return name


PROTOCOLS = (("ipp", "IPP (most network printers)"), ("ipps", "IPP, encrypted"), ("socket", "TCP/IP port (AppSocket)"), ("lpd", "LPD"), ("smb", "Shared by a Windows PC (SMB)"))


def make_address(kind, host, path=""):
    """The address CUPS uses, from what was typed; a whole address is taken as it is."""
    host = host.strip()
    if "://" in host:
        return host
    host, path = host.strip("/"), path.strip().strip("/")
    if host.count(":") > 1 and not host.startswith("["):        # an IPv6 address
        host = f"[{host}]"
    if kind in ("ipp", "ipps"):
        return f"{kind}://{host}/{quote(path or 'ipp/print')}"
    if kind == "socket":
        return f"socket://{host}" if re.search(r"(\]|^[^:]*):\d+$", host) else f"socket://{host}:9100"
    if kind == "lpd":
        return f"lpd://{host}/{quote(path or 'lp')}"
    return f"smb://{quote(host, safe='/')}/{quote(path)}"


def bad_address(uri):
    """What is wrong with it, or ""."""
    try:
        parts = urlsplit(uri)
        password = parts.password
    except ValueError:
        return "That is not an address."
    if password is not None:
        return "Leave out the password: it would be stored where others can read it."
    if parts.scheme not in SCHEMES:
        return "The address should start with ipp://, ipps://, socket://, lpd:// or smb://."
    if re.search(r"\s", uri):
        return "An address has no spaces."
    if parts.scheme not in ("usb", "hp", "serial", "parallel", "cups-pdf") and not parts.netloc:
        return "Type the name or the address of the printer."
    if parts.scheme == "smb" and not parts.path.strip("/"):
        return "Type the name of the shared printer too."
    return ""


def scanners(done):
    if not ("scanimage" in system.fakes or system.has("scanimage")):
        done([])
        return
    system.run(["scanimage", "-L"], lambda t, e: done(parse_scanners(t or "")))


def parse_held(text):
    """The jobs that wait to be released, from `lpstat -l -o`."""
    held, job = set(), None
    for line in text.splitlines():
        if line[:1].strip():
            job = line.split()[0]
        elif job and "job-hold-until-specified" in line:
            held.add(job)
    return held
