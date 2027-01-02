// Quick settings: right-click menus, edit mode, hotspot, project and cast. WIN11_TEST_LIGHT picks the light theme.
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
const panel = () => menu._win11Quick, edit = () => panel().edit, {settings} = T.bar;
const id = t => panel()._idOf(t), ids = () => panel().tiles().map(id), tile = name => panel().tiles().find(t => id(t) === name);
const labels = m => m.box.get_children().map(c => c.label?.text).filter(Boolean);
const pointer = T.seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
const now = () => GLib.get_monotonic_time();
const drag = async (from, to, midway = null) => {
    pointer.notify_absolute_motion(now(), ...from);
    await T.wait(60);
    pointer.notify_button(now(), 1, Clutter.ButtonState.PRESSED);
    await T.wait(60);
    for (let i = 1; i <= 8; i++) {
        pointer.notify_absolute_motion(now(), from[0] + (to[0] - from[0]) * i / 8, from[1] + (to[1] - from[1]) * i / 8);
        await T.wait(25);
    }
    await midway?.();
    pointer.notify_button(now(), 1, Clutter.ButtonState.RELEASED);
    await T.wait(350);
};
const start = ids();
return T.checks({
    'hotspot, project and cast are there': () => ['project', 'cast'].every(i => start.includes(i)) && panel()._extra.length === 4 || start,
    'right click on a tile opens a menu, and switches nothing': async () => {
        await open();
        const dark = tile('darkMode'), before = dark.checked;
        await T.clickActor(dark, 3);
        await T.wait(400);
        const shown = labels(edit().contextMenu);
        await T.shot(`edit-menu-${mode}`);
        await T.key('Escape');
        await T.wait(300);
        return ['Go to appearance settings', 'Unpin', 'Edit quick settings'].every(l => shown.includes(l)) && dark.checked === before && menu.isOpen || shown;
    },
    'every tile and slider has one': async () => {
        const bad = [];
        for (const item of [...of('tile'), ...of('slider'), ...of('footer')]) {
            edit().contextMenu = null;
            const [x, y, , h] = T.box(item);
            await T.click(x + 20 * scale, y + h / 2, 3);
            await T.wait(120);
            const shown = edit().contextMenu ? labels(edit().contextMenu) : [];
            if (!shown.some(l => l.startsWith('Go to')))
                bad.push([item.title, shown]);
            await T.key('Escape');
        }
        return !bad.length && menu.isOpen || bad;
    },
    'and so has the icon on the taskbar, without opening the panel': async () => {
        await close();
        await T.clickActor(qs._network?.mapped ? qs._network : qs._system, 3);     // a container has no network manager
        await T.wait(400);
        const at = Main.uiGroup.get_children().filter(c => c.visible && c._delegate?.box?.has_style_class_name?.('win11-menu'));
        const shown = at.length ? labels(at[0]._delegate) : [];
        await T.key('Escape');
        await T.wait(300);
        return shown.some(t => /^Go to (network|power) settings$/.test(t)) && !menu.isOpen || [shown, menu.isOpen];
    },
    'dragging moves a tile, and the place is kept': async () => {
        await open();
        await T.clickActor(grid.get_children().find(c => c._win11Kind === 'footer').child.get_children().find(c => c.has_style_class_name?.('win11-quick-pencil')));
        await T.wait(300);
        const dark = tile('darkMode'), on = dark.checked;
        await drag(T.center(dark.child.get_first_child()), T.center(panel().tiles()[0].child.get_first_child()), () => T.shot(`edit-drag-${mode}`));
        const after = ids();
        return edit().editing && after[0] === 'darkMode' && after.length === start.length && dark.checked === on && dark.opacity === 255 &&
            settings.get_strv('quick-order').filter(i => after.includes(i)).join() === after.join() || [after, dark.checked === on, settings.get_strv('quick-order')];
    },
    'a click in edit mode switches nothing': async () => {
        const dark = tile('darkMode'), on = dark.checked;
        await T.clickActor(dark.child.get_first_child());
        await T.wait(200);
        return dark.checked === on && ids().includes('darkMode');
    },
    'the pin takes a tile out, Add brings it back': async () => {
        await T.clickActor(tile('cast')._win11Badge);
        await T.wait(300);
        const out = !ids().includes('cast');
        await T.clickActor(edit().add);
        await T.wait(400);
        const item = edit().contextMenu._getMenuItems().find(i => i.label?.text === 'Cast');
        await T.clickActor(item);
        await T.wait(400);
        return out && !!item && ids().includes('cast') && edit().editing || [out, !!item, ids(), edit().editing];
    },
    'Ctrl and the arrow keys move a tile, Delete takes it out': async () => {
        const night = tile('nightLight'), at = ids().indexOf('nightLight');
        night.grab_key_focus();
        await T.key('Control_L', 'Left');
        const moved = ids().indexOf('nightLight') === at - 1;
        await T.key('Delete');
        await T.wait(200);
        const gone = !ids().includes('nightLight');
        panel().setPinned(night, true);
        await T.wait(200);
        return moved && gone && ids().indexOf('nightLight') === at - 1 || [moved, gone, ids()];
    },
    'letting go outside, or closing while dragging, is harmless': async () => {
        const from = T.center(tile('project').child.get_first_child());
        await drag(from, [40, 40]);
        const count = ids().length;
        await drag(T.center(tile('project').child.get_first_child()), [from[0], from[1] - 60 * scale], async () => { menu.close(); await T.wait(300); });
        await T.wait(300);
        const ok = !menu.isOpen && !edit().editing && panel().tiles().every(t => t.opacity === 255);
        return ok && count === start.length || [ok, count];
    },
    'Done and Escape leave edit mode': async () => {
        await open();
        edit().enter();
        await T.wait(200);
        await T.clickActor(edit().done);
        await T.wait(200);
        const first = !edit().editing && menu.isOpen;
        edit().enter();
        // The battery changes meanwhile: it has to be on the stage for that.
        const power = grid.get_children().find(c => c._win11Kind === 'footer')._powerToggle;
        const there = power ? power.get_stage() !== null : true;
        await T.key('Escape');
        await T.wait(100);
        const second = !edit().editing && menu.isOpen;
        await close();
        return first && second && there || [there, first, second, edit().editing, String(global.stage.key_focus)];
    },
    'the order survives off and on, and GNOME gets its own back': async () => {
        settings.set_strv('quick-unpinned', ['cast', 'nightLight']);
        await T.wait(200);
        const before = ids(), e = T.ext('win11-taskbar@azwad.local').stateObj, parked = e.settings.get_strv('parked');
        e.settings.set_strv('parked', []);
        e.disable();
        const all = grid.get_children(), night = qs._nightLight.quickSettingsItems[0];
        const clean = all.includes(night) && all.length === new Set(all).size && !all.some(c => c._win11Id || c._win11Kind) &&
            all.indexOf(night) < all.indexOf(qs._darkMode.quickSettingsItems[0]);
        e.enable();
        e.settings.set_strv('parked', parked);
        await T.wait(600);
        show();
        const same = ids().join() === before.join();
        panel().reset();
        await T.wait(300);
        return clean && same && ids().join() === start.join() || [clean, same, before, ids(), start];
    },
    'the hotspot: a valid network, and it warns before cutting Wi-Fi': async () => {
        const {hotspotConnection} = await import(`file://${T.ext('win11-taskbar@azwad.local').path}/lib/extraTiles.js`);
        const valid = hotspotConnection('My laptop', 'abcdefgh23').verify();
        const spot = panel()._extra[0], calls = [], real = spot.client;
        const fake = {wireless_enabled: true, get_devices: () => [], get_active_connections: () => [], get_connections: () => [], disconnectObject() {},
            add_and_activate_connection_async: () => calls.push('start')};
        const device = {active_connection: {id: 'Home', connection: {get_setting_wireless: () => ({mode: 'infrastructure'})}}};
        real?.disconnectObject(spot.item);
        spot.client = fake;
        Object.defineProperty(spot, 'device', {get: () => device, configurable: true});
        spot.item.visible = true;
        await open();
        spot.onClicked();
        await T.wait(400);
        const warned = spot.item.menu.isOpen && !calls.length && spot.section._getMenuItems().some(i => i.label.text.includes('disconnects you from Home'));
        await T.shot(`edit-hotspot-${mode}`);
        spot.item._win11Switch();
        const started = calls.join() === 'start';
        await close();
        delete spot.device;
        spot.client = real;
        return valid && warned && started || [valid, warned, calls];
    },
    'project offers the four choices with a second display': async () => {
        const project = panel()._extra[1], real = project.manager, chosen = [];
        project.manager = {can_switch_config: () => true, has_builtin_panel: true, get_switch_config: () => 1, switch_config: t => chosen.push(t)};
        await open();
        project.item.menu.open();
        await T.wait(400);
        await T.shot(`edit-project-${mode}`);
        const items = project.section._getMenuItems(), shown = items.map(i => i.label.text);
        await T.clickActor(items[2]);
        await T.wait(400);
        project.manager = real;
        await close();
        return shown.join() === 'PC screen only,Duplicate,Extend,Second screen only' && chosen.length === 1 || [shown, chosen];
    },
});
