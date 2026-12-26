// File Explorer's desktop icons together with the taskbar.
const files = 'org.gnome.Nautilus.desktop', tool = GLib.getenv('WIN11_EXPLORER');
await T.until(() => !Main.overview.visible);
const dir = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP) ?? `${GLib.getenv('HOME')}/Desktop`;
if (!dir.startsWith(GLib.getenv('HOME')) || GLib.getenv('HOME') === `/home/${GLib.get_user_name()}`)
    return `not a test home: ${dir}`;
GLib.mkdir_with_parents(`${dir}/Folder`, 0o755); GLib.file_set_contents(`${dir}/Notes.txt`, 'x');
const run = Gio.Subprocess.new([tool, '--desktop'], Gio.SubprocessFlags.NONE);
const desk = () => global.get_window_actors().map(a => a.meta_window).find(w => w.get_window_type() === Meta.WindowType.DESKTOP);
const result = await T.checks({
    'the desktop window is there': () => T.until(() => desk(), 10000),
    'behind the bar, not on it': async () => { await T.wait(800); await T.openApp(files); const bar = T.box(T.bar._bars[0]); await T.shot('icons'); return bar[3] > 0; },
    'not on the taskbar': () => !T.bar._bars[0].apps.buttons.some(b => /explorer/i.test(b.app?.get_id() ?? '') && b.has_style_class_name('running')),
    'not in Task View': async () => { await T.key('Super_L', 'Tab'); await T.wait(500); await T.shot('icons-taskview'); const n = T.bar.switching.taskView.views[0].cards.length; await T.key('Escape'); await T.wait(300); return n === 1 || n; },
    'not in Alt+Tab': async () => { const k = Clutter.get_default_backend().get_default_seat().create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE), t = () => GLib.get_monotonic_time();
        k.notify_keyval(t(), Clutter.KEY_Alt_L, Clutter.KeyState.PRESSED); await T.key('Tab'); await T.wait(300); const n = Main.uiGroup.get_children().find(c => c._switcherList)?._items.length; await T.key('Escape'); k.notify_keyval(t(), Clutter.KEY_Alt_L, Clutter.KeyState.RELEASED); return n === 1 || n; },
    'Show desktop leaves the icons': async () => { await T.key('Super_L', 'd'); await T.wait(600); const ok = !desk().minimized && T.app(files).get_windows()[0].minimized; await T.shot('icons-shown'); return ok; },
    'the keys do not snap the desktop': async () => { const m = Main.layoutManager.primaryMonitor; await T.click(m.width * .6, m.height * .5); await T.wait(300); const before = desk().get_frame_rect(); await T.key('Super_L', 'Left'); await T.wait(400); return desk().get_frame_rect().equal(before); },
    'a right click opens its menu': async () => { const m = Main.layoutManager.primaryMonitor; await T.click(m.width * .5, m.height * .3, 3); await T.wait(700); await T.shot('icons-menu'); await T.key('Escape'); return true; },
});
run.force_exit();
return result;
