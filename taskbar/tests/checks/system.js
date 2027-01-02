const bar = () => T.bar._bars[0], tray = () => T.bar.tray, {statusArea} = Main.panel;
const uuid = 'win11-taskbar@azwad.local', here = GLib.getenv('WIN11_TEST_HERE');
const files = 'org.gnome.Nautilus.desktop';
const set = (schema, key, value) => {
    const s = new Gio.Settings({schema_id: schema});
    s.set_value(key, value);
};
const order = () => ['_leftBox', '_centerBox', '_rightBox'].map(b => Main.panel[b].get_children()
    .map(c => Object.keys(statusArea).find(r => statusArea[r]?.container === c)).join(' ')).join(' | ');
await T.until(() => !Main.overview.visible);
return T.checks({
    'light and dark follow the setting at once': async () => {
        const seen = [];
        for (const scheme of ['default', 'prefer-dark']) {
            T.bar.theme.interfaceSettings.set_string('color-scheme', scheme);
            await T.wait(300);
            seen.push(bar().has_style_class_name('win11-light'), bar().has_style_class_name('win11-dark'));
        }
        return seen.join() === 'true,false,false,true' || seen;
    },
    'the layout icon shows with two keyboard layouts': async () => {
        set('org.gnome.desktop.input-sources', 'sources', new GLib.Variant('a(ss)', [['xkb', 'us'], ['xkb', 'de']]));
        const ok = await T.until(() => statusArea.keyboard.visible && statusArea.keyboard.container.mapped);
        if (!ok)
            return [statusArea.keyboard.visible, statusArea.keyboard.container.mapped];
        await T.wait(400);
        await T.clickActor(statusArea.keyboard);
        const open = await T.until(() => statusArea.keyboard.menu.isOpen);
        await T.wait(300);
        await T.shot('layouts');
        await T.key('Escape');
        set('org.gnome.desktop.input-sources', 'sources', new GLib.Variant('a(ss)', [['xkb', 'us']]));
        return open && T.until(() => !statusArea.keyboard.visible);
    },
    'the tray icon of an app appears': async () => {
        Gio.Subprocess.new(['python3', `${here}/trayicon.py`], Gio.SubprocessFlags.NONE);
        return await T.until(() => tray()._hidden().some(i => i.indicator._indicator?.id === 'win11-test-app'), 8000) ||
            Object.keys(statusArea);
    },
    'and its menu opens': async () => {
        await T.wait(500);      // it may still be made anew while the app tells about itself
        const {indicator} = tray()._hidden().find(i => i.indicator._indicator?.id === 'win11-test-app');
        await T.clickActor(tray()._chevron);
        if (!await T.until(() => indicator.mapped && T.center(indicator).every(Number.isFinite)))
            return [tray()._overflow.isOpen, indicator.mapped, T.center(indicator), T.center(tray()._chevron), tray()._hidden().some(i => i.indicator === indicator)];
        await T.wait(300);
        await T.clickActor(indicator);
        const open = await T.until(() => indicator.menu.isOpen && !indicator.menu.isEmpty());
        await T.wait(300);
        await T.shot('trayicon');
        const quit = indicator.menu._getMenuItems().find(i => /Quit/.test(i.label?.text));
        await T.clickActor(quit);
        return open && await T.until(() => !tray()._hidden().some(i => i.indicator._indicator?.id === 'win11-test-app')) || [open, !!quit];
    },
    'a long menu of a hidden icon stays clear of the others': async () => {
        const names = [1, 2, 3, 4, 5, 6, 7].map(n => `win11-test-${n}`), {_overflow: flyout} = tray();
        const items = () => tray()._hidden().filter(i => names.includes(i.indicator._indicator?.id)).map(i => i.indicator);
        const apps = names.map(n => Gio.Subprocess.new(['python3', `${here}/trayicon.py`, n, '13'], Gio.SubprocessFlags.NONE));
        const all = await T.until(() => items().length === names.length, 8000);
        await T.wait(700);
        await T.clickActor(tray()._chevron);
        await T.until(() => flyout.isOpen && items().every(i => i.mapped)); await T.wait(300);
        const bad = [], rows = new Set();
        for (const indicator of items()) {
            await T.clickActor(indicator);
            await T.until(() => indicator.menu.isOpen && indicator.menu._getMenuItems().length === 13); await T.wait(350);
            const [x, y, w, h] = T.box(indicator.menu.box), [fx, fy] = T.box(flyout.box), [ix, iy, iw, ih] = T.box(indicator);
            rows.add(iy);
            if (y + h > fy || fy - y - h > 24 || ix + iw / 2 < x || ix + iw / 2 > x + w || y < 0 || ih !== 36)
                bad.push([[x, y, w, h], [fx, fy], [ix, iy, iw, ih]]);
            if (rows.size === 2 && !bad.shot) bad.shot = await T.shot('trayicon-second-row') ?? true;
            await T.key('Escape'); await T.until(() => !indicator.menu.isOpen); await T.wait(150);
            if (!flyout.isOpen) { await T.clickActor(tray()._chevron); await T.wait(400); }
        }
        apps.forEach(a => a.force_exit());
        const gone = await T.until(() => !items().length, 5000);
        if (flyout.isOpen) await T.key('Escape');
        return all && gone && rows.size >= 2 && !bad.length || [all, gone, rows.size, ...bad];
    },
    'app badge and progress': async () => {
        await T.key('Escape');
        await T.openApp(files);
        const entry = {'count': new GLib.Variant('x', 7), 'count-visible': new GLib.Variant('b', true),
            'progress': new GLib.Variant('d', 0.6), 'progress-visible': new GLib.Variant('b', true)};
        Gio.DBus.session.emit_signal(null, '/test', 'com.canonical.Unity.LauncherEntry', 'Update',
            new GLib.Variant('(sa{sv})', [`application://${files}`, entry]));
        const ok = await T.until(() => T.button(files)._badge.visible && T.button(files)._badge.text === '7' && T.button(files)._progress.visible);
        await T.shot('badge');
        return ok || T.button(files)._badge.text;
    },
    'a fullscreen window covers the bar': async () => {
        await T.openApp(files);
        const window = T.app(files).get_windows()[0];
        window.make_fullscreen();
        const hidden = await T.until(() => !bar().mapped);
        await T.key('Super_L');
        const start = await T.until(() => T.bar.start.isOpen && bar().mapped);
        await T.key('Escape');
        const again = await T.until(() => !bar().mapped);
        window.unmake_fullscreen();
        return hidden && start && again && await T.until(() => bar().mapped) || [hidden, start, again, bar().mapped];
    },
    'a maximized window stops above the bar': async () => {
        const window = T.app(files).get_windows()[0];
        T.maximize(window);
        await T.wait(600);
        const {y, height} = window.get_frame_rect();
        T.unmaximize(window);
        return y + height === T.box(bar())[1] && y === 0 || [y, height, T.box(bar())];
    },
    'locking gives the lock screen its top bar': async () => {
        Main.sessionMode.pushMode('unlock-dialog');
        const ok = await T.until(() => Main.layoutManager.panelBox.visible && T.ext(uuid).state !== 1);
        return ok && !Main.uiGroup.get_children().some(c => c.name === 'win11Taskbar') || [ok, T.ext(uuid).state];
    },
    'unlocking brings the taskbar back': async () => {
        Main.sessionMode.popMode('unlock-dialog');
        return await T.until(() => T.ext(uuid).state === 1 && T.bar._bars?.length && !Main.layoutManager.panelBox.visible &&
            tray()._items.has('quickSettings') && tray()._items.has('dateMenu'), 8000) || T.ext(uuid).state;
    },
    'other extensions stay parked through that': () =>
        global.settings.get_strv('disabled-extensions').includes('dash-to-dock@micxgx.gmail.com'),
    'reloading ten times leaves nothing behind': async () => {
        const count = () => [Main.uiGroup.get_n_children(), Main.layoutManager._trackedActors.length,
            Main.panel._rightBox.get_n_children() + Main.panel._leftBox.get_n_children() + Main.panel._centerBox.get_n_children()];
        await T.wait(3000);     // it has only just come back from the lock screen
        const before = count(), e = T.ext(uuid).stateObj, parked = e.settings.get_strv('parked');
        const orders = new Set();
        for (let i = 0; i < 10; i++) {
            e.settings?.set_strv('parked', []);     // only the taskbar itself, not the old docks
            e.disable();
            orders.add(order());
            if (!Main.layoutManager.panelBox.visible || !Main.overview.dash.visible)
                return 'top bar or dash did not come back';
            e.enable();
            await T.wait(250);
        }
        e.settings.set_strv('parked', parked);
        await T.wait(500);
        const after = count();      // one more at most: GNOME's own dock makes a label again; what stays behind comes ten times
        return after.every((n, i) => n <= before[i] + 1) && orders.size === 1 || [before, after, [...orders]];
    },
});
