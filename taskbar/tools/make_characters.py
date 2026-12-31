#!/usr/bin/env python3
"""Writes extension/data/characters.json: the emoji, kaomoji and symbols of the emoji panel.

Emoji, their names and order come from Unicode's emoji-test.txt (Debian and Ubuntu: unicode-data), further words to find
them by from the list in GTK, which is Unicode's CLDR."""
import json
import re
import subprocess
import unicodedata
from pathlib import Path

from gi.repository import GLib

OUT = Path(__file__).resolve().parent.parent / "extension/data/characters.json"
TONES = range(0x1F3FB, 0x1F400)
# As Windows sorts them. A part is a group of Unicode's, or one of its subgroups.
GROUPS = [
    ("Smiley faces and animals", "😀", ["face-", "cat-face", "monkey-face", "emotion", "animal-"]),
    ("People", "🧑", ["People & Body"]),
    ("Celebrations and objects", "🎉", ["Activities", "Objects"]),
    ("Food and plants", "🍕", ["Food & Drink", "plant-"]),
    ("Transportation and places", "🚗", ["Travel & Places"]),
    ("Symbols", "❤️", ["heart", "Symbols"]),
    ("Flags", "🏳️", ["Flags"]),
]
KAOMOJI = {
    "Classic": ":-) ;-) :-D :-P :-( :'( :-O :-/ :-| 8-) ^_^ -_- T_T O_o >_< <3 XD :3",
    "Happy": "(≧∇≦)ﾉ (´▽`ʃ♡ƪ) (*^▽^*) (￣▽￣) ヾ(≧▽≦*)o (•ω•) o(*^▽^*)┛ (‾◡◝) (^///^) (≧﹏≦) ( •̀ ω •́ )✧ ლ(╹◡╹ლ) (oﾟvﾟ)ノ (p≧w≦q) (￣y▽￣)╭",
    "Greeting": "(^_^)/ (。・∀・)ノ (ToT)/~~~ ヾ(•ω•`)o ( ﾟдﾟ)つ (づ￣3￣)づ╭❤️～ (ﾉ*･ω･)ﾉ ＼(ﾟｰﾟ＼) (o゜▽゜)o☆",
    "Acting cute": "(❁´◡`❁) (*/ω＼*) (✿◡‿◡) (●'◡'●) ʕ•ᴥ•ʔ ~(=^‥^)ノ (=￣ω￣=) ( *^-^)ρ(*╯^╰) (〃￣︶￣)人(￣︶￣〃) (～￣▽￣)～",
    "Sad": "(┬┬﹏┬┬) (T_T) (；′⌒`) (っ °Д °;)っ (;´д`)ゞ ＞︿＜ (。﹏。*) ಥ_ಥ 〒▽〒 (｡•́︿•̀｡) (ㄒoㄒ) o(TヘTo)",
    "Angry": "(╯°□°）╯︵┻━┻ ヽ(*。>Д<)o゜ (╬▔皿▔)╯ ಠ_ಠ (ノへ￣、) (｀⌒´メ) o(￣ヘ￣o＃) ┻━┻︵╰(‵□′)╯︵┻━┻ ψ(｀∇´)ψ",
    "Speechless": "¯\\_(ツ)_/¯ (→_→) (¬_¬) (。_。) (；一_一) (￣_￣|||) ... (*￣0￣)ノ (ˉ﹃ˉ) (°ー°〃) (⊙_⊙)? ┬─┬ノ(º_ºノ)",
}
SYMBOLS = {
    "General punctuation": "‘’“”‚„«»‹›–—…•·‣†‡§¶©®™°ªº¡¿‰‱′″‴※⁂‽№℠℗ˆ˜¨´¸¦",
    "Currency symbols": "€£¥¢$₹₽₩₺₫₪₦₱฿₴₵₡₲₭₸₮₼₾₿¤ƒ৳",
    "Latin symbols": "ÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÐÑÒÓÔÕÖØŒÙÚÛÜÝÞßàáâãäåæçèéêëìíîïðñòóôõöøœùúûüýþÿĀāĂăĄąĆćČčĎďĐđĒēĖėĘęĚěĞğĢģĪīĮįİıĶķĹĺĻļĽľŁłŃńŅņŇňŌōŐőŔŕŘřŚśŞşŠšŢţŤťŪūŮůŰűŲųŹźŻżŽžȘșȚț",
    "Geometric symbols": "■□▢▪▫▬▲△▴▵▶▷▸▹►▼▽▾▿◀◁◂◃◄◆◇◈◉◊○◌◎●◐◑◒◓◔◕◘◙◦◯★☆✦✧✓✔✕✖✗✘←↑→↓↔↕↖↗↘↙↩↪↵⇐⇑⇒⇓⇔⇕⟵⟶⟷",
    "Math symbols": "+−×÷=≠≈≡≤≥<>±∓∞√∛∜∑∏∫∬∮∂∆∇∅∈∉∋∩∪⊂⊃⊆⊇∧∨¬∀∃∄∴∵∝∠∥⊥⊕⊗∘⌈⌉⌊⌋¼½¾⅓⅔⅛⅜⅝⅞ℕℤℚℝℂℵℏ",
    "Supplemental symbols": "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩⅪⅫ①②③④⑤⑥⑦⑧⑨⑩♩♪♫♬♭♮♯⌘⌥⇧⌫⏎␣℃℉Ωµ",
    "Language symbols": "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩαβγδεζηθικλμνξοπρςστυφχψωАБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя",
}


