// Shaking a window, the combinations with the Windows key, quick minimizing, and Alt+Tab on the display in use.
const keys = T.seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
const mouse = T.seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
const now = () => GLib.get_monotonic_time(), {PRESSED, RELEASED} = Clutter.KeyState;
const press = async (...names) => {
    const syms = names.map(n => Clutter[`KEY_${n}`]);
    for (const k of syms) { keys.notify_keyval(now(), k, PRESSED); await T.wait(20); }
    for (const k of syms.reverse()) { keys.notify_keyval(now(), k, RELEASED); await T.wait(20); }
    await T.wait(500);
};
const P = GLib.getenv('WIN11_EXPLORER').replace('file-explorer/file-explorer', '');
const second = Main.layoutManager.monitors[1], area = Main.panel.statusArea, wins = [];
await T.until(() => !Main.overview.visible);
for (const [app, arg] of [['file-explorer/file-explorer', '/usr'], ['file-explorer/file-explorer', '/etc'], ['settings/settings', 'display']]) {
    const before = global.display.list_all_windows().length;
    Gio.Subprocess.new([P + app, arg], Gio.SubprocessFlags.NONE);
    await T.until(() => global.display.list_all_windows().length > before && global.display.focus_window && !wins.includes(global.display.focus_window), 8000);
    await T.wait(700); wins.push(global.display.focus_window);
}
const [a, b, c] = wins, shown = () => wins.map(w => w.minimized ? '-' : '+').join('');
const shake = async (times, reach = 90, pause = 9) => {
    const r = c.get_frame_rect(); let x = r.x + 420, y = r.y + 12;
    await T.move(x, y); mouse.notify_button(now(), Clutter.BUTTON_PRIMARY, Clutter.ButtonState.PRESSED); await T.wait(60);
    for (let i = 0; i < times; i++) for (let k = 0; k < 10; k++) { x += (i % 2 ? -1 : 1) * reach / 10; mouse.notify_absolute_motion(now(), x, y); await T.wait(pause); }
    await T.wait(80); mouse.notify_button(now(), Clutter.BUTTON_PRIMARY, Clutter.ButtonState.RELEASED); await T.wait(600);
    return shown();
};
// A busy computer may pass the moves on too slowly for a shake: then once more.
const shaken = async wanted => { for (let i = 0; i < 4 && shown() !== wanted; i++) await shake(7); return shown() === wanted || shown(); };
const longest = async fn => { let most = 0; const id = global.window_manager.connect_after('minimize', (_w, actor) => (most = Math.max(most, actor.get_transition('opacity')?.duration ?? 0))); fn(); await T.wait(500); global.window_manager.disconnect(id); return most; };
const switcher = async () => {
    keys.notify_keyval(now(), Clutter.KEY_Alt_L, PRESSED); await T.wait(20); await T.key('Tab'); await T.wait(300);
    const list = Main.uiGroup.get_children().find(k => k._switcherList)?._switcherList, [x, y] = list?.get_transformed_position() ?? [-1, -1];
    const r = {x, y, width: list?.width, height: list?.height, seen: list?.get_parent().opacity};
    await T.key('Escape'); keys.notify_keyval(now(), Clutter.KEY_Alt_L, RELEASED); await T.wait(300); return r;
};
const inside = (r, m) => r.x >= m.x && r.y >= m.y && r.x + r.width <= m.x + m.width && r.y + r.height <= m.y + m.height && r.seen === 255 || [r, m.x, m.width];
const free = (schema, key) => new Gio.Settings({schema_id: schema}).get_strv(key).join();
const result = await T.checks({
    'three windows': () => shown() === '+++' || shown(),
    'moving a window about is no shake': async () => (await shake(2)) === '+++' || shown(),
    'nor is going back and forth slowly': async () => (await shake(5, 90, 40)) === '+++' || shown(),
    'shaking leaves only that window': () => shaken('--+'),
    'and again brings the others back': () => shaken('+++'),
    'with that window still in front': () => global.display.sort_windows_by_stacking(wins).at(-1) === c,
    'switched off nothing happens': async () => { T.bar.settings.set_boolean('shake-to-minimize', false); const r = await shake(7); T.bar.settings.reset('shake-to-minimize'); return r === '+++' || r; },
    'Super+Home': async () => { await press('Super_L', 'Home'); return shown() === '--+' || shown(); },
    'Super+Home again': async () => { await press('Super_L', 'Home'); return shown() === '+++' || shown(); },
    'Super+M': async () => { await press('Super_L', 'm'); return shown() === '---' || shown(); },
    'Super+M once more keeps them away': async () => { await press('Super_L', 'm'); return shown() === '---' || shown(); },
    'Super+Shift+M': async () => { await press('Super_L', 'Shift_L', 'm'); return shown() === '+++' || shown(); },
    'Super+D and back': async () => { await press('Super_L', 'd'); const r = shown(); await press('Super_L', 'd'); return r + shown() === '---+++' || r + shown(); },
    'Super+A': async () => { await press('Super_L', 'a'); const open = area.quickSettings.menu.isOpen; await press('Super_L', 'a'); return open && !area.quickSettings.menu.isOpen || [open, area.quickSettings.menu.isOpen]; },
    'Super+N': async () => { await press('Super_L', 'n'); const open = area.dateMenu.menu.isOpen; await press('Super_L', 'n'); return open && !area.dateMenu.menu.isOpen || [open, area.dateMenu.menu.isOpen]; },
    'Super+S': async () => { await press('Super_L', 's'); const open = T.bar.start.isOpen; await press('Super_L', 's'); return open && !T.bar.start.isOpen || [open, T.bar.start.isOpen]; },
    'Super+X': async () => { const n = Main.modalCount; await press('Super_L', 'x'); const more = Main.modalCount; await T.key('Escape'); await T.wait(400); return more > n && Main.modalCount === n || [n, more, Main.modalCount]; },
    'Super+R': async () => { await press('Super_L', 'r'); const open = T.bar.run.box?.isOpen; await T.key('Escape'); await T.wait(400); return open && !T.bar.run.box.isOpen || open; },
    'Super+Shift+S': async () => { await press('Super_L', 'Shift_L', 's'); await T.wait(500); const open = Main.screenshotUI.visible; await T.key('Escape'); await T.wait(500); return open && !Main.screenshotUI.visible || open; },
    'Start only opens for Super alone': () => !T.bar.start.isOpen,
    'GNOME keeps its other keys': () => free('org.gnome.shell.keybindings', 'toggle-message-tray') === '<Super>v' || free('org.gnome.shell.keybindings', 'toggle-message-tray'),
    'switched off they are GNOME\'s': async () => { T.bar.settings.set_boolean('windows-keys', false); await T.wait(300); const r = free('org.gnome.shell.keybindings', 'toggle-quick-settings'); T.bar.settings.reset('windows-keys'); await T.wait(300); return r === '<Super>s' && free('org.gnome.shell.keybindings', 'toggle-quick-settings') === '' || r; },
    'minimizing is quick': async () => { const ms = await longest(() => a.minimize()); a.unminimize(); await T.wait(400); return ms > 0 && ms <= 200 || ms; },
    'Alt+Tab on the main display': async () => { Main.activateWindow(c); await T.wait(300); return inside(await switcher(), Main.layoutManager.monitors[c.get_monitor()]); },
    'Alt+Tab on the second display': async () => { if (!second) return true; c.move_to_monitor(1); await T.wait(500); Main.activateWindow(c); await T.wait(300); return inside(await switcher(), second); },
    'Super+Tab with the window there': async () => { await press('Super_L', 'Tab'); const open = T.bar.switching.taskView.views?.length > 0; await T.shot('taskview2'); await press('Super_L', 'Tab'); return open || open; },
});
wins.forEach(w => w.delete(global.get_current_time()));
return result;
