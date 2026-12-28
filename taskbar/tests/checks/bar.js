// Other extensions step aside after login, and the bar may be made anew by that.
await T.wait(2500); await T.until(() => T.bar?._bars[0]?.width > 0 && T.bar._bars[0].mapped);
const calc = 'org.gnome.Calculator.desktop', files = 'org.gnome.Nautilus.desktop';
const bar = T.bar._bars[0], {preview} = bar, monitor = Main.layoutManager.primaryMonitor;
const focused = () => Shell.WindowTracker.get_default().focus_app?.get_id();
const park = () => T.move(monitor.x + monitor.width / 2, monitor.y + 20);
return T.checks({
    'overview closes by itself after login': () => T.until(() => !Main.overview.visible),
    'top bar is hidden': () => !Main.layoutManager.panelBox.visible,
    'bar is at the bottom, full width': () => {
        const [x, y, w, h] = T.box(bar);
        return x === monitor.x && w === monitor.width && y + h === monitor.y + monitor.height || T.box(bar);
    },
    'windows keep clear of the bar': () => {
        const area = Main.layoutManager.getWorkAreaForMonitor(Main.layoutManager.primaryIndex);
        return area.y === monitor.y && area.y + area.height === T.box(bar)[1] || [area.y, area.height];
    },
    'buttons have the right size': () => {
        const s = (bar.height / 48), sizes = [bar.startButton, bar.apps.buttons[0]].map(b => T.box(b)[2] / s);
        const icon = T.box(bar.apps.buttons[0]._iconBin.child)[3] / s, chevron = T.box(bar.tray._chevron)[2] / s;
        // On a small screen the app icons move closer together.
        const tight = monitor.width / s < 1200;
        return sizes[0] === 44 && (tight ? sizes[1] >= 26 : sizes[1] === 44) && icon === 24 && (chevron === 32 || !bar.tray._chevron.visible) || [s, sizes, icon, chevron];
    },
    'icons are centred': () => {
        const [x, , w] = T.box(bar._center), [lx, , lw] = T.box(bar.tray.left);
        if (x - lx - lw < 20)       // no room: they start right after what is at the left
            return true;
        return Math.abs(x + w / 2 - monitor.x - monitor.width / 2) <= 1 || T.box(bar._center);
    },
    'nothing overlaps': () => {
        const [lx, , lw] = T.box(bar.tray.left), [cx, , cw] = T.box(bar._center), [rx] = T.box(bar.tray.actor);
        return lx + lw <= cx && cx + cw <= rx || [lx + lw, cx, cx + cw, rx];
    },
    'pinned apps are the favourites': () => {
        const ids = global.settings.get_strv('favorite-apps').filter(id => T.app(id));
        const got = bar.apps.buttons.map(b => b.app.get_id()).slice(0, ids.length);
        return JSON.stringify(ids) === JSON.stringify(got) || got;
    },
    'an opened app appears': async () => {
        await T.openApp(calc);
        return await T.until(() => T.button(calc)?.has_style_class_name('running'));
    },
    'its indicator shows it is active': () => T.until(() => T.button(calc).has_style_class_name('active')),
    'click minimizes the active window': async () => {
        await T.clickActor(T.button(calc));
        return T.until(() => T.app(calc).get_windows()[0].minimized);
    },
    'click brings it back': async () => {
        await T.clickActor(T.button(calc));
        return await T.until(() => !T.app(calc).get_windows()[0].minimized && focused() === calc) || focused();
    },
    'click focuses another app': async () => {
        await T.openApp(files, 1);
        await T.until(() => focused() === files);
        await T.clickActor(T.button(calc));
        return await T.until(() => focused() === calc) || focused();
    },
    'hover shows a preview': async () => {
        await park();
        await T.move(...T.center(T.button(files)));
        return await T.until(() => preview.visible && preview.owner === T.button(files)) || preview.visible;
    },
    'preview is above the bar and on screen': async () => {
        await T.wait(300);
        const [x, y, w, h] = T.box(preview.actor);
        return x >= monitor.x && x + w <= monitor.x + monitor.width && y + h <= T.box(bar)[1] && y > 0 || [x, y, w, h];
    },
    'preview goes away': async () => {
        await park();
        return T.until(() => !preview.visible);
    },
    'two windows: click lists both': async () => {
        await T.openApp(files, 2);
        await park();
        await T.clickActor(T.button(files));
        return await T.until(() => preview.visible && preview.cards.length === 2) || preview.cards.length;
    },
    'picking one focuses it': async () => {
        const card = preview.cards[0], window = card._window;
        await T.clickActor(card);
        const clicked = !preview.visible;     // at once, not because the pointer left
        return clicked && await T.until(() => window.has_focus());
    },
    'ctrl+click goes round the windows': async () => {
        const before = global.display.focus_window;
        T.button(files).activate(true);
        return T.until(() => focused() === files && global.display.focus_window !== before);
    },
    'x on a preview closes that window': async () => {
        await park();
        await T.clickActor(T.button(files));
        await T.until(() => preview.visible);
        const card = preview.cards[1];
        const close = card.child.get_child_at_index(0).get_last_child();
        await T.clickActor(close);
        const ok = await T.until(() => T.app(files).get_windows().length === 1);
        await park();
        await T.wait(400);
        return ok || T.app(files).get_windows().length;
    },
    'show desktop hides everything': async () => {
        await T.clickActor(bar.tray._desktop);
        return T.until(() => global.workspace_manager.get_active_workspace().list_windows()
            .filter(w => !w.skip_taskbar).every(w => w.minimized));
    },
    'and brings it back': async () => {
        await T.clickActor(bar.tray._desktop);
        return T.until(() => global.workspace_manager.get_active_workspace().list_windows()
            .filter(w => !w.skip_taskbar).every(w => !w.minimized));
    },
    'Super+D does the same': async () => {
        await T.key('Super_L', 'd');
        const all = () => global.workspace_manager.get_active_workspace().list_windows().filter(w => !w.skip_taskbar);
        const hidden = await T.until(() => all().every(w => w.minimized));
        await T.key('Super_L', 'd');
        return hidden && await T.until(() => all().every(w => !w.minimized)) || [hidden, all().map(w => w.minimized)];
    },
    'task view opens and closes': async () => {
        await T.clickActor(bar.taskViewButton);
        const open = await T.until(() => T.bar.switching.taskView.isOpen);
        await T.clickActor(bar.taskViewButton);
        return open && await T.until(() => !T.bar.switching.taskView.isOpen) || open;
    },
    'without it, the overview': async () => {
        T.bar.settings.set_boolean('task-view', false);
        await T.clickActor(bar._center.get_child_at_index(2));
        const open = await T.until(() => Main.overview.visible && !Main.overview.animationInProgress);
        await T.clickActor(bar._center.get_child_at_index(2));
        T.bar.settings.reset('task-view');
        return open && await T.until(() => !Main.overview.visible) || open;
    },
});
