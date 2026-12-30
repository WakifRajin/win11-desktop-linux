"""The keyboard options of xkb that people use. Each choice changes only its own entries of the list."""

NONE = ""
ALTERNATE = [("", "Right Alt (default)"), ("lv3:lalt_switch", "Left Alt"), ("lv3:lwin_switch", "Left Windows key"), ("lv3:rwin_switch", "Right Windows key"),
             ("lv3:menu_switch", "Menu key"), ("lv3:rctrl_switch", "Right Ctrl")]
COMPOSE = [("", "Off"), ("compose:ralt", "Right Alt"), ("compose:lwin", "Left Windows key"), ("compose:rwin", "Right Windows key"), ("compose:menu", "Menu key"),
           ("compose:rctrl", "Right Ctrl"), ("compose:caps", "Caps Lock"), ("compose:sclk", "Scroll Lock"), ("compose:prsc", "Print Screen"), ("compose:ins", "Insert")]
CAPS = [("", "Caps Lock (default)"), ("caps:none", "Nothing"), ("ctrl:nocaps", "Another Ctrl key"), ("caps:escape", "Another Esc key"), ("caps:swapescape", "Swap with Esc"),
        ("ctrl:swapcaps", "Swap with Ctrl"), ("caps:backspace", "Another Backspace key"), ("caps:super", "Another Windows key"), ("caps:shiftlock", "Shift Lock")]
# name: (choices, the beginnings of the options that belong to it)
GROUPS = {"alternate": (ALTERNATE, ("lv3:",)), "compose": (COMPOSE, ("compose:",)), "caps": (CAPS, ("caps:", "ctrl:nocaps", "ctrl:swapcaps"))}
# (option, title, text)
SWITCHES = [("shift:both_capslock", "Both Shift keys turn Caps Lock on and off", "Useful when the Caps Lock key does something else"),
            ("altwin:swap_lalt_lwin", "Swap the left Alt and Windows keys", "For keyboards made for a Mac"),
            ("numpad:mac", "The number pad always types digits", "Num Lock is not needed"),
            ("terminate:ctrl_alt_bksp", "Ctrl + Alt + Backspace ends the session", "Everything that is open is closed without saving")]


def chosen(options, group):
    choices, starts = GROUPS[group]
    mine = [o for o in options if o.startswith(starts)]
    return mine[-1] if mine else ""


def choose(options, group, value):
    """The list with this choice in place of the group's earlier one."""
    return [o for o in options if not o.startswith(GROUPS[group][1])] + ([value] if value else [])


def toggle(options, option, on):
    return [o for o in options if o != option] + ([option] if on else [])
