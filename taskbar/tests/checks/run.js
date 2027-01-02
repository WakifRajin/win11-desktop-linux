// Win+R: the box, its list, what it opens, and what it says when there is no such thing.
const home = GLib.get_home_dir(), history = () => global.settings.get_strv('command-history');
if (!home.startsWith('/tmp/')) return 'not in the home of the tests';
const {run} = await import(T.ext('win11-taskbar@azwad.local').dir.get_child('lib').get_child('run.js').get_uri());
const work = `${home}/run tests`, said = `${work}/said`, read = () => { try { return new TextDecoder().decode(GLib.file_get_contents(said)[1]); } catch { return ''; } };
GLib.mkdir_with_parents(work, 0o755);
const put = (name, text, mode) => { const f = `${work}/${name}`; GLib.file_set_contents(f, text); GLib.chmod(f, mode); return f; };
const program = put('tell it', `#!/bin/sh\necho "$PWD|$@" > "${said}"\n`, 0o755);
put('notes.txt', 'text', 0o644);
const settingsApp = () => Shell.AppSystem.get_default().lookup_app('win11-settings.desktop');
if (!settingsApp()) {       // as where nothing is installed
    GLib.mkdir_with_parents(`${home}/.local/share/applications`, 0o755);
    GLib.file_set_contents(`${home}/.local/share/applications/win11-settings.desktop`, `[Desktop Entry]\nType=Application\nName=Settings\nExec="${GLib.getenv('WIN11_EXPLORER').replace('file-explorer/file-explorer', 'settings/settings')}" %u\n`);
}
await T.until(() => !Main.overview.visible);
await T.wait(800);
global.settings.set_strv('command-history', ['calc', `${home}/nothing`, 'cmd']);
const box = () => T.bar.run.box, entry = () => box()._entry, text = () => entry().text, rows = () => box()._rows.get_children().map(r => r.accessible_name);
const open = async () => { if (!box()?.isOpen) { await T.key('Super_L', 'r'); await T.until(() => box()?.isOpen); await T.wait(350); } };
const type = async t => { entry().text = t; await T.wait(150); };
const enter = async () => { await T.key('Return'); await T.wait(300); };
const area = Main.layoutManager.getWorkAreaForMonitor(Main.layoutManager.primaryIndex);
const opens = []; // what would be opened, without opening it
const launch = Gio.AppInfo.launch_default_for_uri, browser = !!Gio.AppInfo.get_default_for_uri_scheme('https');
const uris = async t => { opens.length = 0; Gio.AppInfo.launch_default_for_uri = uri => (opens.push(uri), true); try { const r = run(t); return [r, ...opens].join(' '); } catch (e) { return e.message; } finally { Gio.AppInfo.launch_default_for_uri = launch; } };
const is = async (t, uri) => { const r = await uris(t); return r === `true ${uri}` || [t, r]; };
const result = await T.checks({
    'Win+R opens it at the bottom left': async () => {
        await open(); const [x, y, w, h] = T.box(box().box); await T.shot('run');
        return x === area.x + 12 && Math.abs(area.y + area.height - y - h - 12) <= 6 && w === 412 && h < 260 || [x, y, w, h, area.height];
    },
    'the last one is there and selected': () => text() === 'cmd' && entry().clutter_text.get_selection() === 'cmd' && global.stage.key_focus === entry().clutter_text || [text(), entry().clutter_text.get_selection()],
    'all texts are whole': () => { const all = []; const go = a => { if (a instanceof St.Label && a.mapped && a.clutter_text.get_layout().is_ellipsized()) all.push(a.text); a.get_children().forEach(go); }; go(box().box); return !all.length || all; },
    'the keys go through the list': async () => {
        await T.key('Down'); const a = [box()._list.visible && T.box(box()._list)[0] === T.box(entry())[0], text(), rows().length]; await T.shot('run-list'); await T.key('Down'); await T.key('Down'); const b = text(); await T.key('Down'); const c = text(); await T.key('Up');
        return a.join() === 'true,cmd,3' && b === 'calc' && c === 'calc' && text() === `${home}/nothing` || [a, b, c, text()];
    },
    'Escape closes the list first': async () => { await T.key('Escape'); await T.wait(200); return !box()._list.visible && box().isOpen || [box()._list.visible, box().isOpen]; },
    'the arrow shows it, a click takes one': async () => {
        const [x, y, w, h] = T.box(entry()); await T.click(x + w - 14, y + h / 2); await T.wait(200); const shown = box()._list.visible;
        await T.clickActor(box()._rows.get_child_at_index(1)); await T.wait(200);
        return shown && !box()._list.visible && box().isOpen && text() === `${home}/nothing` || [shown, box()._list.visible, box().isOpen, text()];
    },
    'typing offers what fits': async () => { await type('ca'); const r = rows().join(); return box()._list.visible && r === 'calc' || r; },
    'and the files of a folder': async () => { await type(`${work}/n`); const ok = await T.until(() => box()._list.visible && rows().includes(`${work}/notes.txt`), 2000); return ok || rows(); },
    'nothing typed, no OK': async () => { await type(''); return !box()._ok.reactive && !box()._list.visible; },
    'what is not there is said': async () => {
        await type('no-such-thing-here'); await enter(); await T.shot('run-error'); const a = box()._note.visible && /cannot be found/.test(box()._said.text) && box()._ok.width < 140 && T.box(box()._ok)[0] > T.box(box().box)[0] + 250 && box()._name.text === 'no-such-thing-here';
        await enter(); return a && box().isOpen && !box()._note.visible && text() === 'no-such-thing-here' && entry().clutter_text.get_selection() === text() && !history().includes(text()) || [a, box().isOpen, text()];
    },
    'a program with words of its own runs': async () => {
        await type(`"${program}" one "two three"`); await enter(); const ok = await T.until(() => read().includes('|one two three'), 3000);
        return ok && !box().isOpen && history().at(-1).startsWith('"') || [read(), box().isOpen, history()];
    },
    'from the home folder': () => read().split('|')[0] === home || read(),
    'a click elsewhere closes it': async () => { await open(); await T.click(area.x + area.width - 300, area.y + 200); return await T.until(() => !box().isOpen, 1500); },
    'the title bar moves it': async () => {
        await open(); const [x, y] = T.box(box().box), m = T.seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE), now = () => GLib.get_monotonic_time();
        await T.move(x + 120, y + 14); m.notify_button(now(), Clutter.BUTTON_PRIMARY, Clutter.ButtonState.PRESSED); await T.wait(60);
        for (let i = 1; i <= 10; i++) { m.notify_absolute_motion(now(), x + 120 + 30 * i, y + 14 - 20 * i); await T.wait(16); }
        m.notify_button(now(), Clutter.BUTTON_PRIMARY, Clutter.ButtonState.RELEASED); await T.wait(300); const [a, b] = T.box(box().box); await T.shot('run-moved');
        return Math.abs(a - x - 300) <= 2 && Math.abs(b - y + 200) <= 2 && box().isOpen || [a - x, b - y];
    },
    'the cross closes it, and it is back in its place': async () => {
        const [x, y, w] = T.box(box().box); await T.click(x + w - 20, y + 14); const gone = await T.until(() => !box().isOpen, 1500); await open(); const at = T.box(box().box)[0];
        return gone && at === area.x + 12 || [gone, at];
    },
    'Tab goes to the buttons': async () => { await open(); await T.key('Tab'); const a = `${global.stage.key_focus}`, first = global.stage.key_focus === box()._ok; await T.key('Tab'); const b = `${global.stage.key_focus}`, then = global.stage.key_focus === box()._others[0]; await T.shot('run-tab'); await enter(); return first && then && !box().isOpen || [a, b]; },
    'over Start as well': async () => { await T.key('Super_L'); await T.until(() => T.bar.start.isOpen); await T.wait(300); await open(); const r = box().isOpen && !T.bar.start.isOpen; await T.key('Escape'); await T.until(() => !box().isOpen); return r; },
    'from Win+X too': async () => {
        await T.key('Super_L', 'x'); await T.wait(500); const item = [...T.bar.flyouts._menus].flatMap(m => m._getMenuItems()).find(i => i.label?.text === 'Run');
        await T.clickActor(item); const ok = await T.until(() => box().isOpen, 1500); await T.wait(300); const typing = global.stage.key_focus === entry().clutter_text; await T.key('Escape'); await T.until(() => !box().isOpen); return ok && typing || [ok, typing];
    },
    'light': async () => { const i = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'}); i.set_string('color-scheme', 'prefer-light'); await T.wait(500); await open(); await T.shot('run-light'); await T.key('Down'); await T.wait(150); await T.shot('run-light-list'); await T.key('Escape'); await T.key('Escape'); i.set_string('color-scheme', 'prefer-dark'); await T.wait(300); return !box().isOpen; },
    'folders': async () => { const r = [await is('~', `file://${home}`), await is('.', `file://${home}`), await is('explorer ~', `file://${home}`), await is('explorer.exe "~/run tests"', `file://${home}/run%20tests`)]; return r.every(x => x === true) || r; },
    'with spaces, quoted or not': async () => { const uri = Gio.File.new_for_path(`${work}/notes.txt`).get_uri(), r = [await is(`${work}/notes.txt`, uri), await is(`"${work}/notes.txt"`, uri), await is('run tests/notes.txt', uri), await is('~/run tests/notes.txt', uri)]; return r.every(x => x === true) || r; },
    'words of Windows for folders': async () => { const r = [await is('%temp%', `file://${GLib.get_tmp_dir()}`), await is('%USERPROFILE%', `file://${home}`), await is('shell:startup', `file://${GLib.get_user_config_dir()}/autostart`), await is('shell:RecycleBinFolder', 'trash:///'), await is('\\\\server\\my share', 'smb://server/my%20share')]; return r.every(x => x === true) || r; },
    'addresses': async () => { const r = [await is('www.example.org', 'https://www.example.org'), await is('github.com/some/thing', 'https://github.com/some/thing'), await is('https://example.org/?a=b', 'https://example.org/?a=b')]; return r.every(x => browser ? x === true : /no app to open “https”/.test(x)) || r; },
    'a wrong name is no address': () => !run('notes-that-are-gone.txt') && !run('C:\\Windows') && !run('shell:nonsense') && !run('/no/such/file'),
    'an address nothing is made for': async () => { const r = await uris('nothing:here'); return /no app to open “nothing”/.test(r) || r; },
    'Browse takes the file that is chosen': async () => {
        const name = 'org.freedesktop.portal.Desktop', bus = Gio.DBus.session, uri = Gio.File.new_for_path(`${work}/notes.txt`).get_uri();
        const portal = Gio.DBusExportedObject.wrapJSObject('<node><interface name="org.freedesktop.portal.FileChooser"><method name="OpenFile"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method></interface></node>', {
            OpenFileAsync([, , options], call) {
                const path = `/org/freedesktop/portal/desktop/request/${call.get_sender().slice(1).replaceAll('.', '_')}/${options.handle_token.unpack()}`;
                call.return_value(new GLib.Variant('(o)', [path]));
                const results = {uris: new GLib.Variant('as', [uri])};
                GLib.timeout_add(0, 1500, () => (bus.emit_signal(null, path, 'org.freedesktop.portal.Request', 'Response', new GLib.Variant('(ua{sv})', [0, results])), false));
            },
        });
        portal.export(bus, '/org/freedesktop/portal/desktop');
        const mine = await new Promise(r => { const id = Gio.bus_own_name_on_connection(bus, name, Gio.BusNameOwnerFlags.NONE, () => r(id), () => r(0)); });
        if (!mine) { portal.unexport(); return 'another portal is there'; }
        await open(); await type('before'); await T.clickActor(box()._others[1]); const gone = await T.until(() => !box().isOpen, 1000);
        await T.until(() => box().isOpen, 3000); await T.wait(300); const a = text(); await T.key('Escape'); await T.until(() => !box().isOpen);
        Gio.bus_unown_name(mine); portal.unexport();
        return gone && a === `"${work}/notes.txt"` || [gone, a];
    },
    'names of Windows open what does the same': async () => {
        await T.until(settingsApp, 12000);
        const names = () => global.display.list_all_windows().map(w => w.get_wm_class()).sort(), bad = [];
        for (const [name, wanted] of [['ms-settings:display', /settings/i], ['taskmgr', /task.?manager/i]]) {
            const before = names().length, r = run(name);
            if (!r || !await T.until(() => names().length > before && names().some(n => wanted.test(n)), 8000)) bad.push([name, r, names()]);
        }
        return !bad.length || bad;
    },
    'nothing is left open': () => Main.modalCount === 0 || Main.modalCount,
});
return result;
