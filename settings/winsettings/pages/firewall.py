"""Privacy & security > Firewall, with ufw or firewalld, whichever this PC runs."""
import os

from gi.repository import GLib
from PyQt5.QtWidgets import QVBoxLayout, QWidget

from .. import firewalls, system
from ..controls import DropButton, Page, Switch, clear_layout
from ..forms import Form
from ..system import G
from ..widgets import PushButton


class Firewall(Page):
    def build(self):
        self.kind, self.body = None, self.into          # the rows are made once it is known which firewall there is
        self.holder = QWidget()
        self.add(self.holder)
        self.inner = QVBoxLayout(self.holder)
        self.inner.setContentsMargins(0, 0, 0, 0)
        self.inner.setSpacing(4)

    def opened(self):
        firewalls.state(self.arrange)

    def arrange(self, kind, on):
        if kind != self.kind:
            self.kind = kind
            clear_layout(self.inner)
            self.into = self.inner
            if kind == "ufw":
                self.build_ufw()
            elif kind == "firewalld":
                self.build_firewalld()
            else:
                self.note("No firewall program is installed. Install the package “ufw” or “firewalld” to block connections that nothing on this PC asked for.")
            self.into = self.body
        if kind == "ufw":
            self.show_ufw(on)
        elif kind == "firewalld":
            self.show_firewalld(on)

    def main_switch(self):
        self.on = Switch()
        self.on.clicked.connect(self.turn)
        return self.row("shield", "Firewall", "Checking", self.on)

    def turn(self, on):
        if not on:
            if not self.win.ask("Turn off the firewall?", "Other computers in your network will be able to reach open ports of this PC.", yes="Turn off", danger=True):
                self.on.setChecked(True)
                return
            self.switch_over(False)
        else:
            remote_use(self.warn_then_on)

    def warn_then_on(self, uses):
        if uses and not self.win.ask("Turn on the firewall?", f"{' '.join(uses)} The firewall may cut these connections off unless a rule allows them.", yes="Turn on", danger=True):
            self.on.setChecked(False)
            return
        self.switch_over(True)

    def switch_over(self, on):
        if self.kind == "ufw":
            args = ["ufw", "--force", "enable"] if on else ["ufw", "disable"]
        else:
            args = ["systemctl", "enable" if on else "disable", "--now", "firewalld"]

        def done(_, error):
            self.win.complain(error, "The firewall was not changed.")
            self.opened()
        system.as_admin(args, done)

    def admin(self, args, then, what="The firewall was not changed."):
        def done(text, error):
            self.win.complain(error, what)
            if error:
                self.opened()
            else:
                then(text)
        system.as_admin(args, done)

    # ---------------------------------------------------------------------------- ufw
    def build_ufw(self):
        self.status = self.main_switch()
        self.policy = DropButton([("deny", "Block (default)"), ("reject", "Refuse"), ("allow", "Allow")])
        self.policy.chosen.connect(self.set_policy)
        self.row("globe", "Incoming connections", "Those that no rule is about. Answers to what this PC asked for always come in.", self.policy)
        self.section("Rules")
        add = PushButton("Add a rule")
        add.clicked.connect(self.add_ufw_rule)
        self.row("add", "Add a rule", "Allow or block an app or a port", add)
        show = PushButton("Show rules")
        show.clicked.connect(self.read_rules)
        self.rules = None
        self.list = self.expander("sliders", "Rules", "Only an administrator can read them, so your password is asked for", show)
        self.list.show_button = show

    def show_ufw(self, on):
        self.on.setChecked(bool(on))
        self.status.set_text("The state could not be read" if on is None else "Turned on" if on else "Turned off. Programs on other computers in your network may reach open ports of this PC.")
        policy = firewalls.ufw_policy()
        self.policy.set_value(policy)
        self.policy.setEnabled(policy is not None)

    def set_policy(self, value):
        if value == "allow" and not self.win.ask("Allow all incoming connections?", "Every open port of this PC will be reachable, unless a rule blocks it.", yes="Allow", danger=True):
            self.policy.set_value(firewalls.ufw_policy())
            return
        careful(self.win, firewalls.REMOTE if value != "allow" and firewalls.ufw_on() is not False else (),
                lambda: self.admin(["ufw", "default", value, "incoming"], lambda _: self.policy.set_value(value)),
                lambda: self.policy.set_value(firewalls.ufw_policy()))

    def read_rules(self):
        def got(text):
            self.rules = firewalls.ufw_added(text)
            self.show_rules()
            self.list.set_open(True)
        self.admin(["ufw", "show", "added"], got, "The rules could not be read.")

    def show_rules(self):
        self.list.clear()
        self.list.set_text(f"{len(self.rules)} rules" if len(self.rules) != 1 else "1 rule")
        self.list.show_button.setText("Read again")
        if not self.rules:
            self.list.row("No rules")
        for words in self.rules:
            b = PushButton("Remove")
            b.clicked.connect(lambda _=False, w=words: self.remove_rule(w))
            title, text = firewalls.rule_text(words)
            self.list.row(title, text, b)

    def remove_rule(self, words):
        title, text = firewalls.rule_text(words)

        def done(_):
            self.rules.remove(words)
            self.show_rules()

        def ask(cut):
            if self.win.ask("Remove this rule?", f"{title}. {text}. {cut}".strip(), yes="Remove", danger=bool(cut)):
                self.admin(firewalls.ufw_delete(words), done, "The rule was not removed.")
        closes = words[0] in ("allow", "limit") and firewalls.ufw_on() is not False and firewalls.ufw_policy() != "allow"
        warning(firewalls.remote_ports(words, firewalls.ufw_apps()) if closes else (), ask)

    def add_ufw_rule(self):
        apps = firewalls.ufw_apps()
        values = rule_form(self.win, [(n, f"{n} ({p})" if p else n) for n, (_, p) in apps.items()], "App profile", both=True)
        if not values:
            return
        words = firewalls.ufw_rule(values["action"], values["what"], values[values["what"]], values["proto"] if values["what"] == "port" else "", values["from"])
        first = values["action"] == "deny"      # the first rule that fits decides, so a block goes before what allows

        def done(_):
            if self.rules is not None and words not in self.rules:
                self.rules.insert(0 if first else len(self.rules), words)
                self.show_rules()
            if self.rules is None:
                self.list.set_text("The rule was added. “Show rules” lists all of them.")
        closes = first and firewalls.ufw_on() is not False
        careful(self.win, firewalls.remote_ports(words, apps) if closes else (),
                lambda: self.admin(["ufw", *(["prepend"] if first else []), *words], done, "The rule was not added."))

    # ---------------------------------------------------------------------- firewalld
    def build_firewalld(self):
        self.status = self.main_switch()
        self.panic = Switch()
        self.panic.clicked.connect(self.set_panic)
        self.panic_row = self.row("airplane", "Block all connections", "Panic mode: nothing comes in or goes out", self.panic)
        self.zone, self.zone_name = DropButton(), None
        self.zone.chosen.connect(self.pick_zone)
        self.zone_row = self.row("globe", "Zone shown below", "", self.zone)
        self.default = DropButton()
        self.default.chosen.connect(self.set_default_zone)
        self.used_zones, self.default_zone = set(), None
        self.default_row = self.row("check", "Default zone", "For networks that no other zone is set for", self.default)
        self.target = DropButton([("default", "Block (default)"), ("%%REJECT%%", "Refuse"), ("DROP", "Ignore"), ("ACCEPT", "Allow")])
        self.target.chosen.connect(self.set_target)
        self.target_row = self.row("shield", "Incoming connections", "Those that no rule of this zone is about", self.target)
        self.section("Rules")
        add = PushButton("Add a rule")
        add.clicked.connect(self.add_fwd_rule)
        self.add_row = self.row("add", "Add a rule", "Allow or block a service or a port in this zone", add)
        self.list = self.expander("sliders", "Rules", "", open_=True)
        self.parts = [self.panic_row, self.zone_row, self.default_row, self.target_row, self.add_row, self.list]

    def show_firewalld(self, on):
        self.on.setChecked(bool(on))
        self.status.set_text("Turned on" if on else "Turned off. Programs on other computers in your network may reach open ports of this PC.")
        for w in self.parts:
            w.setVisible(bool(on))
        if on:
            self.load_zones()

    def ask_fwd(self, part, method, args, done):
        iface = firewalls.BASE + ("." + part if part else "")
        system.call(*firewalls.FWD, iface, method, args, lambda v, e: done(v[0] if v else None, e))

    def load_zones(self):
        def zones(names, error):
            if error:
                self.status.set_text(f"Turned on. {error}")
                return

            def default(name, _):
                self.default_zone = name
                self.default.set_choices([(z, z) for z in names], name)
                if self.zone_name not in names:
                    self.zone_name = name
                self.zone.set_choices([(z, z) for z in names], self.zone_name)

                def active(found, _):
                    self.used_zones = set(found or {})
                    used = [f"{z}: {', '.join(v.get('interfaces', []) + v.get('sources', []))}" for z, v in (found or {}).items()]
                    self.zone_row.set_text("In use — " + "; ".join(used) if used else "No zone is in use")
                self.ask_fwd("zone", "getActiveZones", None, active)
                self.load_zone()
            self.ask_fwd("", "getDefaultZone", None, default)
        self.ask_fwd("zone", "getZones", None, zones)
        self.ask_fwd("", "queryPanicMode", None, lambda v, e: self.panic.setChecked(bool(v)))

    def pick_zone(self, name):
        self.zone_name = name
        self.load_zone()

    def load_zone(self):
        name = self.zone_name

        def got(values, error):
            if error or name != self.zone_name:
                return
            values = values or {}
            self.target.set_value(values.get("target", "default"))
            rules = [("service", s) for s in values.get("services", [])] + [("port", p, proto) for p, proto in values.get("ports", [])] + [("rich", r) for r in values.get("rules_str", [])]
            self.list.clear()
            self.list.set_text(f"What zone “{name}” lets through")
            if not rules:
                self.list.row("No rules")
            for rule in rules:
                b = PushButton("Remove")
                b.clicked.connect(lambda _=False, r=rule: self.change_zone(r, False))
                self.list.row(*rule_words(rule), b)
        self.ask_fwd("zone", "getZoneSettings2", GLib.Variant("(s)", (name,)), got)

    def fwd(self, part, method, args, then=None, path=None, quiet=()):
        """One change to firewalld; the errors in quiet mean that it was so already."""
        iface = firewalls.BASE + ("." + part if part else "")

        def done(value, error):
            if error and not any(q in str(error) for q in quiet):
                self.win.complain(error, "The firewall was not changed.")
                self.load_zones()
            elif then:
                then(value)
            else:
                self.load_zones()
        kind, name, root = firewalls.FWD
        system.call(kind, name, path or root, iface, method, args, done, write=True, timeout=120000)

    def permanent(self, method, args, then):
        """The same change for after a restart."""
        def at(value):
            self.fwd("config.zone", method, args, then, path=value[0] if value else "/", quiet=("ALREADY_ENABLED", "NOT_ENABLED"))
        self.fwd("config", "getZoneByName", GLib.Variant("(s)", (self.zone_name,)), at, path="/org/fedoraproject/FirewallD1/config")

    def in_use(self, ports):
        """ports, if the zone shown is one that something comes in through; else none."""
        return ports if self.zone_name == self.default_zone or self.zone_name in self.used_zones else ()

    def set_default_zone(self, name):
        careful(self.win, firewalls.REMOTE if name in ("block", "drop") else (),
                lambda: self.fwd("", "setDefaultZone", GLib.Variant("(s)", (name,))), self.load_zones)

    def change_zone(self, rule, add):
        kind, rest = rule[0], rule[1:]
        blocks = kind == "rich" and rest[0].rstrip().endswith(("reject", "drop"))
        closes = blocks if add else not blocks
        ports = self.in_use(firewalls.remote_ports_fwd(rule)) if closes else ()
        if add:
            careful(self.win, ports, lambda: self.send_zone(rule, add))
            return

        def ask(cut):
            if self.win.ask("Remove this rule?", f"{' '.join(rule_words(rule))} {cut}".strip(), yes="Remove", danger=bool(cut)):
                self.send_zone(rule, add)
        warning(ports, ask)

    def send_zone(self, rule, add):
        kind, rest = rule[0], rule[1:]
        method = ("add" if add else "remove") + {"service": "Service", "port": "Port", "rich": "RichRule"}[kind]
        now = GLib.Variant("(s" + "s" * len(rest) + ("i)" if add else ")"), (self.zone_name, *rest, *((0,) if add else ())))
        kept = GLib.Variant("(" + "s" * len(rest) + ")", tuple(rest))
        self.fwd("zone", method, now, lambda _: self.permanent(method, kept, lambda _: self.load_zones()), quiet=("ALREADY_ENABLED", "NOT_ENABLED"))

    def add_fwd_rule(self):
        def got(services, error):
            values = rule_form(self.win, [(s, s) for s in sorted(services or [])], "Service", both=False)
            if values:
                self.change_zone(firewalls.fwd_rule(values["action"], values["what"], values[values["what"]], values["proto"], values["from"]), True)
        self.ask_fwd("", "listServices", None, got)

    def set_panic(self, on):
        if on and not self.win.ask("Block all connections?", "This PC loses the network at once, including remote sessions, until you turn this off here.", yes="Block", danger=True):
            self.panic.setChecked(False)
            return
        self.fwd("", "enablePanicMode" if on else "disablePanicMode", None)

    def set_target(self, value):
        if value == "ACCEPT" and not self.win.ask("Allow all incoming connections?", "Every open port of this PC will be reachable in this zone.", yes="Allow", danger=True):
            self.load_zone()
            return
        careful(self.win, self.in_use(firewalls.REMOTE) if value != "ACCEPT" else (),
                lambda: self.permanent("setTarget", GLib.Variant("(s)", (value,)), lambda _: self.fwd("", "reload", None)), self.load_zone)


