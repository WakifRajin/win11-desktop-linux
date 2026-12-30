"""ufw and firewalld: what their files and answers say, and what may be handed to them. No Qt."""
import configparser
import ipaddress
import os
import re
import shlex

from . import system

UFW_CONF, UFW_DEFAULT, UFW_APPS = "/etc/ufw/ufw.conf", "/etc/default/ufw", "/etc/ufw/applications.d"
FWD = (system.SYSTEM, "org.fedoraproject.FirewallD1", "/org/fedoraproject/FirewallD1")
BASE = "org.fedoraproject.FirewallD1"
WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._:/,+-]*")


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def ufw_there():
    return system.tool("ufw") is not None or "ufw" in system.fakes


def firewalld_there():
    return system.tool("firewall-cmd") is not None or "firewall-cmd" in system.fakes


def ufw_on():
    """ufw keeps its state where everyone can read it; None: it could not be read."""
    text = _read(UFW_CONF)
    return None if text is None else any(x.strip().lower() == "enabled=yes" for x in text.splitlines())


def ufw_policy():
    """What happens to incoming connections that no rule is about: allow, deny, reject or None."""
    m = re.search(r'^DEFAULT_INPUT_POLICY="?(\w+)', _read(UFW_DEFAULT) or "", re.M)
    return {"ACCEPT": "allow", "DROP": "deny", "REJECT": "reject"}.get(m.group(1).upper()) if m else None


def ufw_apps():
    """{profile name: (title, ports)} that programs have left for ufw."""
    out = {}
    try:
        names = sorted(os.listdir(UFW_APPS))
    except OSError:
        return out
    for name in names:
        parser = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            parser.read_string(_read(os.path.join(UFW_APPS, name)) or "")
        except configparser.Error:
            continue
        for profile in parser.sections():
            if WORD.fullmatch(profile):
                out[profile] = (parser[profile].get("title", profile), parser[profile].get("ports", "").replace("|", ", "))
    return out


def state(done):
    """done(kind, on) for the firewall that matters here: the running one, else the installed one."""
    def got(text, error):
        if (text or "").strip() == "active":
            done("firewalld", True)
        elif ufw_there():
            done("ufw", ufw_on())
        else:
            done("firewalld" if firewalld_there() else "", False)
    if firewalld_there():
        system.run(["systemctl", "is-active", "firewalld"], got)
    else:
        got("", None)


# ------------------------------------------------------------------------ what is typed
def port(text):
    """A port or a range such as 6000:6010, as numbers in text, or None."""
    m = re.fullmatch(r"\s*(\d{1,5})(?:\s*[:-]\s*(\d{1,5}))?\s*", text or "", re.A)
    if not m:
        return None
    low, high = int(m.group(1)), int(m.group(2) or m.group(1))
    if not 1 <= low <= high <= 65535:
        return None
    return str(low) if low == high else f"{low}:{high}"


def address(text):
    """An address or a network in its normal form, "" for anywhere, or None when it is neither."""
    text = (text or "").strip()
    if not text:
        return ""
    if "%" in text:
        return None
    try:
        net = ipaddress.ip_network(text, strict=False)
    except ValueError:
        return None
    return str(net.network_address) if net.prefixlen == net.max_prefixlen else str(net)


def ufw_rule(action, what, value, proto, source):
    """The words after "ufw" for a new rule; ValueError says what is wrong."""
    source = address(source)
    if action not in ("allow", "deny", "reject", "limit") or proto not in ("", "tcp", "udp"):
        raise ValueError("That is not a rule.")
    if source is None:
        raise ValueError("The address is not an IP address or a network, such as 192.168.1.0/24.")
    if what == "app":
        if not WORD.fullmatch(value or ""):
            raise ValueError("Choose an app profile.")
        return [action] + (["from", source, "to", "any", "app", value] if source else [value])
    number = port(value)
    if number is None:
        raise ValueError("A port is a number from 1 to 65535, or a range such as 6000:6010.")
    if ":" in number and not proto:
        raise ValueError("For a range of ports, choose TCP or UDP.")
    if source:
        return [action, "from", source, "to", "any", "port", number] + (["proto", proto] if proto else [])
    return [action, number + ("/" + proto if proto else "")]


def ufw_added(text):
    """The rules of "ufw show added", each as the list of words after "ufw"."""
    out = []
    for line in (text or "").splitlines():
        if not line.startswith("ufw "):
            continue
        try:
            words = shlex.split(line)[1:]
        except ValueError:
            continue
        if "comment" in words:
            words = words[:words.index("comment")]
        if words and all(WORD.fullmatch(w) for w in words):
            out.append(words)
    return out


def ufw_delete(words):
    return ["ufw", "route", "delete", *words[1:]] if words[0] == "route" else ["ufw", "delete", *words]


def rule_text(words):
    """A rule in words: (what it does, to what)."""
    words = list(words)
    route = words[0] == "route" and words.pop(0)
    action = {"allow": "Allow", "deny": "Block", "reject": "Refuse", "limit": "Limit"}.get(words[0], words[0].title())
    rest = words[1:]
    way = "outgoing" if rest[:1] == ["out"] else "forwarded" if route else "incoming"
    if rest[:1] in (["in"], ["out"]):
        rest = rest[1:]
    pairs = {rest[i]: rest[i + 1] for i in range(len(rest) - 1) if rest[i] in ("from", "port", "proto", "app", "on")}
    if len(rest) == 1:
        target, source = ("port " if rest[0][:1].isdigit() else "") + rest[0], "anywhere"
    else:
        target = pairs.get("app") or (f"port {pairs['port']}" + (f"/{pairs['proto']}" if "proto" in pairs else "") if "port" in pairs else "all ports")
        source = pairs.get("from", "any")
        source = "anywhere" if source == "any" else source
    return f"{action} {way}: {target}", f"From {source}"


def fwd_rule(action, what, value, proto, source):
    """What to add to a firewalld zone: ("service", name), ("port", number, proto) or ("rich", rule); ValueError says what is wrong."""
    source = address(source)
    if action not in ("allow", "deny") or what not in ("app", "port"):
        raise ValueError("That is not a rule.")
    if source is None:
        raise ValueError("The address is not an IP address or a network, such as 192.168.1.0/24.")
    if what == "app":
        if not WORD.fullmatch(value or ""):
            raise ValueError("Choose a service.")
        plain, inner = ("service", value), f'service name="{value}"'
    else:
        number = port(value)
        if number is None:
            raise ValueError("A port is a number from 1 to 65535, or a range such as 6000:6010.")
        if proto not in ("tcp", "udp"):
            raise ValueError("Choose TCP or UDP.")
        number = number.replace(":", "-")
        plain, inner = ("port", number, proto), f'port port="{number}" protocol="{proto}"'
    if action == "allow" and not source:
        return plain
    where = f' family="{"ipv6" if ":" in source else "ipv4"}" source address="{source}"' if source else ""
    return ("rich", f"rule{where} {inner} {'accept' if action == 'allow' else 'reject'}")
