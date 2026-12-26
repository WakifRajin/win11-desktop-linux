// The notification about a new version, from the command that the timer runs to the window behind its button.
const project = GLib.path_get_dirname(GLib.path_get_dirname(GLib.getenv('WIN11_EXPLORER'))), tool = `${project}/desktop/win11-desktop`;
const home = GLib.getenv('HOME'), web = `${home}/web`, port = 20000 + Math.floor(Math.random() * 20000), url = `http://127.0.0.1:${port}/`;
if (home === `/home/${GLib.get_user_name()}`) return 'not a test home';
await T.until(() => !Main.overview.visible);
GLib.mkdir_with_parents(web, 0o755);
const name = 'win11-desktop_99.0.0_all.deb', body = 'x'.repeat(300000);
GLib.file_set_contents(`${web}/${name}`, body);
GLib.file_set_contents(`${web}/latest`, JSON.stringify({tag_name: 'v99.0.0', body: '## New\n- The taskbar tells you about updates\n- Updates install with one click', assets: [{name, size: body.length,
    digest: `sha256:${GLib.compute_checksum_for_string(GLib.ChecksumType.SHA256, body, -1)}`, browser_download_url: url + name}]}));
const run = Gio.SubprocessLauncher.new(0);
for (const [k, v] of [['WIN11_UPDATE_API', `${url}latest`], ['WIN11_UPDATE_FILES', url], ['XDG_CURRENT_DESKTOP', 'ubuntu:GNOME']])
    run.setenv(k, v, true);
if (GLib.getenv('TEST_X11'))
    run.setenv('DISPLAY', GLib.getenv('TEST_X11'), true);
const server = run.spawnv(['python3', '-m', 'http.server', '-b', '127.0.0.1', '-d', web, `${port}`]);
await T.wait(900);
const notes = () => Main.messageTray.getSources().flatMap(s => s.notifications).filter(n => n.title === 'Update available');
const win = () => global.get_window_actors().map(a => a.meta_window).find(w => w.title === 'Windows 11 Desktop update');
const look = () => run.spawnv(['python3', tool, '--look-for-update']);
for (const n of Main.messageTray.getSources().flatMap(source => source.notifications))
    n.destroy();         // "Screen Lock disabled", which only a test session shows
await T.wait(500);
let job = look();
const result = await T.checks({
    'a notification appears': async () => await T.until(() => notes().length === 1, 8000) || notes().length,
    'it names the version': () => /Desktop 99\.0\.0 is ready/.test(notes()[0].body ?? notes()[0].bannerBodyText) || notes()[0].body,
    'and has two buttons': async () => { await T.wait(700); await T.shot('notification'); return notes()[0].actions.map(a => a.label).join() === 'Update now,Later' || notes()[0].actions.map(a => a.label); },
    'it is not repeated': async () => { const second = look(); await T.wait(2500); const n = notes().length; second.force_exit(); return n === 1 || n; },
    'Later puts it away': async () => { notes()[0].actions[1].activate(); return T.until(() => !notes().length); },
    'and it stays away': async () => { const again = look(); await T.wait(2500); const n = notes().length; again.force_exit(); return n === 0 || n; },
    'a click on it opens the window': async () => {
        GLib.unlink(`${home}/.config/win11-desktop/update.json`);
        job = look();
        await T.until(() => notes().length, 8000);
        notes()[0].activate();
        const good = await T.until(() => win(), 12000);
        await T.wait(1500); await T.shot('window');
        return good;
    },
});
server.force_exit(); job.force_exit(); win()?.delete(global.get_current_time());
return result;
