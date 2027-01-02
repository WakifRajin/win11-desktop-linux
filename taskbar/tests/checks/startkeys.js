// Shortcuts while Start, or another menu of the desktop, is open: it closes, and the shortcut does what it always does.
const P = GLib.getenv('WIN11_EXPLORER').replace('file-explorer/file-explorer', '');
const {start} = T.bar, area = Main.panel.statusArea, runs = [];
if (GLib.getenv('HOME') === `/home/${GLib.get_user_name()}`)
    return 'not a test home';
await T.until(() => !Main.overview.visible);
const wins = () => global.display.list_all_windows().filter(w => w.window_type === Meta.WindowType.NORMAL && !w.skip_taskbar);
for (const folder of ['/usr', '/etc']) {
    const n = wins().length;
    runs.push(Gio.Subprocess.new([`${P}file-explorer/file-explorer`, folder], Gio.SubprocessFlags.NONE));
    await T.until(() => wins().length > n && global.display.focus_window, 9000); await T.wait(900);
}
const all = wins(), front = global.display.focus_window, shown = () => all.map(w => w.minimized ? '-' : '+').join('');
const openStart = async () => { await T.key('Super_L'); await T.until(() => start.isOpen, 1500); await T.wait(350); return start.isOpen; };
const closed = () => T.until(() => !start.isOpen && Main.modalCount === 0, 1500);
const keys = T.seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE), now = () => GLib.get_monotonic_time();
const altTab = async () => {
    keys.notify_keyval(now(), Clutter.KEY_Alt_L, Clutter.KeyState.PRESSED); await T.key('Tab');
    const ok = await T.until(() => Main.uiGroup.get_children().some(c => c._switcherList), 1500);
    await T.key('Escape'); keys.notify_keyval(now(), Clutter.KEY_Alt_L, Clutter.KeyState.RELEASED); await T.wait(500); return !!ok;
};
const actions = {
    'Super+D': async () => { await T.key('Super_L', 'd'); await T.wait(500); const r = shown(); await T.key('Super_L', 'd'); await T.wait(500); return r + shown() === '--++' || r + shown(); },
    'Super+Up': async () => { await T.key('Super_L', 'Up'); await T.wait(600); return front.get_frame_rect().y <= Main.layoutManager.primaryMonitor.y + 2 || front.get_frame_rect().y; },
    'Super+Left': async () => { const m = Main.layoutManager.primaryMonitor; await T.key('Super_L', 'Left'); await T.wait(700); const r = front.get_frame_rect(), ok = r.x <= m.x + 2 && Math.abs(r.width - m.width / 2) < 20; await T.key('Escape'); await T.wait(300); return ok || [r.x, r.width]; },
    'Alt+Tab': altTab,
    'Super+Tab': async () => { await T.key('Super_L', 'Tab'); const ok = await T.until(() => T.bar.switching.taskView.views?.length, 2000); await T.wait(500); await T.key('Escape'); await T.wait(600); return !!ok; },
    'Super+X': async () => { await T.key('Super_L', 'x'); await T.wait(500); const ok = !!T.bar.flyouts.activeMenu && T.bar.flyouts.activeMenu !== start; await T.key('Escape'); await T.wait(400); return ok; },
    'Super+R': async () => { await T.key('Super_L', 'r'); await T.wait(400); const s = T.bar.run.box?.isOpen; await T.key('Escape'); await T.wait(500); return s && !T.bar.run.box.isOpen || s; },
    'Super+A': async () => { await T.key('Super_L', 'a'); await T.wait(400); const ok = area.quickSettings.menu.isOpen; await T.key('Escape'); await T.wait(400); return ok; },
    'Super+Shift+S': async () => { await T.key('Super_L', 'Shift_L', 's'); await T.wait(800); const ok = Main.screenshotUI.visible; await T.key('Escape'); await T.wait(600); return ok; },
};
const checks = {'two windows': () => all.length === 2 || all.length};
for (const [name, act] of Object.entries(actions))
    checks[`Start open: ${name}`] = async () => { if (!await openStart()) return 'Start did not open'; const r = await act(); start.close(); await closed(); await T.wait(200); return r === true ? closed() : r; };
Object.assign(checks, {
    'as without Start: Super+Left': async () => { T.maximize(front); await T.wait(700); return actions['Super+Left'](); },
    'Super+Z on a maximized window': async () => { T.maximize(front); await T.wait(700); await T.key('Super_L', 'z'); await T.wait(500); const ok = !!T.bar.snap._panel; await T.key('Escape'); await T.wait(500); return ok; },
    'Start open: typing still searches': async () => { await openStart(); await T.type('set'); const ok = start._entry.text === 'set'; await T.key('Escape'); start.close(); await closed(); return ok || start._entry.text; },
    'Start open: Alt+F4 closes only Start': async () => { await openStart(); await T.key('Alt_L', 'F4'); await T.wait(500); const was = start.isOpen, ok = !was && wins().length === 2; start.close(); await T.wait(300); return ok || [was, wins().length, new Gio.Settings({schema_id: 'org.gnome.desktop.wm.keybindings'}).get_strv('close')]; },
    'Start open: Super closes it': async () => { await openStart(); await T.key('Super_L'); return closed(); },
    'calendar open: Super+D': async () => { area.dateMenu.menu.open(); await T.wait(500); const r = await actions['Super+D'](); return area.dateMenu.menu.isOpen ? 'still open' : r; },
    'quick settings open: Alt+Tab': async () => { area.quickSettings.menu.open(); await T.wait(500); const r = await altTab(); return area.quickSettings.menu.isOpen ? 'still open' : r; },
    ...Object.fromEntries(['quickSettings', 'dateMenu'].map(name => [`${name} open: Super opens Start instead`, async () => {
        await T.clickActor(area[name]); if (!await T.until(() => area[name].menu.isOpen, 1500)) return 'it did not open';
        await T.wait(400); await T.key('Super_L'); await T.wait(600);
        const r = [area[name].menu.isOpen, start.isOpen]; await T.key('Super_L');
        return !r[0] && r[1] && closed() || r;
    }])),
    'menu of a taskbar button open: Super+D': async () => { await T.clickActor(T.bar._bars[0].startButton, 3); await T.wait(500); const n = Main.modalCount; const r = await actions['Super+D'](); return n === 1 ? r : `modal ${n}`; },
    'nothing keeps hold of the keys': () => Main.modalCount === 0 || Main.modalCount,
});
const result = await T.checks(checks);
runs.forEach(p => p.force_exit());
return result;
