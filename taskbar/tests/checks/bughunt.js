// Reproduces findings of the bug hunt (BUGS.md). A step that says "ok" means the bug is gone; anything else is what was seen.
const files = 'org.gnome.Nautilus.desktop', calc = 'org.gnome.Calculator.desktop';
await T.until(() => !Main.overview.visible);
await T.openApp(files, 1); await T.openApp(files, 2); await T.openApp(calc, 1);
const bar = T.bar._bars[0], row = bar.apps ?? bar._apps;
const walk = a => [a, ...a.get_children().flatMap(walk)];
const buttons = () => walk(bar).filter(a => a.constructor.name.includes('AppButton') && a.mapped);
const mouse = T.seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE), now = () => GLib.get_monotonic_time();
const press = down => mouse.notify_button(now(), 1, down ? Clutter.ButtonState.PRESSED : Clutter.ButtonState.RELEASED);
return await T.checks({
    'the drop marker goes when a drag is cancelled with Escape': async () => {
        const all = buttons(); if (all.length < 2) return `buttons: ${all.length}`;
        const from = all.at(-1), to = all[0];
        const [ax, ay] = T.center(from), [bx, by] = T.center(to); await T.move(ax, ay); press(true); await T.wait(80);
        for (let i = 1; i <= 10; i++) await T.move(ax + (bx - ax) * i / 10, ay + (by - ay) * i / 10);
        await T.wait(300);
        const host = walk(Main.uiGroup).find(a => a._marker && a._endDrag && a.visible && a._marker.visible);
        if (!host) return 'the marker never showed, so nothing was tried';
        await T.key('Escape'); await T.wait(200); press(false); await T.wait(900);
        await T.shot('bughunt-marker');
        return !host._marker.visible || 'the marker is still on screen after Escape';
    },
    'Alt+Tab drops a group that has one window left': async () => {
        const [a, b] = T.app(files).get_windows(), {snap} = T.bar;
        Main.activateWindow(a); await T.wait(300); await T.key('Super_L', 'Left'); await T.wait(600);
        await T.until(() => snap._assist, 1500); if (snap._assist) await T.clickActor(snap._assist.cards[0]); await T.wait(600);
        const k = T.seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
        const key = (v, d) => k.notify_keyval(now(), v, d ? Clutter.KeyState.PRESSED : Clutter.KeyState.RELEASED);
        key(Clutter.KEY_Alt_L, true); await T.key('Tab'); await T.wait(500);
        const popup = Main.uiGroup.get_children().find(c => c._switcherList);
        if (!popup?._items.some(i => i.group)) { key(Clutter.KEY_Alt_L, false); return `no group was offered: ${popup?._items.length}`; }
        popup._select(popup._items.findIndex(i => i.window && popup._items.some(g => g.group?.windows.includes(i.window))));
        await T.key('Delete'); await T.wait(700);
        const left = popup._items.filter(i => i.group).map(i => i.group.windows.length);
        await T.shot('bughunt-alttab');
        await T.key('Escape'); key(Clutter.KEY_Alt_L, false); await T.wait(300);
        return left.every(n => n > 1) || `a "Group" card is left holding ${left} window(s)`;
    },
    'pinning from the taskbar tells nothing about a "dash"': async () => {
        const favorites = imports => imports; void favorites;
        const {AppFavorites} = await import('resource:///org/gnome/shell/ui/appFavorites.js').then(m => ({AppFavorites: m.getAppFavorites()}));
        const seen = [];
        const id = Main.messageTray.connect('source-added', (_t, source) => source.connect('notification-added', (_s, n) => seen.push(n.title ?? n.body ?? '')));
        const was = AppFavorites.isFavorite(calc); if (was) AppFavorites.removeFavorite(calc);
        const {pin} = await import(T.ext('win11-taskbar@azwad.local').dir.get_child('lib').get_child('favorites.js').get_uri());
        await T.wait(300); Main.messageTray.getSources().forEach(s => s.destroy()); seen.length = 0; pin(calc); await T.wait(600);
        const texts = Main.messageTray.getSources().flatMap(s => s.notifications.map(n => `${n.title} ${n.body ?? ''}`));
        Main.messageTray.disconnect(id); if (!was) AppFavorites.removeFavorite(calc);
        return !texts.concat(seen).some(t => /dash/i.test(t)) || texts.concat(seen).find(t => /dash/i.test(t));
    },
    'each weekday stands above its own days': async () => {
        const dm = Main.panel.statusArea.dateMenu, calendar = dm._calendar; dm.menu.open(); await T.wait(700);
        const middle = a => a.get_transformed_position()[0] + a.width / 2;
        const headings = calendar.get_children().filter(a => a.has_style_class_name?.('calendar-day-heading'));
        const wrong = calendar._buttons.filter(b => headings.reduce((p, h) => Math.abs(middle(h) - middle(b)) < Math.abs(middle(p) - middle(b)) ? h : p).text !==
            [...GLib.DateTime.new_from_unix_local(b._date.getTime() / 1000).format('%a')].slice(0, 2).join(''));
        dm.menu.close(); await T.wait(300);
        return !wrong.length || `${wrong.length} days under another weekday`;
    },
    'the Power Mode tile is hidden or has an icon': async () => {
        const menu = Main.panel.statusArea.quickSettings.menu; menu.open(); await T.wait(700);
        const tile = walk(menu.actor).find(a => a.title === 'Power Mode' || a.title === 'Power Profiles');
        const got = tile ? [tile.visible, !!tile.icon_name, !!tile.gicon] : null; menu.close(); await T.wait(300);
        return !tile || !tile.visible || tile.icon_name || tile.gicon ? true : JSON.stringify(got);
    },
});
