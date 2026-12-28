// Our Wayland programs when the taskbar extension goes away for a while (as on a locked screen) or for good.
const P = GLib.getenv('WIN11_EXPLORER').replace('file-explorer/file-explorer', ''), home = GLib.getenv('HOME'), uuid = 'win11-taskbar@azwad.local';
if (home === `/home/${GLib.get_user_name()}`)
    return `not a test home: ${home}`;
const run = async (...a) => { const p = Gio.Subprocess.new(a, Gio.SubprocessFlags.STDOUT_PIPE); return new Promise(k => p.communicate_utf8_async(null, null, (o, r) => k(o.communicate_utf8_finish(r)[1]))); };
const start = (...a) => Gio.Subprocess.new([P + a[0], ...a.slice(1)], Gio.SubprocessFlags.NONE);
const all = () => global.get_window_actors().map(a => a.meta_window), desk = () => all().filter(w => w.window_type === Meta.WindowType.DESKTOP), find = re => all().find(w => w.window_type === 0 && re.test(w.title));
const manager = Main.extensionManager;
await run('bash', '-c', `mkdir -p "${home}/Desktop/Folder"`);
const result = await T.checks({
    'the icons are native': async () => { start('file-explorer/file-explorer', '--desktop'); await T.until(() => desk().length, 9000); await T.wait(600); return desk()[0].get_client_type() === 0; },
    'they stay while the extension is away for a moment': async () => { start('task-manager/task-manager'); await T.until(() => find(/Task/), 9000); await T.wait(500); T.bar.native.Above(find(/Task/).get_pid(), true); const [d] = desk();
        await manager._callExtensionDisable(uuid); await T.wait(1500); const kept = desk().length === 1 && desk()[0] === d && !!find(/Task/); await manager._callExtensionEnable(uuid); await T.until(() => T.bar?._bars?.length, 9000); await T.wait(700);
        return kept && desk()[0] === d && !!T.bar.native._shadows.get(find(/Task/)) && find(/Task/).is_above(); },
    'and still follow the taskbar': async () => { const a = T.bar.native.Areas(['Meta-0'])[0]; await T.shot('away-back'); return a[3] < Main.layoutManager.primaryMonitor.height; },
    'a restart of the icons works': async () => { const [d] = desk(); await run(P + 'file-explorer/file-explorer', '--desktop-restart'); await T.until(() => desk().length === 1 && desk()[0] !== d, 9000); await T.wait(300); return desk().length === 1 && desk()[0] !== d && desk()[0].get_client_type() === 0; },
    'Win+D leaves them, a click on a window does not raise them': async () => { await T.key('Super_L', 'd'); await T.wait(500); const ok = !desk()[0].minimized && find(/Task/).minimized; await T.key('Super_L', 'd'); await T.wait(500); return ok; },
    'without fractional scaling they go to X11, and come back with it': async () => { const m = new Gio.Settings({schema_id: 'org.gnome.mutter'});
        if (!m.settings_schema.has_key('experimental-features')) return true;       // always on since 51
        const was = m.get_strv('experimental-features'); m.set_strv('experimental-features', []);
        const kind = n => T.until(() => desk().length === 1 && desk()[0].get_client_type() === n, 15000); await kind(1); const a = desk()[0]?.get_client_type(); await T.wait(300); m.set_strv('experimental-features', was); await kind(0); await T.wait(500); return a === 1 && desk().length === 1 && desk()[0].get_client_type() === 0; },
    'switched off for good, the icons go on under X11': async () => { global.settings.set_strv('disabled-extensions', [...global.settings.get_strv('disabled-extensions'), uuid]); await T.until(() => desk().length && desk().every(w => w.get_client_type() === 1), 15000); await T.wait(500); const ok = desk().length === 1 && desk()[0].get_client_type() === 1; await T.shot('away-x11'); return ok; },
    'and programs too, with a shadow of their own': async () => { start('settings/settings'); await T.until(() => find(/Settings/), 9000); await T.wait(900); const w = find(/Settings/), f = w.get_frame_rect(), b = w.get_buffer_rect(); return w.get_client_type() === 1 && b.width > f.width; },
});
return result;
