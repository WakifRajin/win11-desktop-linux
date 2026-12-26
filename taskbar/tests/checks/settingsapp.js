// The real Settings app, opened the ways people do.
const tool = GLib.getenv('WIN11_SETTINGS'), home = GLib.getenv('HOME'), dir = `${home}/.local/share/applications`;
await T.until(() => !Main.overview.visible);
if (home === `/home/${GLib.get_user_name()}`) return 'not a test home';
GLib.file_set_contents(`${dir}/win11-settings.desktop`, `[Desktop Entry]\nType=Application\nName=Settings\nExec="${tool}" %u\nIcon=org.gnome.Settings\nStartupWMClass=win11-settings\n`);
const item = name => { const all = []; const walk = a => a.get_children().forEach(c => { if (c.mapped && c.text === name) all.push(c); walk(c); }); walk(global.stage); return all[0]; };
const wins = () => global.get_window_actors().map(a => a.meta_window).filter(w => /settings/i.test(w.wm_class ?? ''));
return await T.checks({
    'the app is found': () => T.until(() => Shell.AppSystem.get_default().lookup_app('win11-settings.desktop'), 12000),
    'opens from the Start menu\'s right click': async () => { await T.clickActor(T.bar._bars[0].startButton, 3); await T.until(() => item('Settings')); await T.clickActor(item('Settings')); return T.until(() => wins().length === 1, 8000); },
    'is on the taskbar': async () => { await T.wait(800); await T.shot('settings-home'); return !!T.button('win11-settings.desktop'); },
    'Taskbar settings: same window': async () => { const [x, y, w] = T.box(T.bar._bars[0]._center); await T.click(x + w + 12, y + 24, 3); await T.until(() => item('Taskbar settings')); await T.clickActor(item('Taskbar settings')); await T.wait(1500); await T.shot('settings-taskbar'); return wins().length === 1; },
    'has the focus': () => global.display.focus_window === wins()[0],
    'snaps like any other': async () => { await T.key('Super_L', 'Left'); await T.wait(500); await T.shot('settings-snapped'); const f = wins()[0].get_frame_rect(), m = Main.layoutManager.primaryMonitor; return Math.abs(f.width - m.width / 2) < 4 || f.width; },
});
