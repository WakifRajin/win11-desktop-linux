"""Starting the PC into its firmware or boot menu through logind, and what helps to go back: restore programs and older kernels. No Qt."""
import glob
import os
import shutil

LOGIN = ("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager")
MENU_WAIT = 30 * 1000000            # how long the boot menu waits, in microseconds
MENU_UNSET = 2 ** 64 - 1            # takes the request for the boot menu back

# kind: (the question logind answers, the method that sets the request, its type, on, off)
KINDS = {"firmware": ("CanRebootToFirmwareSetup", "SetRebootToFirmwareSetup", "(b)", True, False),
         "menu": ("CanRebootToBootLoaderMenu", "SetRebootToBootLoaderMenu", "(t)", MENU_WAIT, MENU_UNSET)}


def possible(answer):
    """logind says yes, challenge (with a password), no or na."""
    return answer in ("yes", "challenge")


# Only programs with a window can be opened from here: (title, what it is, programs in the order they are preferred)
RESTORE = (("Timeshift", "Go back to an earlier snapshot of the system", ("timeshift-launcher", "timeshift-gtk")),
           ("Btrfs Assistant", "Snapshots of a Btrfs system", ("btrfs-assistant-launcher", "btrfs-assistant")),
           ("Snapper", "Snapshots of the system", ("snapper-gui",)),
           ("Backups (Déjà Dup)", "Restore your files from a backup", ("deja-dup",)))


def restore_programs(has=shutil.which):
    found = []
    for title, text, programs in RESTORE:
        program = next((p for p in programs if has(p)), None)
        if program:
            found.append((title, text, program))
    return found


def _version_key(version):
    out, number = [], ""
    for c in version + " ":
        if c.isdigit():
            number += c
        else:
            if number:
                out.append(int(number))
                number = ""
    return out


def kernels(boot="/boot", modules="/usr/lib/modules"):
    """The versions that can be started, newest first. A folder of modules alone may be left over from a removed one."""
    found = {os.path.basename(p)[len("vmlinuz-"):] for p in glob.glob(os.path.join(boot, "vmlinuz-[0-9]*"))}
    found |= {os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(modules, "*", "vmlinuz"))}
    if not found:           # /boot may be closed to ordinary users
        found = {os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(modules, "*", "modules.dep"))}
    return sorted((v for v in found if "rescue" not in v), key=_version_key, reverse=True)
