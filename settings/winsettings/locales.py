"""Languages of this system: which are installed, which can be, and how this system installs one."""
import os
import re

from PyQt5.QtCore import QLocale

from . import system
from .manager import M, output

SUPPORTED, LOCALE_GEN = "/usr/share/i18n/SUPPORTED", "/etc/locale.gen"
CODE = re.compile(r"[a-z]{2,3}_[A-Z]{2}(\.UTF-8)?(@[a-z]+)?")


def plain(code):
    """'de_DE.utf8' -> 'de_DE.UTF-8'."""
    return re.sub(r"\.utf-?8", ".UTF-8", code, flags=re.I)


def name(code):
    """'en_GB.UTF-8' -> 'English (United Kingdom)'"""
    q = QLocale(code.split(".")[0])
    if q.language() == QLocale.C:
        return code
    return f"{QLocale.languageToString(q.language())} ({QLocale.countryToString(q.country())})"


def native(code):
    q = QLocale(code.split(".")[0])
    return "" if q.language() == QLocale.C else q.nativeLanguageName()[:1].upper() + q.nativeLanguageName()[1:]


def parse_list(text):
    """The UTF-8 locales of `locale -a`, `localectl list-locales`, SUPPORTED or locale.gen, one per language and country."""
    out = {}
    for line in text.splitlines():
        words = line.lstrip("# \t").split()
        if not words or (len(words) > 1 and words[1] != "UTF-8"):
            continue
        code = plain(words[0])
        if len(words) > 1 and "." not in code:      # SUPPORTED has UTF-8 locales without the ending
            at = code.find("@")
            code = code + ".UTF-8" if at < 0 else f"{code[:at]}.UTF-8{code[at:]}"
        if CODE.fullmatch(code) and ".UTF-8" in code:
            out[code] = None
    return sorted(out, key=lambda c: (name(c), c))


def installed():
    """Slow; call it in the background."""
    return parse_list(output(["locale", "-a"]) or output(["localectl", "list-locales"]))


def parse_langpacks(text):
    """Fedora's `dnf list 'langpacks-*'` -> a locale for each language."""
    out = []
    for code in re.findall(r"^langpacks-([a-z]{2,3}(?:_[A-Z]{2})?)\.noarch", text, re.M):
        q = QLocale(code)
        if q.language() != QLocale.C:
            out.append((code if "_" in code else q.name()) + ".UTF-8")
    return sorted(dict.fromkeys(out), key=name)


def available(kind=None):
    """Every locale that could be added here. Slow."""
    kind = kind or system_kind()
    if kind == "fedora":
        return parse_langpacks(output(["dnf", "-C", "-q", "list", "--all", "langpacks-*"]))
    for path in (SUPPORTED, LOCALE_GEN):
        try:
            with open(path, encoding="utf-8") as f:
                found = parse_list("".join(x for x in f if re.match(r"#?\s*[a-z]{2,3}_[A-Z]{2}", x)))
        except OSError:
            continue
        if found:
            return found
    return []


def system_kind(release="/etc/os-release"):
    """ubuntu, debian, fedora, arch or '': how a language is added."""
    try:
        with open(release, encoding="utf-8") as f:
            said = dict(x.rstrip("\n").split("=", 1) for x in f if "=" in x)
    except OSError:
        return ""
    like = f"{said.get('ID', '')} {said.get('ID_LIKE', '')}".replace('"', "").split()
    if os.path.exists("/run/ostree-booted"):
        return ""           # such a system is not changed package by package
    for kind in ("ubuntu", "debian", "fedora", "arch"):
        if kind in like and {"ubuntu": M.name == "apt", "debian": M.name == "apt", "fedora": M.name == "dnf", "arch": M.name == "pacman"}[kind]:
            return kind
    return ""


class Plan:
    """What adding a language does. command: run as administrator. packages and size: what is downloaded."""

    def __init__(self, command, packages=(), size=0, step=""):
        self.command, self.packages, self.size, self.step = command, list(packages), size, step


def parse_uris(text):
    """`apt-get -qq --print-uris install …` -> (names, bytes)."""
    found = re.findall(r"^'[^']+' (\S+?)_\S+ (\d+)", text, re.M)
    return [n for n, _ in found], sum(int(s) for _, s in found)


def spelled(code, kind):
    """The locale as the list of this system writes it, such as "bn_BD" for bn_BD.UTF-8 and "ca_ES@valencia"."""
    for path in (SUPPORTED, LOCALE_GEN) if kind == "ubuntu" else (LOCALE_GEN, SUPPORTED):
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    words = line.lstrip("# \t").split()
                    if len(words) > 1 and CODE.fullmatch(words[0]) and parse_list(line) == [code]:
                        return words[0]
        except OSError:
            continue
    return code


def plan(code, kind=None):
    """How to add the locale here, or None. Slow: asks what would be downloaded."""
    kind = kind or system_kind()
    if not CODE.fullmatch(code):
        return None
    language = code.split(".")[0].split("@")[0]
    if kind == "fedora":
        short = language if language in ("zh_CN", "zh_TW", "pt_BR") else language.split("_")[0]
        return Plan(["dnf", "install", "-y", f"langpacks-{short}"], [f"langpacks-{short} and what belongs to it"])
    if kind not in ("ubuntu", "debian", "arch"):
        return None
    packages, size = [], 0
    if kind != "arch" and system.tool("check-language-support"):
        packages = [p for p in output(["check-language-support", "-l", language]).split() if re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", p)]
    if packages:
        all_of_them, size = parse_uris(output(["apt-get", "-qq", "--print-uris", "install", *packages]))
        packages_shown = all_of_them or packages
    else:
        packages_shown = []
    if kind == "ubuntu":
        make = 'locale-gen "$1"'
    else:       # the line of the list is switched on, then all of the list is built
        make = 'sed -i "s/^#[[:space:]]*\\($1[[:space:]]\\)/\\1/" /etc/locale.gen; locale-gen'
    script = f'set -e; {make}; shift; if [ $# -gt 0 ]; then apt-get install -y "$@"; fi' if kind != "arch" else f"set -e; {make}"
    # The values go in as arguments of the script, never as part of it.
    result = Plan(["sh", "-c", script, "sh", spelled(code, kind), *packages], packages_shown, size, "The language’s formats are generated on this PC")
    return result
