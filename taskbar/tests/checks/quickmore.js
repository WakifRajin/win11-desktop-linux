// More of quick settings: names, keyboard, pages, sliders. WIN11_TEST_LIGHT picks the light theme.
const {quickSettings: qs} = Main.panel.statusArea, {menu} = qs, grid = menu._grid;
const mode = GLib.getenv('WIN11_TEST_LIGHT') ? 'light' : 'dark', scale = T.bar._bars[0].height / 48;
T.bar.theme.interfaceSettings.set_string('color-scheme', mode === 'dark' ? 'prefer-dark' : 'default');
await T.until(() => !Main.overview.visible && qs._system && qs._darkMode);
// Hardware the test shell may lack: shown for the layout only.
const show = () => ['_brightness', '_volumeOutput', '_bluetooth', '_rfkill', '_powerProfiles', '_nightLight'].forEach(n =>
    (qs[n]?.quickSettingsItems ?? []).forEach(i => (i.visible = true)));
show();
qs._brightness.quickSettingsItems[0].slider.value = 0.7;
await T.wait(1500);
const open = async () => { show(); await T.clickActor(qs); await T.until(() => menu.isOpen); await T.wait(600); };
const close = async () => { for (let i = 0; i < 3 && menu.isOpen; i++) { await T.key('Escape'); await T.wait(400); } };
const of = kind => grid.get_children().filter(c => c.visible && c._win11Kind === kind);
const power = qs._powerProfiles.quickSettingsItems[0];
return T.checks({
    'a long name keeps its tile in line': async () => {
        const before = power.subtitle;
        power.subtitle = 'A very long network name that goes on and on';
        await open();
        const row = of('tile').slice(3, 6).map(c => T.box(c.child.get_first_child())[1]), label = T.box(power.child.get_last_child());
        const ok = new Set(row).size === 1 && label[2] <= 96 * scale || [row, label];
        power.subtitle = before;
        await close();
        return ok;
    },
    'the keyboard goes through it in the order seen': async () => {
        await open();
        const seen = [];
        for (let i = 0; i < 40; i++) {
            await T.key('Tab');
            const focus = global.stage.key_focus, item = grid.get_children().find(c => c.contains(focus));
            if (!item)
                return ['outside', String(focus)];
            if (seen.length && item === seen[0] && seen.length > 1)
                break;
            if (item !== seen.at(-1))
                seen.push(item);
            if (i === 2)
                await T.shot(`quick-focus-${mode}`);
        }
        await close();
        const all = grid.get_children().filter(c => c.visible && c._win11Kind);
        return seen.length === all.length && seen.every((c, i) => c === all[i]) || seen.map(c => c.title ?? c._win11Kind);
    },
    'a page has a working switch and its link at the bottom': async () => {
        const {QuickMenuToggle} = await import('resource:///org/gnome/shell/ui/quickSettings.js');
        const fake = new QuickMenuToggle({title: 'Stand-in', iconName: 'starred-symbolic', checked: true}), list = qs._bluetooth.quickSettingsItems;
        fake.menu.setHeader('starred-symbolic', 'Stand-in');
        fake.menu.addAction('A device', () => {});
        const {PopupSeparatorMenuItem} = await import('resource:///org/gnome/shell/ui/popupMenu.js');
        fake.menu.addMenuItem(new PopupSeparatorMenuItem());
        const link = fake.menu.addAction('More settings', () => {});
        let clicks = 0;
        fake.connect('clicked', () => { clicks++; fake.checked = !fake.checked; });
        list.push(fake);
        menu.addItem(fake);
        await T.until(() => fake._win11Kind);
        await open();
        fake.menu.open();
        await T.wait(500);
        await T.shot(`quick-switch-${mode}`);
        const button = fake.menu._header.get_children().find(c => c.has_style_class_name?.('win11-quick-switch'));
        const picture = () => button.child.get_theme_node().get_background_image()?.get_basename(), first = picture(), [, y, , h] = T.box(link), [, py, , ph] = T.box(menu.box);
        const bottom = py + ph - y - h <= 24 * scale, blue = first === `switch-on-${mode}.svg`;
        await T.clickActor(button);
        await T.wait(200);
        const off = !fake.checked && !button.child.state && picture() === `switch-off-${mode}.svg`;
        await T.clickActor(button);
        await T.wait(200);
        const on = fake.checked && button.child.state;
        await close();
        list.pop();
        fake.destroy();
        return bottom && blue && off && on && clicks === 2 || [bottom, first, off, on, clicks];
    },
    'dragging a slider shows its value above it': async () => {
        await open();
        const slider = of('slider')[0].slider, tip = T.bar.tooltips._label;
        slider.emit('drag-begin');
        slider.value = 0.4;
        await T.wait(200);
        const shown = tip.visible && tip.text === '40', above = T.box(tip)[1] < T.box(slider)[1];
        slider.emit('drag-end');
        const gone = !tip.visible;
        await close();
        return shown && above && gone || [shown, above, gone, tip.text];
    },
    'the battery, in the panel and on the bar': async () => {
        const {battery} = menu._win11Quick, real = qs._system._systemItem.powerToggle._proxy, seen = [];
        const matches = battery.every(b => Math.abs(b.level * 100 - real.Percentage) < 1);
        await open();
        for (const [level, plugged, saving] of [[1, false, false], [0.6, false, false], [0.18, false, false], [0.04, false, false], [0.7, true, false], [0.5, false, true]]) {
            battery.forEach(b => { Object.assign(b, {level, plugged, saving}); b.queue_repaint(); });
            seen.push(battery[0].kind);
            await T.wait(150);
            await T.shot(`battery-${seen.length}-${mode}`);
        }
        battery.forEach(b => b.sync());
        const ok = battery.every(b => b.mapped) && !qs._system._indicator.visible;
        await close();
        return matches && ok && seen.join() === ',,low,critical,charging,low' || [matches, ok, seen, real.Percentage];
    },
    'opening and closing pages very fast': async () => {
        await open();
        const item = of('tile').find(c => c._menuButton?.visible);
        for (let i = 0; i < 12; i++) {
            item.menu.open();
            await T.wait(17 * (i % 5));
            item.menu.close();
            await T.wait(23 * (i % 4));
        }
        await T.wait(500);
        const ok = grid.opacity === 255 && !item.menu.actor.visible && menu.isOpen;
        await close();
        return ok;
    },
    'an entry across the whole width': async () => {
        await open();
        const item = qs._backgroundApps.quickSettingsItems[0];
        item.visible = true;
        await T.wait(300);
        await T.shot(`quick-wide-${mode}`);
        const b = T.box(item), f = T.box(of('footer')[0]);
        await close();
        return b[2] === 312 * scale && b[1] + b[3] <= f[1] || [b, f];
    },
});
