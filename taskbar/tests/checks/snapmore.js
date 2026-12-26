// The layouts at the maximize button and at the top of the screen, borders shared by snapped windows, and giving back.
const {snap} = T.bar, files = 'org.gnome.Nautilus.desktop', s = St.ThemeContext.get_for_stage(global.stage).scale_factor;
await T.until(() => !Main.overview.visible);
await T.openApp(files, 1); await T.openApp(files, 2);
const [a, b] = T.app(files).get_windows();
const area = global.workspace_manager.get_active_workspace().get_work_area_for_monitor(0);
const near = (x, y) => ['x', 'y', 'width', 'height'].every(k => Math.abs(x[k] - y[k]) <= 2);
const frame = w => { const f = w.get_frame_rect(); return {x: f.x, y: f.y, width: f.width, height: f.height}; };
const part = (x, y, w, h) => ({x: area.x + area.width * x, y: area.y + area.height * y, width: area.width * w, height: area.height * h});
const is = async (w, r) => (await T.until(() => near(frame(w), r), 1500)) || frame(w);
Main.activateWindow(a); await T.wait(400);
const mutter = new Gio.Settings({schema_id: 'org.gnome.mutter'});
return await T.checks({
    'resting on the maximize button': async () => { const f = frame(a); await T.move(f.x + f.width - 60 * s, f.y + 23 * s); await T.move(f.x + f.width - 59 * s, f.y + 23 * s); const ok = await T.until(() => snap._panel, 1500); await T.wait(300); await T.shot('snap-hover'); return ok; },
    'a place lights up and is taken by a click': async () => { const z = snap._panel.zones.at(-1).button, to = snap._panel.zones.at(-1).zone; await T.move(...T.center(z)); await T.wait(200); await T.shot('snap-hover-lit'); await T.clickActor(z); return is(a, part(...to)); },
    'leaving closes it': async () => { await T.until(() => snap._assist, 1500); snap._assist?.finish(null); await T.wait(300); const f = frame(a); await T.move(f.x + f.width - 60 * s, f.y + 23 * s); await T.move(f.x + f.width - 61 * s, f.y + 22 * s); const open = await T.until(() => snap._panel, 1500); await T.move(area.width * .2, area.height * .3); return open && await T.until(() => !snap._panel, 1500); },
    'dragging to the bar at the top': async () => {
        const f = frame(a), seat = Clutter.get_default_backend().get_default_seat(), p = seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE), t = () => GLib.get_monotonic_time();
        await T.move(f.x + 300 * s, f.y + 14 * s); p.notify_button(t(), 1, Clutter.ButtonState.PRESSED); await T.wait(60);
        const to = async (x, y, n = 12) => { const [x0, y0] = global.get_pointer(); for (let i = 1; i <= n; i++) await T.move(x0 + (x - x0) * i / n, y0 + (y - y0) * i / n); };
        await to(area.width / 2, area.height * .15); await T.wait(300); await T.shot('snap-top-handle');
        const handle = !!snap._bar; await to(area.width / 2, 20 * s, 6); await T.wait(300);
        const z = snap._bar?.panel?.zones[2].button; if (!z) { p.notify_button(t(), 1, Clutter.ButtonState.RELEASED); return 'no panel'; }
        await to(...T.center(z), 6); await T.wait(300); await T.shot('snap-top-panel');
        p.notify_button(t(), 1, Clutter.ButtonState.RELEASED); await T.wait(300);
        return handle && is(a, part(0, 0, 2 / 3, 1)); },
    'then the other one next to it': async () => { await T.until(() => snap._assist, 2000); await T.clickActor(snap._assist.cards[0]); return is(b, part(2 / 3, 0, 1 / 3, 1)); },
    'moving the border moves both': async () => { await T.wait(400); Main.activateWindow(a); await T.wait(200); const x = area.width * 2 / 3;
        await T.drag(x + 3, area.height * .7, x - 200 * s, area.height * .7); await T.wait(300); const f = frame(a), g = frame(b); await T.shot('snap-border');
        return f.width < area.width * 2 / 3 - 100 && Math.abs(f.x + f.width - g.x) <= 2 && Math.abs(g.x + g.width - area.width) <= 2 || [f, g]; },
    'Alt+Tab offers the group': async () => {
        const seat = Clutter.get_default_backend().get_default_seat(), k = seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE), t = () => GLib.get_monotonic_time();
        k.notify_keyval(t(), Clutter.KEY_Alt_L, Clutter.KeyState.PRESSED); await T.key('Tab'); await T.wait(400); await T.shot('alttab-group');
        const names = Main.uiGroup.get_children().find(c => c._switcherList)?._items.map(i => i.group ? 'group' : 'window').join(); k.notify_keyval(t(), Clutter.KEY_Escape, Clutter.KeyState.PRESSED); k.notify_keyval(t(), Clutter.KEY_Escape, Clutter.KeyState.RELEASED); k.notify_keyval(t(), Clutter.KEY_Alt_L, Clutter.KeyState.RELEASED); await T.wait(300);
        return names === 'window,group,window' || names; },
    'minimizing one leaves the group': async () => { b.minimize(); await T.wait(300); return snap.groupOf(a) === null; },
    'edge tiling of GNOME is off meanwhile': () => mutter.get_boolean('edge-tiling') === false,
    'switched off: everything given back': async () => { const was = T.bar.settings.get_value('borrowed').deepUnpack(), st = T.bar.settings; st.set_boolean('snap-windows', false); await T.wait(300); const now = st.get_value('borrowed').deepUnpack(); return !T.bar.snap && 'org.gnome.mutter edge-tiling' in was && !('org.gnome.mutter edge-tiling' in now) || [was, now]; },
    'and on again': async () => { T.bar.settings.set_boolean('snap-windows', true); await T.wait(300); return !!T.bar.snap; },
    'the keys still work then': async () => { Main.activateWindow(a); await T.wait(300); await T.key('Super_L', 'z'); await T.wait(300); const ok = !!T.bar.snap._panel; await T.key('Escape'); return ok; },
});
