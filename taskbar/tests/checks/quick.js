// Quick settings in the Windows 11 layout; WIN11_TEST_LIGHT picks the light theme.
const uuid = 'win11-taskbar@azwad.local', {quickSettings: qs} = Main.panel.statusArea, {menu} = qs, grid = menu._grid;
const mode = GLib.getenv('WIN11_TEST_LIGHT') ? 'light' : 'dark', scale = T.bar._bars[0].height / 48;
T.bar.theme.interfaceSettings.set_string('color-scheme', mode === 'dark' ? 'prefer-dark' : 'default');
await T.until(() => !Main.overview.visible && qs._system && qs._darkMode);
// Hardware the test shell may lack: shown for the layout only.
const show = () => ['_brightness', '_volumeOutput', '_bluetooth', '_rfkill', '_powerProfiles', '_nightLight'].forEach(n =>
    (qs[n]?.quickSettingsItems ?? []).forEach(i => (i.visible = true)));
show();
qs._brightness.quickSettingsItems[0].slider.value = 0.7;
qs._volumeOutput.quickSettingsItems[0].iconName = 'audio-volume-medium-symbolic';
qs._volumeOutput._indicator.set({icon_name: 'audio-volume-medium-symbolic', visible: true});
await T.wait(1500);
const open = async () => { show(); await T.clickActor(qs); await T.until(() => menu.isOpen); await T.wait(600); };
const close = async () => { for (let i = 0; i < 3 && menu.isOpen; i++) { await T.key('Escape'); await T.wait(400); } };
const of = kind => grid.get_children().filter(c => c.visible && c._win11Kind === kind);
const page = () => menu._activeMenu;
const dark = qs._darkMode.quickSettingsItems[0], power = qs._powerProfiles.quickSettingsItems[0], net = qs._network?.quickSettingsItems ?? [];
const icons = (a, found = []) => {
    if (a.gicon !== undefined && a.icon_size !== undefined)
        found.push(a);
    a.get_children().forEach(c => icons(c, found));
    return found;
};
const names = () => [qs._indicators, grid].flatMap(a => icons(a)).map(i => i.gicon?.to_string() ?? '');
const tree = () => grid.get_children().map(c => [c.constructor.name, c.style_class, c._win11Kind, c.child?.constructor.name,
    c.child?.get_children().map(d => d.constructor.name + d.visible).join()].join(':')).join(' ');
