// The new surfaces in the light theme, for looking at.
const files = 'org.gnome.Nautilus.desktop', st = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'});
await T.until(() => !Main.overview.visible);
st.set_string('color-scheme', 'prefer-light'); await T.wait(500);
await T.openApp(files, 1); await T.openApp(files, 2); await T.openApp('org.gnome.Calculator.desktop');
const k = Clutter.get_default_backend().get_default_seat().create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
const hold = down => k.notify_keyval(GLib.get_monotonic_time(), Clutter.KEY_Alt_L, down ? Clutter.KeyState.PRESSED : Clutter.KeyState.RELEASED);
return await T.checks({
    'Alt+Tab': async () => { hold(true); await T.key('Tab'); await T.wait(400); await T.shot('light-alttab'); await T.key('Escape'); hold(false); return true; },
    'Task View': async () => { await T.wait(300); await T.key('Super_L', 'Tab'); await T.wait(500); await T.shot('light-taskview'); await T.key('Escape'); return true; },
    'layouts': async () => { await T.wait(300); Main.activateWindow(T.app(files).get_windows()[0]); await T.wait(300); await T.key('Super_L', 'z'); await T.wait(300); await T.shot('light-snap'); await T.key('1'); await T.key('1'); return true; },
    'suggestions': async () => { const ok = await T.until(() => T.bar.snap._assist, 2000); await T.wait(400); await T.shot('light-assist'); await T.key('Escape'); return ok; },
});
