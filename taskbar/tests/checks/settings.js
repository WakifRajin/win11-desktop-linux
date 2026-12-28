// The settings window, what each setting does, and the list for many windows.
const files = 'org.gnome.Nautilus.desktop';
const {settings} = T.bar, one = () => T.bar._bars[0];
const monitor = Main.layoutManager.primaryMonitor;
const find = () => global.get_window_actors().map(a => a.meta_window).find(w => w.title === 'Windows 11 Taskbar');
const at = (right, y) => { const r = find().get_frame_rect(), scale = r.width / 620; return [right < 0 ? r.x + r.width + right * scale : r.x + right * scale, r.y + y * scale]; };
return T.checks({
    'the settings window opens': async () => {
        await T.until(() => !Main.overview.visible);
        await T.wait(1500);
        T.bar.openPreferences();
        await T.until(find, 10000);
        await T.wait(2500);
        return !!find();
    },
    'its search switch hides and shows the button': async () => {
        await T.click(...at(-84, 192));
        const hidden = await T.until(() => !one().searchButton.visible);
        await T.click(...at(-84, 192));
        return hidden && await T.until(() => one().searchButton.visible) || [hidden, settings.get_boolean('show-search')];
    },
    'the rest of the window': async () => {
        await T.scroll(...at(310, 400), 90);
        await T.wait(500);
        await T.shot('prefs-end');
        await T.shot('settings-end');
        return true;
    },
    'left alignment and back': async () => {
        settings.set_string('alignment', 'left');
        await T.wait(400);
        const [x] = T.box(one()._center), left = T.box(one().tray.left);
        await T.clickActor(one().startButton);
        await T.until(() => T.bar.start.box.translation_y === 0);
        const [sx] = T.box(T.bar.start.box);
        await T.shot('left');
        await T.key('Escape');
        settings.set_string('alignment', 'center');
        await T.wait(400);
        const [cx, , cw] = T.box(one()._center);
        return x < monitor.x + monitor.width / 4 && sx < monitor.x + monitor.width / 8 &&
            Math.abs(cx + cw / 2 - monitor.x - monitor.width / 2) <= 1 || [x, left, sx, cx, cw];
    },
    'without task view': async () => {
        settings.set_boolean('show-task-view', false);
        await T.wait(300);
        const hidden = !one().taskViewButton.visible;
        settings.reset('show-task-view');
        await T.wait(300);
        return hidden && one().taskViewButton.visible;
    },
    'Super key opens the overview when asked to': async () => {
        settings.set_boolean('super-opens-start', false);
        await T.wait(200);
        await T.key('Super_L');
        const overview = await T.until(() => Main.overview.visible), start = T.bar.start.isOpen;
        Main.overview.hide();
        await T.until(() => !Main.overview.visible);
        settings.reset('super-opens-start');
        await T.wait(300);
        await T.key('Super_L');
        const again = await T.until(() => T.bar.start.isOpen);
        await T.key('Escape');
        return overview && !start && again && !Main.overview.visible || [overview, start, again];
    },
    'notifications at the top and back': async () => {
        const tray = Main.messageTray;
        const align = () => [tray._bannerBin.x_align, tray._bannerBin.y_align];
        const corner = align();
        settings.set_boolean('banners-bottom-right', false);
        await T.wait(200);
        const top = align();
        settings.reset('banners-bottom-right');
        await T.wait(200);
        return `${top}` !== `${corner}` && `${align()}` === `${corner}` || [corner, top, align()];
    },
    'an icon moves onto the bar and back': async () => {
        if (!Main.panel.statusArea['clipboardIndicator']) {        // a stand-in, where there is no such extension
            const {Button} = await import('resource:///org/gnome/shell/ui/panelMenu.js'), button = new Button(0.5, 'Stand-in');
            button.add_child(new St.Icon({icon_name: 'edit-paste-symbolic', style_class: 'system-status-icon'}));
            Main.panel.addToStatusArea('clipboardIndicator', button);
            await T.wait(600);
        }
        const vitals = Main.panel.statusArea['vitalsMenu'], clip = Main.panel.statusArea['clipboardIndicator'];
        const onBar = a => one().tray.actor.contains(a.container);
        const before = onBar(clip);
        settings.set_strv('tray-visible', ['clipboardIndicator']);
        await T.wait(400);
        const shown = onBar(clip) && clip.container.mapped;
        await T.shot('tray-visible');
        settings.reset('tray-visible');
        await T.wait(400);
        return !before && shown && !onBar(clip) && (!vitals || one().tray.left.contains(vitals.container)) || [before, shown, onBar(clip)];
    },
    'only windows of the current desktop': async () => {
        global.workspace_manager.append_new_workspace(false, global.get_current_time());
        await T.openApp(files);
        const running = () => !!T.button(files)?.has_style_class_name('running');
        const all = await T.until(running), manager = global.workspace_manager;
        manager.get_workspace_by_index(1).activate(global.get_current_time());
        await T.wait(500);
        const elsewhere = running();
        settings.set_boolean('isolate-workspaces', true);
        const gone = await T.until(() => !running());
        settings.reset('isolate-workspaces');
        manager.get_workspace_by_index(0).activate(global.get_current_time());
        const back = await T.until(running);
        await T.wait(500);
        return all && elsewhere && gone && back || [all, elsewhere, gone, back];
    },
    'many windows become a list, and a click picks one': async () => {
        for (let i = 0; i < 11; i++) {
            Gio.Subprocess.new(['nautilus', '--new-window'], Gio.SubprocessFlags.NONE);
            await T.wait(150);
        }
        await T.until(() => T.app(files).get_windows().length === 12, 10000);
        await T.wait(500);
        const {preview} = one();
        await T.clickActor(T.button(files));
        await T.until(() => preview.visible);
        await T.wait(400);
        await T.shot('list');
        const [x, y, w, h] = T.box(preview.actor), {cards} = preview;
        const fits = cards[0].has_style_class_name('list') && x >= monitor.x && y >= monitor.y && y + h <= T.box(one())[1] && x + w <= monitor.x + monitor.width;
        const target = cards[2], window = target._window;
        await T.clickActor(target);
        const picked = await T.until(() => global.display.focus_window === window);
        return cards.length === 12 && fits && picked || [cards.length, cards[0].has_style_class_name('list'), x, y, w, h, picked];
    },
    'Turn off in the settings window brings the old desktop back': async () => {
        find().activate(global.get_current_time());
        await T.wait(500);
        await T.scroll(...at(310, 400), 90);
        await T.wait(500);
        await T.shot('prefs-end');
        await T.click(...at(-101, 669));
        const off = await T.until(() => T.ext('win11-taskbar@azwad.local').state !== 1);
        const dock = ['dash-to-dock@micxgx.gmail.com', 'ubuntu-dock@ubuntu.com'].map(id => T.ext(id)).find(Boolean);
        const back = !dock || await T.until(() => dock.state === 1, 8000);
        await T.wait(1000);
        await T.shot('turned-off');
        return off && back && Main.layoutManager.panelBox.visible || [off, back, Main.layoutManager.panelBox.visible];
    },
});
