// Clocks of other places in the calendar: off until asked for, then those that are saved, with the right time and day.
const GWeather = (await import('gi://GWeather')).default, light = !!GLib.getenv('WIN11_TEST_LIGHT'), label = light ? 'light' : 'dark';
const {dateMenu} = Main.panel.statusArea, {menu, _calendar: calendar} = dateMenu, {settings, theme} = T.bar, {interfaceSettings} = theme;
interfaceSettings.set_string('color-scheme', light ? 'default' : 'prefer-dark');
interfaceSettings.set_string('clock-format', '12h');
const places = new Gio.Settings({schema_id: 'org.gnome.shell.world-clocks'}), world = GWeather.Location.get_world();
const keep = (...at) => places.set_value('locations', new GLib.Variant('av', at.map(([lat, lon]) => world.find_nearest_city(lat, lon).serialize())));
const TOKYO = [35.68, 139.69], LONDON = [51.5, -0.12], NEPAL = [27.7, 85.32], HONOLULU = [21.3, -157.85];
await T.until(() => !Main.overview.visible);
await T.wait(1500);
const clocks = () => T.bar.tray._clock._dress._world;
const open = async () => { await T.clickActor(dateMenu); await T.until(() => menu.isOpen); await T.wait(500); };
const close = async () => { menu.close(); await T.wait(400); };
const inside = () => { const [, y, , h] = T.box(menu.box), [, by] = T.box(T.bar._bars[0]); const bar = menu._win11Scroll?.vadjustment; return (!bar || bar.upper <= bar.page_size + 1) && y >= 0 && y + h <= by || [bar?.upper, bar?.page_size, y, h, by]; };
return T.checks({
    'off by default, also with places saved': async () => {
        keep(TOKYO);
        await open();
        const shown = clocks()._inner.visible || dateMenu._clocksItem.visible;
        await close();
        return !shown && !settings.get_boolean('calendar-clocks');
    },
    'on without places it offers to add some': async () => {
        places.reset('locations');
        settings.set_boolean('calendar-clocks', true);
        await open();
        await T.shot(`clocks-none-${label}`);
        const add = clocks()._box.get_first_child(), [, y, , h] = T.box(add), [, top, , high] = T.box(clocks().actor);
        const plain = add.get_theme_node().get_background_color().alpha === 0;
        const result = add.label === 'Add clocks for other places' && plain && h > 15 && y >= top && y + h <= top + high && inside() === true || [plain, y, h, top, high, inside()];
        await T.move(...T.center(add));
        await T.wait(200);
        const marked = add.get_theme_node().get_background_color().alpha > 0;
        await T.shot(`clocks-none-hover-${label}`);
        await close();
        return result === true ? marked || 'not marked under the pointer' : result;
    },
    'three places beside each other, and it fits': async () => {
        keep(TOKYO, LONDON, NEPAL);
        await open();
        await T.shot(`clocks-three-${label}`);
        const at = clocks()._clocks.map(c => T.box(c.face)), [, y, , h] = T.box(clocks().actor);
        const ok = at.length === 3 && at.every(b => b[1] === at[0][1]) && at[0][0] < at[1][0] && at[1][0] < at[2][0] && y + h <= T.box(calendar)[1];
        const whole = clocks()._clocks.every(c => { const [, ny, , nh] = T.box(c.note); return ny + nh <= y + h; });
        return ok && whole && inside() === true || [at, whole, inside()];
    },
    'time and day are those of the place': () => {
        const now = GLib.DateTime.new_now_local();
        const bad = clocks()._clocks.filter(({zone, time, note}) => {
            const there = now.to_timezone(zone), days = Math.sign(Number(there.format('%Y%m%d')) - Number(now.format('%Y%m%d')));
            return time.text !== there.format('%-l:%M %p').trim() || !note.text.startsWith(['Yesterday', 'Today', 'Tomorrow'][days + 1]);
        });
        return !bad.length && /Tokyo/.test(clocks()._clocks[0].name) && /\d/.test(clocks()._clocks[2].note.text) || clocks()._clocks.map(c => c.face.accessible_name);
    },
    'it follows the 24-hour clock': async () => {
        interfaceSettings.set_string('clock-format', '24h');
        await T.wait(200);
        const text = clocks()._clocks[0].time.text;
        interfaceSettings.set_string('clock-format', '12h');
        return /^\d\d:\d\d$/.test(text) || text;
    },
    'folding hides them, and back': async () => {
        settings.set_boolean('calendar-folded', true);
        await T.wait(300);
        const gone = !clocks().actor.visible;
        settings.set_boolean('calendar-folded', false);
        await T.wait(300);
        return gone && clocks().actor.mapped;
    },
    'more places get a row of their own': async () => {
        keep(TOKYO, LONDON, NEPAL, HONOLULU);
        await T.wait(400);
        const at = clocks()._clocks.map(c => T.box(c.face));
        await close();
        await open();
        await T.shot(`clocks-four-${label}`);
        const result = at[3][1] > at[0][1] && at[3][0] === at[0][0] && inside();
        await close();
        return result || at;
    },
    'switched off again they are gone': async () => {
        settings.set_boolean('calendar-clocks', false);
        await open();
        const result = !clocks()._inner.visible && clocks().rows === 0;
        await close();
        return result;
    },
});
