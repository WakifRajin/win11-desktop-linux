// Switched off, GNOME's own settings and the tiling extension are as they were.
const id = 'win11-taskbar@azwad.local', tiling = 'tilingshell@ferrarodomenico.com';
await T.until(() => !Main.overview.visible);
const st = T.bar.settings, was = st.get_value('borrowed').deepUnpack();
const now = name => { const [schema, key] = name.split(' '); return new Gio.Settings({schema_id: schema}).get_user_value(key)?.print(true) ?? ''; };
return await T.checks({
    'some are borrowed': () => Object.keys(was).length >= 3 || was,
    'and differ meanwhile': () => Object.entries(was).some(([k, v]) => now(k) !== v),
    'the tiling extension is paused': () => !T.ext(tiling) || T.ext(tiling).state !== 1,
    'switched off': async () => { Main.extensionManager.disableExtension(id); return T.until(() => T.ext(id).state !== 1); },
    'all as before': async () => (await T.until(() => Object.entries(was).every(([k, v]) => now(k) === v), 4000)) || Object.entries(was).map(([k, v]) => [k, v, now(k)]),
    'the tiling extension is back': () => !T.ext(tiling) || T.until(() => T.ext(tiling).state === 1, 8000),
    'Alt+Tab is GNOME\'s again': async () => { const k = T.seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE), t = () => GLib.get_monotonic_time();
        await T.openApp('org.gnome.Calculator.desktop'); await T.until(() => global.display.focus_window, 5000); await T.wait(300); k.notify_keyval(t(), Clutter.KEY_Alt_L, Clutter.KeyState.PRESSED); await T.key('Tab'); await T.wait(400); const p = Main.uiGroup.get_children().find(c => c._switcherList); const ours = !!p?._switcherList.cards; await T.key('Escape'); k.notify_keyval(t(), Clutter.KEY_Alt_L, Clutter.KeyState.RELEASED); return !!p && !ours || [!!p, ours, global.display.focus_window?.title, Main.modalCount, Main.overview.visible]; },
});
