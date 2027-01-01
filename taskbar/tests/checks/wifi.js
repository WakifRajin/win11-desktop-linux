// The Wi-Fi list of quick settings, with the networks of this computer. Nothing in the test shell can connect or disconnect.
const {quickSettings: qs} = Main.panel.statusArea, {menu} = qs, uuid = 'win11-taskbar@azwad.local';
const mode = GLib.getenv('WIN11_TEST_LIGHT') ? 'light' : 'dark';
T.bar.theme.interfaceSettings.set_string('color-scheme', mode === 'dark' ? 'prefer-dark' : 'default');
await T.until(() => T.bar._bars[0]?.contains(qs) && !Main.overview.visible && qs._network, 15000);
const wifi = await T.until(() => qs._network.quickSettingsItems.find(i => i.constructor.name === 'NMWirelessToggle'), 8000) && qs._network.quickSettingsItems.find(i => i.constructor.name === 'NMWirelessToggle');
// Until the button has come to rest in the taskbar.
let before = '';
await T.until(() => { const now = T.box(qs).join(), still = now === before && T.box(qs)[1] >= T.box(T.bar._bars[0])[1]; before = now; return still; }, 8000);
await T.wait(500);
const find = (a, name) => a.has_style_class_name?.(name) ? a : a.get_children().map(c => find(c, name)).find(Boolean);
const all = (a, name, found = []) => { if (a.has_style_class_name?.(name)) found.push(a); a.get_children().forEach(c => all(c, name, found)); return found; };
const rows = () => all(wifi.menu.box, 'nm-network-item').filter(r => r.visible);
await T.until(() => rows().length > 1, 8000);
if (rows().length < 2)
    return {'': 'not a test: no Wi-Fi networks here'};
