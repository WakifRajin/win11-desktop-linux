// Events under the calendar: changing, moving and deleting one, taking that back, single days of one that repeats, and those
// that cannot be changed here. The calendar service has a folder of its own in here (TEST_CALENDARS=1).
const St = (await import('gi://St')).default, light = !!GLib.getenv('WIN11_TEST_LIGHT'), label = light ? 'light' : 'dark';
if (!GLib.get_home_dir().startsWith(GLib.getenv('XDG_RUNTIME_DIR').replace(/\/run$/, '')))
    return {'a private home folder': 'FAIL'};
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
const a = agenda(), pad = n => String(n).padStart(2, '0'), stamp = n => `${today.getFullYear()}${pad(today.getMonth() + 1)}${pad(n)}`;
const put = lines => a._ask({do: 'restore', source: 'system-calendar', event: ['BEGIN:VEVENT', 'DTSTAMP:20270101T000000Z', ...lines, 'END:VEVENT', ''].join('\r\n')});
const event = uid => stored().match(/BEGIN:VEVENT[^]*?END:VEVENT/g)?.filter(e => e.includes(`UID:${uid}\r`)) ?? [];
const fill = async (entry, text) => { await T.clickActor(entry); entry.clutter_text.set_selection(0, -1); entry.clutter_text.delete_selection(); await T.type(text); };
const edit = async n => { await T.clickActor(a._rows.get_child_at_index(n)); await T.until(() => a._event?.read || a._trouble, 3500); await T.wait(250); };
// GNOME builds the month anew when events arrive, and a click in that moment is lost.
const pick = async n => { for (let i = 0; i < 4 && calendar._selectedDate.getDate() !== n; i++) await T.clickActor(day(n)); };
const shows = async (n, want) => { await pick(n); return T.until(() => rows().join('|').match(want), 3500); };
const free = n => shows(n, /^$/);
const fits = () => { const [px, py, pw, ph] = T.box(a.actor); return [a._name, a._note, a._opens, a._deletes, a._saves].filter(p => p.mapped).every(p => { const [x, y, w, h] = T.box(p); return x >= px && y >= py && x + w <= px + pw && y + h <= py + ph; }); };
await open();
await a._ask({do: 'look'});
await put(['UID:one', 'SUMMARY:Dentist', `DTSTART:${stamp(5)}T090000`, `DTEND:${stamp(5)}T100000`, 'LOCATION:Room 5']);
await put(['UID:days', 'SUMMARY:Trip', `DTSTART;VALUE=DATE:${stamp(18)}`, `DTEND;VALUE=DATE:${stamp(21)}`]);
await put(['UID:often', 'SUMMARY:Standup', `DTSTART:${stamp(7)}T080000`, `DTEND:${stamp(7)}T081500`, 'RRULE:FREQ=DAILY;COUNT=4']);
await put(['UID:meet', 'SUMMARY:Call', `DTSTART:${stamp(15)}T090000`, `DTEND:${stamp(15)}T100000`, 'ORGANIZER:mailto:a@example.org', 'ATTENDEE:mailto:b@example.org']);
await T.until(() => dot(day(5)) && dot(day(15)), 8000);
return T.checks({
    'a click on an event shows it in the form, at the same size': async () => {
        const seen = await shows(5, /^Dentist, /), [, , , high] = T.box(menu.box);
        let go;
        const real = a._ask, wait = new Promise(resolve => (go = resolve));
        a._ask = async request => { await wait; return real.call(a, request); };
        await T.clickActor(a._rows.get_first_child());
        const at_once = a.adding && a._name.text === 'Dentist' && a._from.text === '9:00 AM' && a._to.text === '10:00 AM' && !a._saves.reactive && !a._deletes.reactive;
        delete a._ask;
        go();
        await T.until(() => a._event.read, 3500);
        await T.wait(250);
        await T.shot(`change-form-${label}`);
        return seen && at_once && a._saves.reactive && a._deletes.mapped && a._name.clutter_text.has_key_focus() && T.box(menu.box)[3] === high && fits() && inside() === true ||
            [seen, at_once, a._trouble, a._name.clutter_text.has_key_focus(), high, T.box(menu.box), fits(), inside()];
    },
    'a new title and time, with the keyboard': async () => {
        await T.type(' again');
        await T.key('Tab');
        await T.key('Tab');
        await T.type('11:30');
        await T.key('Return');
        const seen = await T.until(() => /^Dentist again, \D*11\D+30\D+12\D+30/.test(rows()[0]), 3500);
        await T.shot(`change-done-${label}`);
        return seen && rows().length === 1 && a._undo.visible && !a.adding || [rows(), a._trouble, a._note.text];
    },
    'the rest of it is kept': async () => {
        const kept = await T.until(() => event('one')[0]?.includes('T113000'), 20000);
        return kept && event('one').length === 1 && event('one')[0].includes('LOCATION:Room 5') || event('one');
    },
    'Undo brings back how it was': async () => {
        await T.clickActor(a._undo);
        return await T.until(() => /^Dentist, \D*9\D+00/.test(rows()[0]), 3500) && rows().length === 1 || rows();
    },
    'another day above moves it there': async () => {
        await edit(0);
        await pick(13);
        const still = a.adding && a._name.text === 'Dentist';
        await T.clickActor(a._saves);
        const there = await T.until(() => /^Dentist, \D*9\D+00/.test(rows()[0]), 3500);
        return still && there && a._undo.visible && await free(5) && !dot(day(5)) || [still, there, rows(), dot(day(5))];
    },
    'opened and saved without a change, nothing is written': async () => {
        await shows(13, /^Dentist/);
        const real = a._ask, asked = [];
        a._ask = request => { asked.push(request.do); return real.call(a, request); };
        await edit(0);
        await T.clickActor(a._saves);
        delete a._ask;
        return asked.join() === 'read' && !a.adding && !a._undo.visible || [asked, a.adding];
    },
    'deleted, and back with Undo': async () => {
        await edit(0);
        await T.clickActor(a._deletes);
        const gone = await T.until(() => !rows().length, 3500), offered = a._undo.visible;
        await T.shot(`change-deleted-${label}`);
        await T.clickActor(a._undo);
        const back = await T.until(() => /^Dentist, /.test(rows()[0]), 3500);
        return gone && offered && back || [gone, offered, rows()];
    },
    'the Delete key on an event': async () => {
        a._rows.get_first_child().grab_key_focus();
        await T.key('Delete');
        const gone = await T.until(() => !rows().length, 3500);
        return gone && a._undo.visible && !a.adding && menu.isOpen || [gone, a._undo.visible, a.adding, menu.isOpen];
    },
    'one of several days keeps its length when moved': async () => {
        await shows(19, /^Trip, All day/);
        await edit(0);
        const note = a._note.text;
        await T.shot(`change-days-${label}`);
        await pick(23);
        await T.clickActor(a._saves);
        await T.until(() => !a.adding, 3500);
        await T.until(() => dot(day(24)) && !dot(day(18)), 8000);
        const dots = [18, 21, 22, 23, 24, 25].map(n => dot(day(n)) ? 1 : 0).join('');
        return note === 'Lasts 3 days' && dots === '001110' || [note, dots];
    },
    'one day of an event that repeats': async () => {
        await shows(8, /^Standup, /);
        await edit(0);
        const note = a._note.text;
        await fill(a._name, 'Standup at ten');
        await fill(a._from, '10');
        await T.clickActor(a._saves);
        const seen = await T.until(() => /^Standup at ten, \D*10\D+00/.test(rows()[0]), 3500), undo = a._undo.visible;
        const others = await shows(7, /^Standup, \D*8/) && await shows(9, /^Standup, \D*8/) && await shows(10, /^Standup, \D*8/);
        return note === 'Changes only this day' && seen && !undo && !!others || [note, seen, undo, rows()];
    },
    'deleting one day of it asks first': async () => {
        await shows(9, /^Standup, /);
        await edit(0);
        await T.clickActor(a._deletes);
        await T.wait(200);
        await T.shot(`change-sure-${label}`);
        const asked = a.adding && /cannot be undone/.test(a._note.text) && fits();
        await T.clickActor(a._deletes);
        const gone = await T.until(() => !rows().length, 3500), others = await shows(8, /at ten/) && await shows(10, /^Standup, /);
        return asked && gone && !!others || [asked, gone, rows()];
    },
    'Escape leaves it as it was': async () => {
        await shows(10, /^Standup, /);
        await edit(0);
        await T.type('x');
        await T.key('Escape');
        const still = menu.isOpen && !a.adding && /^Standup, /.test(rows()[0]);
        await T.clickActor(a._add);
        const clean = a._name.text === '' && !a._deletes.visible && !a._event;
        await T.key('Escape');
        return still && clean || [still, clean];
    },
    'one with guests is for a calendar app': async () => {
        await shows(15, /^Call, /);
        await edit(0);
        await T.shot(`change-meeting-${label}`);
        const said = /invited/.test(a._note.text) && !a._saves.reactive && !a._deletes.visible && fits();
        await T.key('Escape');
        return said || [a._note.text, a._saves.reactive, a._deletes.visible];
    },
    'deleted somewhere else meanwhile': async () => {
        await shows(10, /^Standup, /);
        const real = a._ask;
        a._ask = () => Promise.resolve({error: 'failed', text: 'gone'});
        await edit(0);
        const said = /could not be read/.test(a._note.text) && !a._saves.reactive;
        void real;
        delete a._ask;
        await close();
        return said && !a.adding || a._note.text;
    },
});
