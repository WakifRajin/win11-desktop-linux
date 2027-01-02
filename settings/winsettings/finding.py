"""Finding settings: what there is to find, and what fits the words that were typed. Start asks for the same list.

catalog.ITEMS has the rows people look for most, with other words for them. rows.json has all rows (tests/make_index.py writes it).
"""
import difflib
import json
import os
import re
import unicodedata

from . import catalog, keys

# Said along with what is really looked for.
FILLER = set("a an the to of for in on off is are do i my me how where what can setting settings option options change set turn switch enable disable configure adjust manage".split())
# One spelling for both sides of the ocean.
SPELLING = [(re.compile(a), b) for a, b in ((r"colour", "color"), (r"centre", "center"), (r"grey", "gray"), (r"favourite", "favorite"), (r"behaviour", "behavior"),
                                             (r"licence", "license"), (r"(custom|personal|minim|maxim|organ|synchron|optim|recogn)is", r"\1iz"))]
_all = None


def plain(text):
    text = "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c)).replace("’", "").replace("'", "")
    for a, b in SPELLING:
        text = a.sub(b, text)
    return text


def words(text):
    """The words of a text. What is written with a hyphen counts both ways: Wi-Fi, wi fi, wifi."""
    out = []
    for w in plain(text).split():
        parts = [p for p in re.split(r"[^\w%]+", w) if p]
        out += parts + (["".join(parts)] if len(parts) > 1 and "-" in w else [])
    return out


def slug(title):
    """A title for the command line: display#multiple-displays."""
    return "-".join(p for p in re.split(r"[^a-z0-9]+", plain(title)) if p)


def split(name):
    """(page id or None, row or "") of what Settings is asked to open."""
    if not name:
        return None, ""
    page, _, row = name.partition("#")
    page = catalog.resolve(page)
    return page, row if page else ""


class Entry:
    def __init__(self, page, row, shown, more="", text="", listed=True):
        """row: the title of the row to go to, None for the page. listed: one of those people look for most."""
        self.page, self.row, self.shown, self.listed = page, row, shown, listed
        self.more, self.text = more, text
        way = [x for x in catalog.parents(page) if row or x != page]
        self.where = " › ".join(catalog.title(x) for x in way) or "Settings"
        self.name = words(shown)
        self.near = self.name + words(more) + words(self.where)
        self.far = self.near + words(text)
        self.whole = " ".join(self.near)


def entries():
    """All pages and rows, each once."""
    global _all
    if _all is None:
        out = [Entry(p, None, catalog.PAGES[p][0], catalog.WORDS.get(p, "")) for p in catalog.PAGES]
        pages = {e.shown.casefold(): e for e in out}
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "rows.json"), encoding="utf-8") as f:
            rows = [(p, catalog.here(p, t), text, catalog.here(p, heading) or "") for p, t, text, heading in json.load(f)]
        every = {(p, t.casefold()): (t, text, heading) for p, t, text, heading in rows if t}
        lacking = {t for t in catalog.NEWER} - {t for _, t, _ in catalog.items()}
        for title in keys.lacking():
            every.pop(("shortcuts", title.casefold()), None)
        for page, title, more in catalog.items():
            _, text, heading = every.pop((page, catalog.ROWS.get(title, title).casefold()), ("", "", ""))
            every.pop((page, title.casefold()), None)
            if title.casefold() in pages:       # the page with this very name says it all, but may be found by these words too
                e = pages[title.casefold()]
                out[out.index(e)] = pages[title.casefold()] = Entry(e.page, None, e.shown, f"{e.more} {more}", e.text)
            else:
                out.append(Entry(page, catalog.ROWS.get(title, title), title, f"{more} {heading} {catalog.ROWS.get(title, '')}", text, page != "troubleshoot"))
        # Lines that belong to something this version of GNOME lacks go with it.
        out += [Entry(p, t, t, heading, text, False) for (p, _), (t, text, heading) in every.items() if t not in lacking and heading not in lacking]
        _all = out
    return _all


def _rank(e, asked, typed):
    """How well it fits, smaller is better, or None."""
    def all_in(where):
        return all(any(x.startswith(w) for x in where) for w in asked)
    if all_in(e.name):
        shown = " ".join(e.name)
        return 0 if shown == typed else 1 if shown.startswith(typed) or plain(e.shown).startswith(typed) else 2
    if all_in(e.near):
        return 3
    if all_in(e.far):
        return 4
    return 5 if all(len(w) > 3 and w in e.whole or any(x.startswith(w) for x in e.far) for w in asked) else None


def _look(asked):
    typed, found = " ".join(asked), []
    for e in entries():
        rank = _rank(e, asked, typed)
        if rank is not None:
            if rank < 3 and not e.listed:
                rank += 3       # "Desktop" is also a line of Storage: what is meant more often comes first
            found.append((rank, 0 if e.row is None else 1, 0 if e.listed else 1, len(e.shown), e))
    return [f[-1] for f in sorted(found, key=lambda f: f[:4])]


def _meant(asked):
    """The words with what was mistyped put right, or None."""
    known = {w for e in entries() for w in e.near if len(w) > 3}
    out = []
    for w in asked:
        if any(k.startswith(w) for k in known):
            out.append(w)
            continue
        near = difflib.get_close_matches(w, known, 1, .75) if len(w) > 3 else []
        if not near:
            return None
        out += near
    return out


def search(text, most=40):
    """Best matches first: (page, row title or None, shown title)."""
    typed = plain(text)
    # "wi-fi" is one word if there is such a one, and else two.
    return _search(re.sub(r"(?<=\w)-(?=\w)", "", typed))[:most] or _search(typed)[:most]


def _search(typed):
    asked = [p for p in re.split(r"[^\w%]+", typed) if p]
    if not asked:
        return []
    tight = [w for w in asked if w not in FILLER]
    # With all words first: "Turn on" and "Desktop options" are names too.
    found = _look(asked)
    if tight and tight != asked:
        found += [e for e in _look(tight) if e not in found]
    if not found and len(asked) < 9:
        meant = _meant(tight or asked)
        found = _look(meant) if meant else []
    return [(e.page, e.row, e.shown) for e in found]


def entries_json():
    """For Start: [what to open, title, other words to find it by, where it is]. It looks for words that begin as typed."""
    out = []
    for e in entries():
        # Its own way of splitting leaves "dial-up" in one piece and knows nothing of fillers or of spelling.
        # Without where it is: short names on a page would come before the page.
        extra = " ".join(dict.fromkeys(e.name + words(e.more) + words(e.text)))
        extra += "".join(" " + b for a, b in (("color", "colour"), ("center", "centre"), ("gray", "grey"), ("personaliz", "personalisation")) if a in extra)
        out.append([e.page + (f"#{slug(e.row)}" if e.row else ""), e.shown, f"{extra} settings", e.where])
    return json.dumps(out)