return T.checks({
    'tiles in three columns, then sliders, then the footer': async () => {
        await open();
        await T.shot(`quick-${mode}`);
        const t = of('tile').map(c => T.box(c)), s = of('slider').map(c => T.box(c)), [f] = of('footer').map(c => T.box(c));
        const p = T.box(menu.box), columns = new Set(t.slice(0, 3).map(b => b[0]));
        return t.length >= 5 && columns.size === 3 && t.every(b => b[1] + b[3] <= s[0][1]) && s.every(b => b[1] + b[3] <= f[1]) &&
            Math.abs(f[1] + f[3] - p[1] - p[3]) <= 2 * scale || [t, s, f, p];
    },
    'every tile has a name below its icon': () => of('tile').every(c => {
        const [face, label] = c.child.get_children(), a = T.box(face), b = T.box(label);
        return label.text && Math.abs(b[0] + b[2] / 2 - a[0] - a[2] / 2) <= 2 * scale && a[2] === 96 * scale && a[3] === 48 * scale && b[1] >= a[1] + a[3];
    }) || of('tile').map(c => c.child.get_children().map(x => T.box(x))),
    'no colours of other themes behind the names and buttons': () => {
        const clear = a => a.get_theme_node().get_background_color().alpha === 0;
        const flat = [...of('tile').filter(c => c._title), ...of('footer')[0].child.get_children().filter(c => c.visible && c.style_class)];
        return flat.length >= 5 && flat.filter(c => !c.hover && !clear(c)).length === 0 || flat.map(c => `${c.accessible_name} ${clear(c)}`);
    },
    'both halves of a tile look the same': () => {
        const colour = a => { const c = a.get_theme_node().get_background_color(); return [c.red, c.green, c.blue, c.alpha].join(); };
        const pairs = of('tile').filter(c => c._menuButton?.visible).map(c => [colour(c._box.get_first_child()), colour(c._menuButton)]);
        return pairs.length > 0 && pairs.every(([a, b]) => a === b) || pairs;
    },
    'every state of an icon has its drawing': async () => {
        const icon = new (await import('gi://St')).default.Icon(), wrong = [], ours = i => i.gicon?.get_file?.()?.get_basename();
        qs._indicators.get_first_child().add_child(icon);
        for (const [name, file] of [['network-wireless-signal-weak', 'wifi-1'], ['network-wireless-signal-excellent', 'wifi-4'], ['network-wireless-offline', 'wifi-off'],
            ['audio-volume-muted', 'volume-muted'], ['audio-volume-high', 'volume-3'], ['audio-volume-low', 'volume-1'], ['microphone-sensitivity-muted', 'mic-off'],
            ['power-profile-balanced', 'power-balanced'], ['power-profile-power-saver', 'power-saver'], ['airplane-mode', 'airplane']]) {
            icon.icon_name = `${name}-symbolic`;
            if (ours(icon) !== `${file}-symbolic.svg` || !icon.gicon.get_file().query_exists(null))
                wrong.push([name, ours(icon)]);
        }
        icon.icon_name = 'folder-symbolic';
        const other = icon.icon_name === 'folder-symbolic';
        icon.destroy();
        const left = of('tile').flatMap(c => icons(c)).filter(i => i.mapped && i.gicon && !ours(i)).map(i => i.icon_name);
        return !wrong.length && other && !left.length || [wrong, other, left];
    },
    'the tiles follow the shell when it changes an icon': async () => {
        const shown = () => icons(power).map(i => i.gicon?.get_file?.()?.get_basename()).filter(Boolean).join();
        const before = power.iconName, seen = [];
        for (const n of ['performance', 'balanced', 'power-saver', 'performance']) {
            power.iconName = `power-profile-${n}-symbolic`;
            seen.push(shown().includes(n === 'power-saver' ? 'power-saver' : `power-${n}`));
        }
        await T.shot(`quick-icons-at-once-${mode}`);
        await T.wait(400);      // pictures are loaded in the background
        await T.shot(`quick-icons-${mode}`);
        return seen.every(Boolean) || [seen, shown(), before];
    },
    'brightness comes before volume': () => of('slider')[0] === qs._brightness.quickSettingsItems[0] || of('slider').map(String),
    'a tile switches on and off': async () => {
        const before = dark.checked;
        await T.clickActor(dark.child.get_first_child());
        const first = await T.until(() => dark.checked !== before);
        await T.wait(500);
        await T.clickActor(dark.child.get_last_child());
        return first && await T.until(() => dark.checked === before) || [before, dark.checked];
    },
    'the volume slider moves': async () => {
        const slider = of('slider').at(-1).slider, [x, y, w, h] = T.box(slider), before = slider.value;
        await T.click(x + w * 0.3, y + h / 2);
        const low = slider.value;
        await T.click(x + w * 0.7, y + h / 2);
        const high = slider.value;
        return low > 0.2 && low < 0.4 && high > 0.6 && high < 0.8 || [before, low, high];
    },
    'letting go of the volume slider makes one sound, the microphone and a change elsewhere none': async () => {
        const panel = menu._win11Quick, [out] = qs._volumeOutput.quickSettingsItems, [mic] = qs._volumeInput.quickSettingsItems, calls = [];
        if (!panel.feedback?.able)
            return 'no player for it here';
        const {play} = panel.feedback;
        panel.feedback.play = () => calls.push(1);
        const [x, y, w, h] = T.box(out.slider);
        await T.drag(x + w * 0.3, y + h / 2, x + w * 0.6, y + h / 2);
        await T.wait(400);
        const first = calls.length;
        out._changeSlider(0.4);         // as the volume keys do
        await T.wait(200);
        panel.feedback.play = play;
        return first === 1 && calls.length === 1 && !Object.hasOwn(mic, '_notifyVolumeChange') || [first, calls.length];
    },
    'a slider reaches both ends, with nothing beyond its handle': async () => {
        const {slider} = of('slider')[0], was = slider.value, [x, y, w, h] = T.box(slider), file = Gio.File.new_for_path(`${GLib.getenv('WIN11_TEST_SHOTS') ?? '/tmp'}/slider.png`);
        const {default: Pixbuf} = await import('gi://GdkPixbuf'), out = [];
        for (const value of [0, 1]) {
            slider.value = value;
            await T.wait(300);
            await T.shot('slider', [x - 4, y, w + 8, h]);
            await T.shot(`slider-${value}-${mode}`, [x - 4, y, w + 8, h]);
            const p = Pixbuf.Pixbuf.new_from_file(file.get_path()), px = p.get_pixels(), line = p.get_rowstride(), n = p.get_n_channels();
            const at = i => [0, 1, 2].map(c => px[Math.round(p.get_height() / 2) * line + Math.round(i * p.get_width() / (w + 8)) * n + c]);
            const far = (a, b) => Math.max(...a.map((v, i) => Math.abs(v - b[i])));
            // The ring from its edge on, with no track outside of it and the dot in the middle.
            const edge = value ? w + 4 : 4, inward = value ? -1 : 1;
            out.push([at(edge + inward * 2 * scale), at(edge + inward * 3 * scale), at(edge + inward * 10 * scale)]);
            const [a, b, dot] = out.at(-1);
            out[out.length - 1] = far(a, b) < 24 && far(a, dot) > 50 || out.at(-1);
        }
        slider.value = was;
        return out.every(o => o === true) || out;
    },
    'a page comes and goes without the panel jumping, and not through the tiles': async () => {
        const out = [];
        for (const item of of('tile').filter(c => c._menuButton?.visible)) {
            const seen = new Set(), both = [], of2 = item.menu;
            const id = global.stage.connect('after-paint', () => {
                seen.add([...T.box(menu.box), ...T.box(grid)].join());
                both.push(Math.min(grid.opacity, of2.actor.visible ? of2.box.opacity : 0));
            });
            of2.open();
            await T.wait(450);
            const a = T.box(of2.actor), g = T.box(grid);
            of2.close();
            await T.wait(450);
            global.stage.disconnect(id);
            out.push(seen.size === 1 && both.length > 10 && Math.max(...both) < 130 && a[1] === g[1] && a[3] === g[3] || [item.title, [...seen], Math.max(...both), both.length, a, g]);
        }
        return out.length > 0 && out.every(o => o === true) || out;
    },
    'an arrow opens a page over the panel, and back returns': async () => {
        const out = [];
        for (const item of of('tile').filter(c => c._menuButton?.visible)) {
            const before = T.box(menu.box);
            await T.clickActor(item._menuButton);
            await T.until(() => item.menu.isOpen);
            await T.wait(500);
            await T.shot(`quick-page-${of('tile').indexOf(item)}-${mode}`);
            const a = T.box(item.menu.actor), p = T.box(menu.box);
            out.push(grid.opacity === 0 && Math.abs(a[1] - p[1]) <= 2 * scale && Math.abs(a[3] - before[3]) <= 4 * scale && p[3] === before[3] && a[1] + a[3] <= p[1] + p[3] + 1 && p[1] >= 0 || [item.title, a, p, grid.opacity]);
            await T.clickActor(item.menu._header.get_children().find(c => c.has_style_class_name?.('win11-quick-back')));
            await T.wait(500);
            out.push(!item.menu.isOpen && !item.menu.actor.visible && menu.isOpen && grid.opacity === 255 && T.box(menu.box)[3] === before[3] || ['back', item.title]);
        }
        return out.length > 0 && out.every(o => o === true) || out;
    },
    'Escape leaves the page, then the panel': async () => {
        const item = of('tile').find(c => c._menuButton?.visible);
        await T.clickActor(item._menuButton);
        await T.wait(500);
        await T.key('Escape');
        await T.wait(400);
        const first = menu.isOpen && !item.menu.isOpen;
        await T.key('Escape');
        return first && await T.until(() => !menu.isOpen) || [first, menu.isOpen];
    },
    'closing it all with a page open leaves it whole': async () => {
        await open();
        await T.clickActor(of('tile').find(c => c._menuButton?.visible)._menuButton);
        await T.wait(400);
        menu.close();
        await T.wait(500);
        await open();
        const ok = grid.opacity === 255 && !page();
        await close();
        return ok || [grid.opacity, !!page()];
    },
    'a switch added later becomes a tile, and can go again': async () => {
        const {QuickToggle} = await import('resource:///org/gnome/shell/ui/quickSettings.js');
        const extra = new QuickToggle({title: 'Added later', iconName: 'starred-symbolic'});
        menu.addItem(extra);
        const ok = await T.until(() => extra._win11Kind === 'tile' && extra.child.get_children().length === 2);
        await open();
        await T.shot(`quick-extra-${mode}`);
        await close();
        extra.destroy();
        await open();
        const shown = of('tile').length;
        await close();
        return ok && shown >= 4;
    },
    'off gives GNOME its own panel back, ten times': async () => {
        const e = T.ext(uuid).stateObj, parked = e.settings.get_strv('parked'), seen = new Set(), on = tree();
        for (let i = 0; i < 10; i++) {
            e.settings.set_strv('parked', []);
            if (i % 2) {
                menu.open();
                of('tile').find(c => c._menuButton?.visible)?.menu.open();
            }
            e.disable();
            seen.add(tree());
            if (grid.get_children().some(c => c._win11Kind) || grid.opacity !== 255 || /win11/.test(tree()) || names().some(n => /win11/.test(n)) || grid.layout_manager.constructor.name !== 'QuickSettingsLayout' ||
                !qs._system._indicator.visible || qs._system.get_n_children() !== 2)
                return ['left behind', tree()];
            if (i === 0) {
                await T.wait(600);
                await T.clickActor(qs);
                await T.wait(700);
                await T.shot(`quick-gnome-${mode}`);
                menu.close();
                await T.wait(400);
            }
            e.enable();
            await T.wait(250);
        }
        e.settings.set_strv('parked', parked);
        await T.wait(500);
        return seen.size === 1 && tree() === on || [...seen, on, tree()];
    },
});