def rule_words(rule):
    if rule[0] == "service":
        return f"Allow service {rule[1]}", "From anywhere"
    if rule[0] == "port":
        return f"Allow port {rule[1]}/{rule[2]}", "From anywhere"
    return ("Block" if rule[1].rstrip().endswith(("reject", "drop")) else "Rule"), rule[1]


def rule_form(win, apps, app_label, both):
    """Asks for a rule; {what, app, port, proto, from, action} or None."""
    def check(v):
        try:
            if both:
                firewalls.ufw_rule(v["action"], v["what"], v[v["what"]], v["proto"] if v["what"] == "port" else "", v["from"])
            else:
                firewalls.fwd_rule(v["action"], v["what"], v[v["what"]], v["proto"], v["from"])
        except ValueError as e:
            return str(e)
        return ""
    form = Form(win, "Add a rule", "Add", check=check, shape=lambda v: form.show_only(app=v["what"] == "app", port=v["what"] == "port", proto=v["what"] == "port"))
    form.choice("action", "Action", [("allow", "Allow the connection"), ("deny", "Block the connection")], "allow")
    form.choice("what", "Rule for", ([("app", app_label)] if apps else []) + [("port", "Port")], "port")
    form.choice("app", app_label, apps or [("", "None")], apps[0][0] if apps else "")
    form.field("port", "Port or range", hint="such as 8080 or 6000:6010")
    form.choice("proto", "Protocol", [("tcp", "TCP"), ("udp", "UDP")] + ([("", "TCP and UDP")] if both else []), "tcp")
    form.field("from", "From this address", hint="Anywhere")
    return form.run()


