const SystemActions = await import('resource:///org/gnome/shell/misc/systemActions.js');
const calc = 'org.gnome.Calculator.desktop', gedit = 'org.gnome.TextEditor.desktop';
const bar = T.bar._bars[0], {start} = T.bar, favorites = Shell.AppSystem && global.settings;
const texts = actor => {
    const out = [];
    const walk = a => {
        if (!a.visible)
            return;
        if (a.text !== undefined && a.text)
            out.push(a.text);
        a.get_children().forEach(walk);
    };
    walk(actor);
    return out;
};
const openMenus = () => Main.uiGroup.get_children()
    .filter(a => a.visible && a.style_class?.includes('win11-boxpointer') && a !== start.actor).map(a => a._delegate);
const buttonNamed = (root, name) => {
    if (root.accessible_name === name && root.visible && root.reactive)
        return root;
    for (const c of root.get_children()) {
        const hit = c.visible && buttonNamed(c, name);
        if (hit)
            return hit;
    }
    return null;
};
const pickItem = async text => {
    const menu = openMenus().at(-1);
    const item = menu?._getMenuItems().find(i => i.label?.text === text);
    if (!item)
        return menu ? menu._getMenuItems().map(i => i.label?.text ?? '-') : 'no menu';
    await T.clickActor(item);
    return true;
};
await T.until(() => !Main.overview.visible);
// Three are pinned, and the calculator is not.
const pinned = () => favorites.get_strv('favorite-apps').filter(id => T.app(id) && id !== calc);
favorites.set_strv('favorite-apps', [...new Set([...pinned(), 'org.gnome.Nautilus.desktop', gedit, 'org.gnome.Settings.desktop'])]);
await T.wait(500);
// There is no session manager in here to say whether shutting down is allowed.
const actions = SystemActions.getDefault();
actions.forceUpdate = () => {};
actions._actions.get('power-off').available = actions._actions.get('restart').available = true;
const openStart = async () => {
    if (!start.isOpen)
        await T.clickActor(bar.startButton);
    return T.until(() => start.isOpen);
};
return T.checks({
    'click opens Start': openStart,
    'Start sits above the bar, on screen': async () => {
        await T.until(() => start.box.translation_y === 0);
        const [x, y, w, h] = T.box(start.box), [, by] = T.box(bar);
        return y >= 0 && y + h <= by && x >= 0 && x + w <= global.stage.width || [x, y, w, h, by];
    },
    'Start is centred': () => {
        const [x, , w] = T.box(start.box);
        return Math.abs(x + w / 2 - global.stage.width / 2) < 3 || [x, w];
    },
    'pinned tiles are there': async () => {
        const {getAppFavorites} = await import('resource:///org/gnome/shell/ui/appFavorites.js');
        const count = start._pinnedGrid.get_children().length, pins = getAppFavorites().getFavorites().length;
        return count > 0 && count >= Math.min(12, pins) || [count, pins];
    },
    'second click closes it': async () => {
        await T.clickActor(bar.startButton);
        return await T.until(() => !start.isOpen);
    },
    'Super opens and closes it': async () => {
        await T.key('Super_L');
        const open = await T.until(() => start.isOpen);
        await T.key('Super_L');
        return open && await T.until(() => !start.isOpen) && !Main.overview.visible || [open, start.isOpen, Main.overview.visible];
    },
    'Escape closes it': async () => {
        await openStart();
        await T.key('Escape');
        return T.until(() => !start.isOpen);
    },
    'click elsewhere closes it': async () => {
        await openStart();
        await T.click(20, 200);
        return T.until(() => !start.isOpen);
    },
    'all apps are below, in groups': async () => {
        await openStart();
        const list = texts(start._apps.content);
        return list.includes('Games') || list.includes('Utilities & tools') || list;
    },
    'typing searches': async () => {
        await T.type('calcul');
        return await T.until(() => start._search._rows[0]?.result.title === 'Calculator') ||
            start._search._rows.map(r => r.result.title);
    },
    'Enter opens the best match': async () => {
        await T.key('Return');
        return await T.until(() => !start.isOpen) && await T.until(() => T.app(calc).get_windows().length === 1, 5000);
    },
    'search finds settings pages': async () => {
        // Here they are GNOME's own, whose search does not start on every system without a session. Ours are in opensettings.js.
        const there = await new Promise(resolve => Gio.DBus.session.call('org.gnome.Settings.SearchProvider', '/org/gnome/Settings/SearchProvider', 'org.gnome.Shell.SearchProvider2',
            'GetInitialResultSet', new GLib.Variant('(as)', [['sound']]), null, Gio.DBusCallFlags.NONE, 8000, null, (bus, r) => {
                try {
                    resolve(bus.call_finish(r).deepUnpack()[0].length > 0);
                } catch {
                    resolve(false);
                }
            }));
        await openStart();
        await T.type('sound');         // GNOME hides the page of Bluetooth where there is none
        const ok = await T.until(() => start._search._rows.some(r => /sound/i.test(r.result.title)));
        await T.key('Escape');
        if (!there)
            return start.isOpen;
        return ok && start.isOpen && start._entry.text === '' || start._search._rows.map(r => r.result.title);
    },
    'search finds power actions': async () => {
        await T.type('power off');
        return await T.until(() => start._search._rows.some(r => /power off/i.test(r.result.title))) ||
            start._search._rows.map(r => r.result.title);
    },
    'search does sums': async () => {
        await T.key('Escape');
        await T.type('12*12');
        return await T.until(() => start._search._rows.some(r => /144/.test(r.result.title + r.result.subtitle)), 5000) ||
            start._search._rows.map(r => r.result.title);
    },
    'nothing found says so': async () => {
        await T.key('Escape');
        await T.type('qqzzxx');
        return await T.until(() => texts(start._search._list).some(t => t.startsWith('No results')), 6000) || texts(start._search._list);
    },
    'search button opens on search': async () => {
        await T.key('Escape');
        await T.key('Escape');
        await T.until(() => !start.isOpen);
        await T.clickActor(bar._center.get_child_at_index(1));
        const ok = await T.until(() => start.isOpen && start._page === start._search.actor);
        await T.key('Escape');
        return ok;
    },
    'right-click a tile: menu, pin to taskbar': async () => {
        await openStart();
        await T.clickActor(start._pinnedGrid.get_children().find(c => c.visible), 3);
        const items = openMenus().at(-1)?._getMenuItems().map(i => i.label?.text);
        await T.key('Escape');
        return start.isOpen && items?.some(t => /taskbar$/.test(t)) && items.includes('Unpin from Start') || [start.isOpen, items];
    },
    'power menu lists shut down and restart': async () => {
        await openStart();
        await T.clickActor(buttonNamed(start.box, 'Power'));
        const items = openMenus().at(-1)?._getMenuItems().map(i => i.label?.text);
        await T.key('Escape');
        return items?.includes('Shut down') && items.includes('Restart') || items;
    },
    'account menu opens': async () => {
        await openStart();
        const account = start.box.get_last_child().get_first_child();
        await T.clickActor(account);
        const items = openMenus().at(-1)?._getMenuItems().map(i => i.label?.text);
        await T.key('Escape');
        await T.key('Escape');
        await T.until(() => !start.isOpen);
        return items?.includes('Sign out') || items;
    },
    'Win+X menu': async () => {
        await T.clickActor(bar.startButton, 3);
        const items = openMenus().at(-1)?._getMenuItems().map(i => i.label?.text ?? '-');
        await T.key('Escape');
        return ['Settings', 'Terminal', 'Task Manager', 'Run', 'Shut down or sign out'].every(i => items?.includes(i)) || items;
    },
    'Task Manager opens from both menus': async () => {
        if (!GLib.getenv('TEST_X11'))
            GLib.setenv('QT_QPA_PLATFORM', 'wayland', true);     // X11 programs cannot start in the Wayland test shell
        const sys = Shell.AppSystem.get_default();
        const app = sys.lookup_app('win11-task-manager.desktop') ?? sys.lookup_app('org.gnome.SystemMonitor.desktop');
        const [, y, , h] = T.box(bar), [lx, , lw] = T.box(bar.tray.left), [cx] = T.box(bar._center);
        for (const open of [() => T.clickActor(bar.startButton, 3), () => T.click((lx + lw + cx) / 2, y + h / 2, 3)]) {
            await open();
            const picked = await pickItem('Task Manager');
            if (picked !== true)
                return picked;
            await T.until(() => app.get_windows().length, 8000);
            if (!app.get_windows().length)
                return `${app.get_id()} has no window; running: ${sys.get_running().map(a => a.get_id())}`;
            app.get_windows().forEach(w => w.delete(global.get_current_time()));
            await T.until(() => !app.get_windows().length, 8000);
        }
        return true;
    },
    'taskbar menu': async () => {
        const [, y, , h] = T.box(bar), [lx, , lw] = T.box(bar.tray.left), [cx] = T.box(bar._center);
        await T.click((lx + lw + cx) / 2, y + h / 2, 3);
        const items = openMenus().at(-1)?._getMenuItems().map(i => i.label?.text ?? '-');
        await T.key('Escape');
        return items?.includes('Taskbar settings') || items;
    },
    'app jump list': async () => {
        await T.until(() => T.button(calc));
        await T.clickActor(T.button(calc), 3);
        const items = openMenus().at(-1)?._getMenuItems().map(i => i.label?.text ?? '-');
        return ['Calculator', 'Pin to taskbar', 'Close window'].every(i => items?.includes(i)) || items;
    },
    'pin from the jump list': async () => {
        const got = await pickItem('Pin to taskbar');
        return got === true && await T.until(() => global.settings.get_strv('favorite-apps').includes(calc)) || got;
    },
    'unpin from the jump list': async () => {
        await T.clickActor(T.button(calc), 3);
        const got = await pickItem('Unpin from taskbar');
        return got === true && await T.until(() => !global.settings.get_strv('favorite-apps').includes(calc)) || got;
    },
    'close from the jump list': async () => {
        await T.clickActor(T.button(calc), 3);
        const got = await pickItem('Close window');
        return got === true && await T.until(() => !T.button(calc)) || got;
    },
    'dragging moves a pinned app': async () => {
        const ids = global.settings.get_strv('favorite-apps');
        const [a, c] = [bar.apps.buttons[0], bar.apps.buttons[2]];
        const first = a.app.get_id(), [x, y] = T.center(a), [cx, , cw] = T.box(c);
        await T.drag(x, y, cx + cw * 0.8, y);
        const now = () => global.settings.get_strv('favorite-apps').filter(id => T.app(id));
        const ok = await T.until(() => now()[2] === first);
        const got = now().slice(0, 4);
        global.settings.set_strv('favorite-apps', ids);
        return ok || got;
    },
    'dropping a running app pins it there': async () => {
        await T.openApp(calc);
        await T.until(() => T.button(calc));
        const ids = global.settings.get_strv('favorite-apps');
        const [x, y] = T.center(T.button(calc)), [cx, , cw] = T.box(bar.apps.buttons[1]);
        await T.drag(x, y, cx + cw * 0.2, y);
        const ok = await T.until(() => global.settings.get_strv('favorite-apps')[1] === calc);
        const got = global.settings.get_strv('favorite-apps').slice(0, 3);
        global.settings.set_strv('favorite-apps', ids);
        return ok || got;
    },
    'one click goes from Start to another flyout': async () => {
        await openStart();
        await T.clickActor(Main.panel.statusArea.quickSettings);
        const ok = await T.until(() => !start.isOpen && Main.panel.statusArea.quickSettings.menu.isOpen);
        await T.clickActor(bar.startButton);
        const back = await T.until(() => start.isOpen && !Main.panel.statusArea.quickSettings.menu.isOpen);
        await T.key('Escape');
        return ok && back || [ok, back];
    },
    'everything is closed again': async () => {
        await T.wait(400);
        return Main.modalCount === 0 && openMenus().length === 0 && !start.isOpen || [Main.modalCount, openMenus().length];
    },
});
