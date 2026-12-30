"""What is wrong now: failed services and the errors in the system's journal. Parsing only, no Qt."""
import json
import os

SOUND = ("pipewire.service", "pipewire-pulse.service", "wireplumber.service", "pulseaudio.service")
JOURNAL = ["journalctl", "-b", "-p", "3", "-n", "100", "-o", "json", "--no-pager"]
FAILED = ["--failed", "--no-pager", "--output=json"]


def failed_units(text):
    """[(unit, description)] of `systemctl --failed`, as JSON or as the plain table of an older systemd."""
    try:
        return [(u["unit"], u.get("description") or u["unit"]) for u in json.loads(text) if u.get("unit")]
    except (ValueError, TypeError, KeyError):
        pass
    out = []
    for line in text.splitlines():
        words = line.lstrip("●* ").split(None, 4)
        if len(words) >= 4 and "." in words[0] and words[2] == "failed":
            out.append((words[0], words[4] if len(words) > 4 else words[0]))
    return out


def units(text):
    """{unit: state} of `systemctl list-units --plain` or `list-unit-files`; units that are not there are left out."""
    out = {}
    for line in text.splitlines():
        w = line.lstrip("●* ").split()
        if len(w) >= 2 and "." in w[0] and w[1] not in ("not-found", "masked"):
            out[w[0]] = w[2] if len(w) > 2 and w[1] == "loaded" else w[1]
    return out


def sound_units(text):
    """Which sound services to restart: those that run or have failed; when none does, PipeWire's."""
    found = units(text)
    running = [u for u in SOUND if found.get(u) in ("active", "failed", "activating", "reloading")]
    return running or [u for u in SOUND[:3] if u in found] or [u for u in SOUND[3:] if u in found]


def message(value):
    """journalctl gives a message as a text, as null when it is too long, or as bytes when it is not plain text."""
    if isinstance(value, list):
        if value and all(isinstance(x, int) for x in value):
            return bytes(x & 255 for x in value).decode("utf-8", "replace")
        return " ".join(message(x) for x in value)          # a field that is there twice
    return value if isinstance(value, str) else ""


def errors(text):
    """[(program, count, time of the last one, last message, all lines)], the most recent first."""
    groups = {}
    for line in text.splitlines():
        try:
            e = json.loads(line)
            when = int(message(e.get("__REALTIME_TIMESTAMP")) or 0) / 1000000
        except (ValueError, AttributeError):
            continue
        name = next((n for n in (message(e.get(k)) for k in ("SYSLOG_IDENTIFIER", "_COMM", "_SYSTEMD_UNIT")) if n), "Unknown program").rstrip("]")      # GDM leaves half of a bracket
        said = message(e.get("MESSAGE")).strip() or "(a message too long to show)"
        g = groups.setdefault(name, [0, 0, "", []])
        g[0] += 1
        g[3].append((when, said))
        if when >= g[1]:
            g[1], g[2] = when, said
    return sorted(((n, c, w, m, lines) for n, (c, w, m, lines) in groups.items()), key=lambda g: -g[2])


def sees_everything():
    """journalctl shows an ordinary user only their own messages; it says so on a stream that is not read."""
    if os.geteuid() == 0:
        return True
    import grp
    names = set()
    for g in os.getgroups():
        try:
            names.add(grp.getgrgid(g).gr_name)
        except KeyError:
            pass
    return bool(names & {"adm", "systemd-journal", "wheel"})


def breakable(text, most=24):
    """Lets long paths and names wrap: a place to break is added after punctuation and in very long words."""
    out, run = [], 0
    for c in text:
        out.append(c)
        run = 0 if c.isspace() else run + 1
        if run and (c in "/\\_.:=@,;&?" or run >= most):
            out.append("\u200b")
            run = 0
    return "".join(out)