const open = async () => { await T.placed(qs); await T.clickActor(qs); await T.until(() => menu.isOpen); await T.placed(wifi._menuButton); await T.wait(300); await T.clickActor(wifi._menuButton); await T.until(() => wifi.menu.isOpen); await T.wait(600); };
const shut = async () => { for (let i = 0; i < 3 && menu.isOpen; i++) { await T.key('Escape'); await T.wait(400); } };
const state = r => { const s = find(r, 'win11-wifi-state'); return s.visible ? s.text : null; };
const labels = r => all(r, 'win11-wifi-button').filter(b => b.mapped).map(b => b.label || b.accessible_name).join();
const into = async r => {       // as with the wheel
    const bar = wifi.menu._win11Page.vadjustment, [, y] = T.box(r), [, top] = T.box(wifi.menu._win11Page);
    bar.value += y - top;
    await T.wait(200);
};
const within = a => { const [, y, , h] = T.box(a), [, top, , room] = T.box(wifi.menu._win11Page); return y >= top - 1 && y + h <= top + room + 1; };
const other = () => rows().find(r => !r.network.is_active);
// Networks come and go by themselves: a check that lost its row meanwhile is done again.
const again = list => Object.fromEntries(Object.entries(list).map(([name, fn]) => [name, async () => {
    for (let i = 0; ; i++) {
        const had = rows();
        let got;
        try {
            got = await fn();
        } catch (e) {
            got = `${e.message} ${e.stack}`.slice(0, 200);
        }
        if (got === true || i === 2 || had.every(r => rows().includes(r)) && rows().length === had.length)
            return got;
        await shut();
        await open();
    }
}]));
return T.checks(again({
    'only the connected network is opened up, and on top': async () => {
        await open();
        await T.shot(`wifi-${mode}`);
        const on = rows().filter(r => r.network.is_active);
        return on.every(r => r === rows()[0] && /^(Connected|No internet), (secured|open)$/.test(state(r)) && labels(r) === 'Properties,Disconnect') &&
            rows().filter(r => !r.network.is_active).every(r => state(r) === null && labels(r) === '') || rows().map(r => [state(r), labels(r)]);
    },
    'a click opens one up and does not connect': async () => {
        const row = other(), calls = [];
        row.network.activate = () => calls.push(1);
        await T.clickActor(row._label);
        await T.wait(400);
        await T.shot(`wifi-open-${mode}`);
        const first = [/^(Secured|Open)$/.test(state(row)), labels(row), calls.length, menu.isOpen];
        await T.clickActor(row._label);
        await T.wait(300);
        delete row.network.activate;
        return first.join() === 'true,Connect,0,true' && state(row) === null || [first, state(row)];
    },
    'only one is open at a time': async () => {
        const [a, b] = rows().filter(r => !r.network.is_active);
        if (!b)
            return true;
        await T.clickActor(a._label);
        await T.wait(300);
        await into(b);
        await T.clickActor(b._label);
        await T.wait(300);
        return state(a) === null && state(b) !== null;
    },
    'Connect to a known network stays and says so': async () => {
        const row = other(), {network} = row, calls = [];
        network.activate = () => calls.push(1);
        network.hasConnections = () => true;
        await into(row);
        if (state(row) === null)
            await T.clickActor(row._label);
        await T.wait(300);
        await T.clickActor(all(row, 'win11-wifi-button').find(b => b.label === 'Connect'));
        await T.wait(300);
        const result = [calls.length, state(row), menu.isOpen];
        const device = network._device;
        device.emit('state-changed', 120, 50, 0);
        await T.wait(200);
        result.push(state(row));
        delete network.activate;
        delete network.hasConnections;
        return result.join() === "1,Connecting,true,Can't connect to this network" || result;
    },
    'a password is asked by GNOME, without the menu in front': async () => {
        const row = rows().find(r => !r.network.is_active && r.network.secure && !r.network.hasConnections()), calls = [];
        if (!row)
            return true;
        row.network.activate = () => calls.push(1);
        await into(row);
        if (state(row) === null)
            await T.clickActor(row._label);
        await T.wait(300);
        await T.clickActor(all(row, 'win11-wifi-button').find(b => b.label === 'Connect'));
        await T.wait(700);
        delete row.network.activate;
        return calls.length === 1 && !menu.isOpen || [calls.length, menu.isOpen];
    },
    'the keyboard reaches Connect': async () => {
        await shut();
        await open();
        const row = other();
        row.grab_key_focus();
        await T.key('Return');
        await T.wait(300);
        const was = state(row), focus = global.stage.key_focus?.label;
        const f = global.stage.key_focus, told = [`${f}`.slice(0, 90), f === row, row.hover, rows().indexOf(row), rows().filter(r => r.hover).length, global.get_pointer().slice(0, 2).join('/'), T.box(row).join('/')];
        await T.key('Tab');
        await T.wait(100);
        const next = !row.contains(global.stage.key_focus) && wifi.menu.box.contains(global.stage.key_focus);
        await shut();
        return was !== null && focus === 'Connect' && next || [was, focus, next, told];
    },
    'an opened network that goes and comes back is dressed again, and closed': async () => {
        const list = [...wifi._items.values()][0], row = other(), aps = [...row.network._accessPoints], count = rows().length;
        await open();
        await T.clickActor(row._label);
        await T.wait(200);
        const was = state(row);
        aps.forEach(ap => list._removeAccessPoint(ap));
        await T.wait(200);
        const gone = !rows().includes(row);
        aps.forEach(ap => list._addAccessPoint(ap));
        await T.wait(300);
        const back = [...list._networkItems.values()].find(r => aps.every(ap => r.network._accessPoints.has(ap)));
        await shut();
        return was !== null && gone && !!back && back !== row && !!find(back, 'win11-wifi-state') && state(back) === null || [was, gone, !!back, count];
    },
    'the list scrolls, the title and the link stay': async () => {
        await open();
        const bar = wifi.menu._win11Page.vadjustment, list = rows(), last = list.at(-1), {_header: header} = wifi.menu;
        const where = () => [T.box(header)[1], T.box(wifi.menu.box.get_children().at(-1))[1]].join();
        const was = where(), long = bar.upper > bar.page_size + 1;
        for (let i = 0; i < 12 && !within(last); i++) {
            await T.scroll(...T.center(wifi.menu._win11Page), 1);
            await T.wait(150);
        }
        await T.wait(300);
        await T.shot(`wifi-end-${mode}`);
        const seen = within(last);
        await T.clickActor(last._label);
        await T.wait(500);
        await T.shot(`wifi-last-${mode}`);
        const open2 = within(last) && state(last) !== null, same = where() === was;
        await shut();
        return seen && open2 && same || [long, seen, open2, was, where(), bar.value];
    },
    'inside the screen': async () => {
        await open();
        const [, y, , h] = T.box(wifi.menu.actor), [, by] = T.box(T.bar._bars[0]);
        await shut();
        return y >= 0 && y + h <= by || [y, h, by];
    },
    'off gives GNOME its own list back': async () => {
        Main.extensionManager.disableExtension(uuid);
        await T.wait(4000);
        const back = all(wifi.menu.box, 'nm-network-item');
        const plain = back.every(r => r._label.get_parent() === r && r._selectedIcon.get_parent() === r && !Object.hasOwn(r, 'activate') && !r.has_style_class_name('win11-wifi'));
        Main.extensionManager.enableExtension(uuid);
        await T.wait(4000);
        return plain && !!find(wifi.menu.box, 'win11-wifi') || [plain];
    },
}));
