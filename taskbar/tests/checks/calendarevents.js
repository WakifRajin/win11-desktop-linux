// Events under the calendar: seeing them, adding one, taking it back, and what is said when that cannot work. The calendar
// service runs in here with a folder of its own (TEST_CALENDARS=1), so nothing gets into anybody's real calendar.
const St = (await import('gi://St')).default, light = !!GLib.getenv('WIN11_TEST_LIGHT'), label = light ? 'light' : 'dark';
if (!GLib.get_home_dir().startsWith(GLib.getenv('XDG_RUNTIME_DIR').replace(/\/run$/, '')))
    return {'a private home folder': 'FAIL'};
const {parseTime} = await import(`file://${T.bar.dir.get_path()}/lib/agenda.js`);
const {dateMenu} = Main.panel.statusArea, {menu, _calendar: calendar} = dateMenu, {interfaceSettings} = T.bar.theme;
interfaceSettings.set_string('color-scheme', light ? 'default' : 'prefer-dark');
interfaceSettings.set_string('clock-format', '12h');
await T.until(() => !Main.overview.visible);
await T.wait(1500);
const agenda = () => T.bar.tray._clock._dress._agenda, scale = T.bar._bars[0].height / 48;
const open = async () => { if (!menu.isOpen) { await T.clickActor(dateMenu); await T.until(() => menu.isOpen); await T.wait(500); } };
const close = async () => { menu.close(); await T.wait(400); };
const rows = () => agenda()._rows.get_children().map(r => r.accessible_name);
const today = calendar._buttons.find(b => b.has_style_class_name('calendar-today'))._date;
const day = n => calendar._buttons.find(b => b._date.getMonth() === today.getMonth() && b._date.getDate() === n);
const other = today.getDate() === 12 ? 13 : 12;     // some day that is not today
const dot = b => b.child.get_children?.().some(c => c.has_style_class_name('win11-day-dot'));
const file = `${GLib.get_home_dir()}/.local/share/evolution/calendar/system/calendar.ics`;
const stored = () => { try { return new TextDecoder().decode(GLib.file_get_contents(file)[1]).replace(/\r\n /g, ''); } catch { return ''; } };
const inside = () => {
    const [x, y, w, h] = T.box(menu.box), [, by] = T.box(T.bar._bars[0]), [, cy, , ch] = T.box(calendar.get_parent());
    const bar = menu._win11Scroll?.vadjustment, whole = !bar || bar.upper <= bar.page_size + 1;      // only the notifications scroll
    return whole && y >= 0 && y + h <= by && cy + ch <= by && x + w <= global.stage.width || [bar?.upper, bar?.page_size, y, h, by, cy, ch];
};
const clear = text => { text.set_selection(0, -1); text.delete_selection(); };
return T.checks({
    'times as people write them': () => {
        const want = {'9': 540, '9:30': 570, '930': 570, '9.30 pm': 1290, '12 am': 0, '12 PM': 720, '21:15': 1275, '9:00 a.m.': 540, '24:00': null, '13 pm': null, '9:75': null, 'soon': null, '': null};
        const bad = Object.entries(want).filter(([t, v]) => parseTime(t) !== v).map(([t]) => [t, parseTime(t)]);
        return !bad.length || bad;
    },
    'without events it says so, and fits': async () => {
        await open();
        await T.shot(`events-none-${label}`);
        return agenda()._none.mapped && agenda()._day.text === 'Today' && !calendar._buttons.some(dot) && inside();
    },
    'clicking a day shows that day': async () => {
        const [, , , high] = T.box(menu.box);
        await T.clickActor(day(other));
        const text = agenda()._day.text;
        return text.includes(`${other}`) && T.box(menu.box)[3] === high || [text, high, T.box(menu.box)];
    },
    'adding keeps the size': async () => {
        const [, , , high] = T.box(menu.box);
        await T.clickActor(agenda()._add);
        await T.until(() => agenda()._calendar || agenda()._trouble, 12000);
        const a = agenda();
        await T.shot(`events-form-${label}`);
        const parts = [a._name, a._whole, a._from, a._to, a._saves, a._note], [px, py, pw, ph] = T.box(a.actor);
        const within = parts.every(p => { const [x, y, w, h] = T.box(p); return x >= px && y >= py && x + w <= px + pw && y + h <= py + ph; });
        const face = a._name.get_theme_node().get_background_color(), plain = light ? face.red === 255 && face.alpha === 255 : face.red === 0;
        return plain && a._name.clutter_text.has_key_focus() && !a._saves.reactive && !!a._calendar && T.box(menu.box)[3] === high && within && inside() === true ||
            [a._name.clutter_text.has_key_focus(), a._saves.reactive, a._calendar, a._trouble, high, T.box(menu.box), within, inside()];
    },
    'all with the keyboard: title, times, Enter': async () => {
        const a = agenda();
        await T.type('Dentist');
        await T.key('Tab');
        await T.key('Tab');
        await T.type('2:15 pm');
        await T.key('Tab');
        const moved = [a._from.text, a._to.text];
        await T.key('Up');
        const up = a._to.text;
        await T.key('Return');
        const seen = await T.until(() => rows().length, 12000);
        await T.wait(300);
        await T.shot(`events-added-${label}`);
        const ok = moved.join() === '2:15 PM,3:15 PM' && up === '3:30 PM' && seen && /^Dentist, \D*2\D+15\D+3\D+30/.test(rows()[0]) && dot(day(other)) && a._undo.visible && !a.adding && T.box(a._rows.get_first_child())[3] < 50 * scale && a._add.has_key_focus();
        return ok || [moved, up, rows(), a._trouble, a._undo.visible, a.adding, a._add.has_key_focus()];
    },
    'it is in the calendar, at that time here': async () => {
        await T.until(() => stored().includes('Dentist'), 20000);
        const [event] = stored().match(/BEGIN:VEVENT[^]*?END:VEVENT/) ?? [], stamp = `${today.getFullYear()}${String(today.getMonth() + 1).padStart(2, '0')}${String(other).padStart(2, '0')}`;
        return new RegExp(`DTSTART;TZID=[^:]+:${stamp}T141500`).test(event) && new RegExp(`DTEND;TZID=[^:]+:${stamp}T153000`).test(event) || stored();
    },
    'Undo takes it out again': async () => {
        await T.clickActor(agenda()._undo);
        const gone = await T.until(() => !rows().length, 12000);
        return gone && agenda()._none.mapped && !dot(day(other)) && !agenda()._undo.visible || rows();
    },
    'an event for all day, and one over midnight': async () => {
        const a = agenda();
        await T.clickActor(a._add);
        await T.type('Holiday');
        await T.clickActor(a._whole);
        const off = !a._from.reactive;
        await T.clickActor(a._saves);
        await T.until(() => rows().length === 1, 12000);
        await T.clickActor(a._add);
        await T.type('Night train');
        await T.clickActor(a._from);
        clear(a._from.clutter_text);
        await T.type('22');
        await T.clickActor(a._to);
        clear(a._to.clutter_text);
        await T.type('6');
        await T.clickActor(a._name);
        const note = a._note.text;
        await T.clickActor(a._saves);
        await T.until(() => rows().length === 2, 12000);
        await T.shot(`events-two-${label}`);
        const both = rows(), ok = off && both[0] === 'Holiday, All day' && both[1].startsWith('Night train, ') && note === 'Ends the next day' && dot(day(other)) && dot(day(other + 1)) && !dot(day(other + 2));
        return ok || [off, both, note, dot(day(other + 1)), dot(day(other + 2))];
    },
    'the days stay where they are while clicking through them': async () => {
        const places = () => calendar._buttons.map(b => { const [x, y, w, h] = T.box(b); return [x, y, w, h].join(); }), moved = [];
        const base = places(), size = T.box(menu.box).join();
        const look = global.stage.connect('after-paint', () => { const now = places(); if (now.join(';') !== base.join(';') || T.box(menu.box).join() !== size) moved.push([now.findIndex((p, i) => p !== base[i]), now.find((p, i) => p !== base[i]), T.box(menu.box).join()].join(' ')); });
        for (const n of [15, 8, other + 1, today.getDate(), 22, other])
            await T.clickActor(day(n));
        await T.wait(200);
        global.stage.disconnect(look);
        return !moved.length && new Set(base.map(p => p.split(',')[3])).size === 1 || [moved.slice(0, 5), base.slice(0, 9), size];
    },
    'a click leaves no ring behind, the keyboard shows one': async () => {
        const ring = a => { const s = a.get_theme_node().get_box_shadow(); return s && s.color.alpha ? s.spread : 0; };
        const next = calendar._forwardButton, back = calendar._backButton, seen = [];
        await T.clickActor(next);
        await T.wait(200);
        const under = next.get_theme_node().get_background_color().alpha;
        await T.move(300, 200);
        await T.wait(300);
        seen.push(ring(next), next.get_theme_node().get_background_color().alpha);
        await T.shot(`events-arrow-${label}`);
        await T.clickActor(calendar._backButton);
        await T.clickActor(day(other));
        await T.move(300, 200);
        await T.wait(300);
        seen.push(ring(day(other)), day(other).get_theme_node().get_background_color().alpha);
        await T.key('Tab');
        await T.wait(200);
        const at = global.stage.get_key_focus();
        seen.push(calendar.contains(at) ? ring(at) : 'elsewhere');
        await T.shot(`events-keys-${label}`);
        await T.clickActor(day(other));
        return under > 0 && seen.join() === '0,0,0,0,2' || [under, seen, `${at}`];
    },
    'after opening again they are still there': async () => {
        await close();
        await open();
        const first = agenda()._day.text === 'Today' && !rows().length;
        await T.clickActor(day(other));
        return first && rows().length === 2 && !agenda()._undo.visible || [first, rows()];
    },
    'Escape first ends adding, then closes': async () => {
        await T.clickActor(agenda()._add);
        await T.type('x');
        await T.key('Escape');
        const still = menu.isOpen && !agenda().adding && agenda()._add.has_key_focus();
        await T.key('Escape');
        return still && await T.until(() => !menu.isOpen, 2000) || [still, menu.isOpen];
    },
    'many events scroll, also with the keyboard': async () => {
        const a = agenda(), source = calendar._eventSource, real = source.getEvents;
        source.getEvents = (from) => Array.from({length: 7}, (_, i) => ({id: `${i}`, summary: `Number ${i} with a title that is too long for one line of this`, date: new Date(from.getTime() + i * 36e5), end: new Date(from.getTime() + (i + 1) * 36e5)}));
        await open();
        a.refresh();
        await T.wait(300);
        const last = a._rows.get_last_child();
        last.grab_key_focus();
        await T.wait(200);
        const [, y, , h] = T.box(last), [, ly, , lh] = T.box(a._list);
        await T.shot(`events-many-${label}`);
        const result = y >= ly - 1 && y + h <= ly + lh + 1 && inside() || [y, h, ly, lh, inside()];
        delete source.getEvents;
        void real;
        await close();
        return result;
    },
    'what is missing is said before anything is typed': async () => {
        const a = agenda(), real = a._ask, seen = [];
        for (const error of ['missing', 'hidden', 'readonly']) {
            a._calendar = null;
            a._ask = () => Promise.resolve({error, calendar: 'Personal'});
            await open();
            await T.clickActor(a._add);
            await T.type('Lost');
            seen.push([a._note.text, a._saves.reactive, T.box(a._note)[1] + T.box(a._note)[3] <= T.box(a.actor)[1] + T.box(a.actor)[3]]);
            await T.shot(`events-${error}-${label}`);
            await close();
        }
        delete a._ask;
        void real;
        return seen.every(([t, on, fits]) => /Data Server|Personal/.test(t) && !on && fits) || seen;
    },
    'today stays a circle while another day is chosen': async () => {
        await open();
        const was = T.box(day(today.getDate()));
        await T.clickActor(day(other));
        const now = T.box(day(today.getDate()));
        await close();
        return was.join() === now.join() && Math.abs(now[2] - now[3]) <= 1 || [was, now];
    },
    'with a calendar app, events and the message open it': async () => {
        const a = agenda(), {_eventsItem: theirs} = dateMenu, mine = theirs._calendarApp, launched = [];
        theirs._calendarApp = {get_id: () => 'made-up.desktop', launch: () => launched.push(1)};
        await open();
        await T.clickActor(day(other));
        const row = a._rows.get_first_child(), marked = row.has_style_class_name('opens');
        await T.clickActor(row);
        await T.until(() => a._opens.mapped && a._event?.read, 12000);
        await T.wait(200);
        await T.shot(`events-edit-${label}`);
        await T.clickActor(a._opens);
        const once = launched.length === 1 && await T.until(() => !menu.isOpen, 2000);
        a._calendar = null;
        a._ask = () => Promise.resolve({error: 'hidden', calendar: 'Personal'});
        await open();
        await T.clickActor(a._add);
        await T.wait(200);
        await T.shot(`events-open-${label}`);
        const [, y, , h] = T.box(a.actor), [, by, , bh] = T.box(a._opens), fits = by + bh <= y + h;
        await T.clickActor(a._opens);
        const twice = launched.length === 2;
        delete a._ask;
        theirs._calendarApp = mine;
        await close();
        return marked && once && twice && fits || [marked, once, twice, fits];
    },
    'a failure keeps what was typed': async () => {
        const a = agenda();
        a._calendar = 'Personal';
        a._ask = () => Promise.resolve({error: 'failed'});
        await open();
        await T.clickActor(a._add);
        await T.type('Keep me');
        await T.key('Return');
        await T.wait(300);
        const result = a.adding && a._name.text === 'Keep me' && /could not/.test(a._note.text) && a._saves.reactive || [a.adding, a._name.text, a._note.text];
        delete a._ask;
        await close();
        return result;
    },
    'switched off, GNOME has its own list again, and on again ours': async () => {
        const uuid = 'win11-taskbar@azwad.local', manager = Main.extensionManager;
        manager.disableExtension(uuid);
        await T.wait(1500);
        const {_eventsItem: theirs} = dateMenu;
        menu.open();
        await T.wait(500);
        const back = theirs.visible && !Object.hasOwn(menu, 'close') && !calendar.get_parent().get_children().some(c => c.has_style_class_name?.('win11-agenda'));
        menu.close();
        await T.wait(3000);
        manager.enableExtension(uuid);
        await T.until(() => T.bar?.tray?._clock, 15000);
        await T.wait(800);
        await open();
        const again = !theirs.visible && agenda().actor.mapped;
        await close();
        return back && again || [back, again];
    },
});
