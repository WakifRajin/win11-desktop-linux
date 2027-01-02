// The Open window of other programs is ours, in front of the program that asked, as with -m 2 -s 1920x1080.
const P = GLib.getenv('WIN11_EXPLORER'), home = GLib.getenv('HOME'), root = P.replace('file-explorer/file-explorer', '');
if (home === `/home/${GLib.get_user_name()}`)
    return `not a test home: ${home}`;
const spawn = (env, ...a) => { const l = Gio.SubprocessLauncher.new(0); Object.entries(env).forEach(([k, v]) => l.setenv(k, v, true)); return l.spawnv(a); };
const run = (...a) => new Promise(done => spawn({}, ...a).wait_async(null, done));
const all = () => global.get_window_actors().map(a => a.meta_window).filter(w => [0, 3, 4].includes(w.window_type)), find = re => all().find(w => re.test(w.title));
const has = name => Gio.DBus.session.call_sync('org.freedesktop.DBus', '/', 'org.freedesktop.DBus', 'NameHasOwner', new GLib.Variant('(s)', [name]), null, 0, 2000, null).deepUnpack()[0];
await run('bash', '-c', `cd "${home}"; mkdir -p Pick/Folder; echo x > Pick/one.txt; echo y > Pick/two.md; mkdir -p ~/.local/share/applications; cp "${root}file-explorer/win11-file-explorer.desktop" "${root}settings/win11-settings.desktop" ~/.local/share/applications/; mkdir -p ~/.local/bin; ln -sf "${P}" ~/.local/bin/win11-file-explorer; export PATH="$HOME/.local/bin:$PATH"; python3 "${P}" --make-default > ~/default.txt 2>&1`);
await T.until(() => Shell.AppSystem.get_default().lookup_app('win11-settings.desktop'), 12000);
await T.until(() => has('org.freedesktop.impl.portal.desktop.win11explorer'), 9000);
const portal = spawn({XDG_DESKTOP_PORTAL_DIR: `${home}/.local/share/win11-file-explorer/portals`, XDG_CURRENT_DESKTOP: 'ubuntu:GNOME'}, ['/usr/libexec', '/usr/lib'].map(d => `${d}/xdg-desktop-portal`).find(f => GLib.file_test(f, GLib.FileTest.EXISTS)), '-r');
// It first starts other helpers, which can take long.
let offered = false;
const look = () => Gio.DBus.session.call('org.freedesktop.portal.Desktop', '/org/freedesktop/portal/desktop', 'org.freedesktop.DBus.Introspectable', 'Introspect', null, null, 2, 2000, null, (b, r) => {
    try { offered = b.call_finish(r).deepUnpack()[0].includes('portal.FileChooser'); } catch { /* not there yet */ }
});
for (let i = 0; i < 40 && (i < 3 || !offered); i++) {
    look();
    await T.wait(500);
}
let n = 0;
const ask = (method, options) => new Promise((done, fail) => {
    const token = `t${++n}`, bus = Gio.DBus.session, path = `/org/freedesktop/portal/desktop/request/${bus.get_unique_name().slice(1).replaceAll('.', '_')}/${token}`;
    const id = bus.signal_subscribe(null, 'org.freedesktop.portal.Request', 'Response', path, null, 0, (_b, _s, _p, _i, _n, v) => { bus.signal_unsubscribe(id); done(v.recursiveUnpack()); });
    bus.call('org.freedesktop.portal.Desktop', '/org/freedesktop/portal/desktop', 'org.freedesktop.portal.FileChooser', method,
        new GLib.Variant('(ssa{sv})', ['', 'Pick something', {handle_token: new GLib.Variant('s', token), ...options}]), null, 0, -1, null, (b, r) => { try { b.call_finish(r); } catch (e) { fail(e); } });
});
const folder = {current_folder: new GLib.Variant('ay', [...new TextEncoder().encode(`${home}/Pick`), 0])};
const dialog = () => find(/^Pick something/), focus = () => global.display.focus_window;
await T.move(GLib.getenv('TEST_X11') ? 700 : 900, 500);
spawn({}, root + 'settings/settings', 'colors'); await T.until(() => find(/Settings/), 9000); await T.wait(900);
let answer, took;
const result = await T.checks({
    'our window comes, in front and in use': async () => { const t = GLib.get_monotonic_time(); answer = ask('OpenFile', folder); await T.until(dialog, 12000); took = Math.round((GLib.get_monotonic_time() - t) / 1000); await T.wait(900); await T.shot('picker', [0, 0, 1920, 1080]); return !!dialog() && focus() === dialog(); },
    'a click on the program leads back to it': async () => { const r = find(/Settings/).get_frame_rect(); Main.activateWindow(find(/Settings/)); await T.wait(600); return focus() === dialog() || `${focus()?.title} ${r.width}`; },
    'the taskbar shows the program in use, not File Explorer': () => { const walk = a => [a, ...a.get_children().flatMap(walk)], on = walk(Main.uiGroup.get_children().find(c => c.name === 'win11Taskbar')).filter(b => b.app && b.has_style_class_name?.('active')).map(b => b.app.get_name()); return on.join() === 'Settings' || `${on.join()}: ${all().map(w => [w.title, w.get_wm_class(), w.get_wm_class_instance(), w.appears_focused])}`; },
    'a file is picked with the keys': async () => { await T.type('one'); await T.key('Return'); const [code, results] = await Promise.race([answer, T.wait(5000).then(() => ['nothing', {}])]); return code === 0 && results.uris[0].endsWith('/Pick/one.txt') || JSON.stringify([code, results]); },
    'and the program is in use again': async () => { await T.wait(700); return !dialog() && focus() === find(/Settings/); },
    'Escape cancels': async () => { const a = ask('SaveFile', {...folder, current_name: new GLib.Variant('s', 'new.txt')}); await T.until(dialog, 12000); await T.wait(700); await T.shot('picker-save', [0, 0, 1920, 1080]); await T.key('Escape'); return (await Promise.race([a, T.wait(5000).then(() => ['nothing'])]))[0] === 1; },
});
portal.force_exit();
return {...result, 'opened after (ms)': took};