def remote_ways(done):
    """done(open, on): what says that SSH (22) and Remote Desktop (3389) have a session now, and are turned on."""
    now, on = {}, {}
    if os.environ.get("SSH_CONNECTION"):
        now[22] = "You are connected to this PC through SSH."
    if G("org.gnome.desktop.remote-desktop.rdp").get("enable"):
        on[3389] = "Remote Desktop is turned on."

    def sessions(text, error):
        ports = {words[2].rsplit(":", 1)[-1] for words in map(str.split, (text or "").splitlines()) if len(words) > 3}
        if "22" in ports:
            now.setdefault(22, "Someone is connected to this PC through SSH right now.")
        if "3389" in ports:
            now[3389] = "A Remote Desktop session is open right now."

        def server(text, error):
            if "active" in (text or "").split():
                on[22] = "The SSH server is running."
            done(now, on)
        system.run(["systemctl", "is-active", "ssh", "sshd", "ssh.socket", "sshd.socket"], server)
    system.run(["ss", "-Htn", "state", "established", "( sport = :22 or sport = :3389 )"], sessions)


def remote_use(done):
    """done(sentences) about ways into this PC that are in use and that a firewall may close."""
    remote_ways(lambda now, on: done([*now.values(), *on.values()]))


def warning(ports, then):
    """then(text): what to tell before these ports are closed, "" when none of them is in use."""
    def have(now, on):
        uses = [found[p] for found in (now, on) for p in sorted(ports) if p in found]
        then(f"{' '.join(uses)} This change may cut these connections off." if uses else "")
    if ports:
        remote_ways(have)
    else:
        then("")


def careful(win, ports, go, back=lambda: None):
    """go() at once, unless that may close a way into this PC that is in use: then it is asked first."""
    def have(text):
        if text and not win.ask("Cut off remote access?", text, yes="Continue", danger=True):
            back()
        else:
            go()
    warning(ports, have)
