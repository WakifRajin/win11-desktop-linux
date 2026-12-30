// GNOME's Settings and Files make way: in Start, in search, in the shell's own menus and for the keys.
const home = GLib.getenv('HOME'), dir = `${home}/.local/share/applications`, sys = Shell.AppSystem.get_default();
if (home === `/home/${GLib.get_user_name()}`) return 'not a test home';
await T.until(() => !Main.overview.visible);
const note = `${home}/opened`, S = 'org.gnome.Settings.desktop', F = 'org.gnome.Nautilus.desktop';
for (const [name, title, type] of [['win11-settings', 'Settings', ''], ['win11-file-explorer', 'File Explorer', 'inode/directory;']]) {
    GLib.file_set_contents(`${home}/${name}`, `#!/bin/sh\n[ "$1" = --search-entries ] && exec "${GLib.getenv('WIN11_SETTINGS')}" --search-entries\necho "${name} $1" > "${note}"\n`); GLib.chmod(`${home}/${name}`, 0o755);
    GLib.unlink(`${dir}/${name}.desktop`);
    GLib.file_set_contents(`${dir}/${name}.desktop`, `[Desktop Entry]\nType=Application\nName=${title}\nExec=${home}/${name} %U\nMimeType=${type}\n`);
}
const read = () => GLib.file_test(note, GLib.FileTest.EXISTS) ? new TextDecoder().decode(GLib.file_get_contents(note)[1]).trim() : '';
const opened = async (...what) => { const ok = await T.until(() => what.includes(read()), 2500); const was = read(); GLib.unlink(note); return ok || was; };
const {start, oldApps} = T.bar;
const texts = root => { const all = []; const walk = a => a.get_children().forEach(c => { if (c.text && c.mapped) all.push(c.text); walk(c); }); walk(root); return all; };
return await T.checks({
    'ours are found': async () => { await T.until(() => sys.lookup_app('win11-settings.desktop')?.get_app_info().get_commandline().startsWith(home) && sys.lookup_app('win11-file-explorer.desktop'), 12000);
        sys.lookup_app('win11-file-explorer.desktop').get_app_info().set_as_default_for_type('inode/directory'); await T.wait(300); return !!oldApps.replacement(S) && !!oldApps.replacement(F) || [!!oldApps.replacement(S), !!oldApps.replacement(F)]; },
    'All apps: ours only': () => { T.bar.settings.set_string('start-view', 'list'); start._apps.fill(); const names = []; const walk = a => a.get_children().forEach(c => { if (c.text) names.push(c.text); walk(c); }); walk(start._apps.content); return new Set(names).has('Settings') && names.filter(n => n === 'Settings').length <= 2 && !names.includes('Files') && names.includes('File Explorer') || names.filter(n => /sett|file/i.test(n)); },
    'searching settings: ours is the best match': async () => { await T.key('Super_L'); await T.wait(300); await T.type('settings'); await T.wait(1200); await T.shot('search-settings'); await T.key('Return'); return opened('win11-settings home', 'win11-settings'); },
    'a page of GNOME\'s Settings opens our page': async () => { await T.key('Super_L'); await T.wait(300); await T.type('bluetooth'); const find = () => start._search._rows.find(r => /^Bluetooth/.test(r.result.title) && r.result.kind === 'Settings');
        await T.until(find, 6000); const found = start._search._rows.map(r => r.result.title); await T.shot('search-bluetooth'); if (!find()) { await T.key('Escape'); start.close(0); return found; } await T.clickActor(find().button); const ok = await opened('win11-settings bluetooth', 'win11-settings devices', 'win11-settings devices#bluetooth'); await T.key('Escape'); start.close(0); return ok; },
    'quick settings, "All networks" and the like': async () => { sys.lookup_app('gnome-sound-panel.desktop').activate(); return opened('win11-settings sound'); },
    'the shell\'s desktop menu': async () => { sys.lookup_app('gnome-background-panel.desktop').activate(); return opened('win11-settings background'); },
    'Win+I': async () => { await T.key('Super_L', 'i'); return opened('win11-settings home'); },
    'Win+E': async () => { await T.key('Super_L', 'e'); return opened('win11-file-explorer', 'win11-file-explorer '); },
    'shown again when wanted': () => { T.bar.settings.set_boolean('hide-replaced-apps', false); start._apps.fill(); const names = []; const walk = a => a.get_children().forEach(c => { if (c.text) names.push(c.text); walk(c); }); walk(start._apps.content); T.bar.settings.reset('hide-replaced-apps'); return names.includes('Files') && names.filter(n => n === 'Settings').length > 2 || names.filter(n => /sett|file/i.test(n)); },
});