def tags():
    data = subprocess.run(["gresource", "extract", "/usr/lib/x86_64-linux-gnu/libgtk-3.so.0", "/org/gtk/libgtk/emoji/en.data"], capture_output=True, check=True).stdout
    found = GLib.Variant.new_from_bytes(GLib.VariantType("a(ausasu)"), GLib.Bytes.new(data), False).unpack()
    return {name: words for _, name, words, _ in found}


def main():
    words, groups = tags(), [(title, icon, []) for title, icon, _ in GROUPS]
    group = part = ""
    known = {}
    for line in Path("/usr/share/unicode/emoji/emoji-test.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("# group: "):
            group = line[9:]
        elif line.startswith("# subgroup: "):
            part = line[12:]
        elif found := re.match(r"([0-9A-F ]+); fully-qualified +# \S+ E([\d.]+) (.+)", line):
            codes = [int(c, 16) for c in found[1].split()]
            if any(c in TONES for c in codes):
                # Only those with one and the same tone all over; then the tone goes in one place or in several.
                if len({c for c in codes if c in TONES}) == 1 and codes.count(TONES[0]):
                    base = found[3].split(":")[0]
                    if base in known:
                        known[base][2] = "".join("\0" if c in TONES else chr(c) for c in codes)
                continue
            if float(found[2]) > 15.0:
                continue        # not in the fonts of systems a year or two old
            name = found[3]
            at = next(i for i, (_, _, wants) in enumerate(GROUPS) if any(w == part or w == group or w.endswith("-") and part.startswith(w) for w in wants))
            entry = ["".join(map(chr, codes)), name + "".join(" " + w for w in words.get(name, ()) if w not in name.split()), ""]
            groups[at][2].append(entry)
            if ":" not in name:
                known[name] = entry
    emoji = [[title, icon, [e[:2] + ([e[2].replace("\0", "*")] if e[2] else []) for e in entries]] for title, icon, entries in groups]
    symbols = [[title, [[c, unicodedata.name(c, "").lower()] for c in dict.fromkeys(chars)]] for title, chars in SYMBOLS.items()]
    kaomoji = [[title, text.split(" ") if title == "Classic" else split(text)] for title, text in KAOMOJI.items()]
    OUT.write_text(json.dumps({"emoji": emoji, "kaomoji": kaomoji, "symbols": symbols}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(OUT.stat().st_size, [(t, len(e)) for t, _, e in emoji])


def split(text):
    """At the spaces that are not inside of a face."""
    out, face, depth = [], "", 0
    for word in text.split(" "):
        face = f"{face} {word}" if face else word
        depth += sum(word.count(c) for c in "(（") - sum(word.count(c) for c in ")）")
        if depth <= 0 or len(face) > 24:
            out.append(face)
            face, depth = "", 0
    return out + ([face] if face else [])


main()
