// With the Settings app installed, everything that opened GNOME's settings opens its pages.
const home = GLib.getenv('HOME'), note = `${home}/opened`, dir = `${home}/.local/share/applications`, bin = `${home}/win11-settings`;
await T.until(() => !Main.overview.visible);
const read = () => GLib.file_test(note, GLib.FileTest.EXISTS) ? new TextDecoder().decode(GLib.file_get_contents(note)[1]).trim() : '';
const opened = async page => { const ok = await T.until(() => read() === page, 2000); const was = read(); GLib.unlink(note); return ok || was; };
GLib.mkdir_with_parents(dir, 0o755);
GLib.file_set_contents(bin, `#!/bin/sh\necho "\${1:-none}" > "${note}"\n`); GLib.chmod(bin, 0o755);
GLib.unlink(`${dir}/win11-settings.desktop`);
GLib.file_set_contents(`${dir}/win11-settings.desktop`, `[Desktop Entry]\nType=Application\nName=Settings\nExec=${bin} %u\nIcon=org.gnome.Settings\n`);
const item = name => { const all = []; const walk = a => a.get_children().forEach(c => { if (c.mapped && c.text === name) all.push(c); walk(c); }); walk(global.stage); return all[0]; };
const pick = async name => { await T.until(() => item(name), 1500); await T.clickActor(item(name)); };
return await T.checks({
    'the app is found': () => T.until(() => Shell.AppSystem.get_default().lookup_app('win11-settings.desktop')?.get_app_info().get_commandline().startsWith(home), 12000),
    'Start, right click: Power options': async () => { await T.clickActor(T.bar._bars[0].startButton, 3); await pick('Power options'); return opened('power'); },
    'Settings': async () => { await T.clickActor(T.bar._bars[0].startButton, 3); await pick('Settings'); return opened('home'); },
    'Installed apps': async () => { await T.clickActor(T.bar._bars[0].startButton, 3); await pick('Installed apps'); return opened('installed-apps'); },
    'the taskbar menu': async () => { const [x, y, w] = T.box(T.bar._bars[0]._center); await T.click(x + w + 12, y + 24, 3); await pick('Taskbar settings'); return opened('taskbar'); },
});
