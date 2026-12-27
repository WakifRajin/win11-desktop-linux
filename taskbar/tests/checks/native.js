// Our own programs as Wayland programs, on two displays with scales of their own (run with -m 2 -s 1920x1080).
const P = GLib.getenv('WIN11_EXPLORER').replace('file-explorer/file-explorer', ''), home = GLib.getenv('HOME');
if (home === `/home/${GLib.get_user_name()}`)
    return `not a test home: ${home}`;
const run = async (...a) => { const p = Gio.Subprocess.new(a, Gio.SubprocessFlags.STDOUT_PIPE); const out = await new Promise(k => p.communicate_utf8_async(null, null, (o, r) => k(o.communicate_utf8_finish(r)[1]))); return out; };
const lay = async (...a) => { await run('python3', `${GLib.getenv('WIN11_TEST_HERE')}/setlayout.py`, ...a); await T.wait(1500); };
const start = (...a) => Gio.Subprocess.new([P + a[0], ...a.slice(1)], Gio.SubprocessFlags.NONE);
const all = () => global.get_window_actors().map(a => a.meta_window), wins = () => all().filter(w => w.window_type === Meta.WindowType.NORMAL);
const find = re => wins().find(w => re.test(w.title)), popups = () => all().filter(w => ![0, 1].includes(w.window_type));
const r = w => { const f = w.get_frame_rect(); return [f.x, f.y, f.width, f.height]; }, same = (a, b, d = 1) => a.every((n, i) => Math.abs(n - b[i]) <= d) || [a, b];
await run('bash', '-c', `cd "${home}"; mkdir -p Desktop/Folder Documents Pictures; echo hi > notes.txt; echo x > Desktop/One.txt`);
await lay('0,0,1.25,main', '1536,0,1');
const names = /home - File Explorer/;
const result = await T.checks({
    'opens on the display with the pointer, in the middle': async () => { await T.move(2400, 500); start('file-explorer/file-explorer', home); await T.until(() => find(names), 9000); await T.wait(900);
        const w = find(names), [x, y, a, b] = r(w); return w.get_client_type() === 0 && w.get_monitor() === 1 && same([x + a / 2, y + b / 2], [2496, 516], 2); },
    'a second one a little lower': async () => { const n = r(find(names)); start('file-explorer/file-explorer', home); await T.until(() => wins().length > 1, 9000); await T.wait(900);
        const w = wins().find(x => x.has_focus()), m = r(w); w.delete(global.get_current_time()); await T.wait(500); return same([m[0], m[1]], [n[0] + 28, n[1] + 28]); },
    'has a shadow, not when maximized': async () => { const w = find(names), s = T.bar.native._shadows.get(w); const a = s.visible; w.maximize(3); await T.wait(500); const b = s.visible; w.unmaximize(3); await T.wait(500); return a && !b && s.visible; },
    'the edges resize': async () => { const w = find(names); const [x, y, a, b] = r(w); await T.drag(x + a - 2, y + 300, x + a + 58, y + 300); const one = r(w); await T.drag(x + 1, y + b - 2, x - 39, y + b + 28); return same([...one, ...r(w)], [x, y, a + 60, b, x - 40, y, a + 100, b + 30], 3); },
    'just inside them nothing resizes': async () => { const w = find(names), [x, y, a, b] = r(w); await T.drag(x + a - 9, y + 300, x + a + 40, y + 300); return same(r(w), [x, y, a, b]); },
    'the tab strip moves it': async () => { const w = find(names), [x, y, a, b] = r(w); await T.drag(x + 600, y + 20, x + 560, y + 50); return same(r(w), [x - 40, y + 30, a, b], 3); },
    'and it answers right after': async () => { const w = find(names), [x, y] = r(w); await T.click(x + 700, y + 400, 3); await T.wait(500); const m = popups()[0], ok = m && same([m.get_frame_rect().x + 14, m.get_frame_rect().y + 14], [x + 700, y + 400], 3); await T.shot('native-menu'); await T.key('Escape'); await T.wait(300); return ok === true && popups().length === 0 || ok; },
    'a double click on the strip maximizes and back': async () => { const w = find(names), before = r(w); const [x, y] = before; await T.double(x + 620, y + 20); await T.wait(600); const big = w.get_maximized(); await T.wait(400); await T.double(1536 + 900, 20); await T.wait(600); return big === 3 && w.get_maximized() === 0 && same(r(w), before); },
    'moves to the other display and is as large there': async () => { const w = find(names), [, , a, b] = r(w); w.move_frame(true, 100, 40); await T.wait(900); await T.shot('native-moved', [0, 0, 1536, 864]); return w.get_monitor() === 0 && same(r(w), [100, 40, a, b]); },
    'files can be dragged into a folder': async () => { const w = find(names), [x, y] = r(w); await T.drag(x + 262, y + 283, x + 262, y + 218); await T.wait(900); const ok = GLib.file_test(`${home}/Desktop/notes.txt`, GLib.FileTest.EXISTS) || GLib.file_test(`${home}/Documents/notes.txt`, GLib.FileTest.EXISTS); await T.shot('native-dropped', [0, 0, 1536, 864]); return ok; },
    'the desktop icons are the desktop': async () => { start('file-explorer/file-explorer', '--desktop'); const d = () => all().filter(w => w.window_type === Meta.WindowType.DESKTOP && w.get_client_type() === 0); await T.until(() => d().length === 2, 9000); await T.wait(900);
        const at = d().sort((a, b) => a.get_monitor() - b.get_monitor()).map(r).flat(); return same(at, [0, 0, 1536, 864, 1536, 0, 1920, 1080]); },
    'and they go with the main display': async () => {
        const at = () => { const all = JSON.parse(new TextDecoder().decode(GLib.file_get_contents(`${home}/.config/win11-file-explorer/desktop.json`)[1])).places; const key = Object.keys(all).at(-1); return [key, ...new Set(Object.values(all[key]).map(p => p[0]))].join(); };
        await T.wait(1500); const a = at(); await lay('0,0,1.25', '1536,0,1,main'); await T.wait(1800); const b = at(); await T.shot('native-main2', [0, 0, global.stage.width, global.stage.height]); await lay('0,0,1.25,main', '1536,0,1'); await T.wait(1200);
        return a === 'Meta-0 1536x864; Meta-1 1920x1080,Meta-0' && b === 'Meta-1 1920x1080; Meta-0 1536x864,Meta-1' || a + ' | ' + b; },
    'a file dragged from the desktop into a window': async () => { const w = find(names); w.raise(); w.move_frame(true, 300, 40); await T.wait(400); 
        const [x, y] = r(w); await T.drag(48, 150, x + 700, y + 500); await T.wait(900); await T.shot('native-fromdesk', [0, 0, 1536, 864]); return GLib.file_test(`${home}/Folder`, GLib.FileTest.EXISTS); },
    'copy and paste': async () => { const w = find(names), [x, y] = r(w); await T.click(x + 262, y + 283); await T.key('Control_L', 'c'); await T.wait(300); await T.key('Control_L', 'v'); await T.wait(900); await T.shot('native-paste', [0, 0, 1536, 864]); return /Copy/.test(await run('ls', home)); },
    'Settings: the list lies over its box, Identify numbers both': async () => { start('settings/settings', 'display'); await T.until(() => find(/Settings/), 9000); await T.wait(1500); const w = find(/Settings/), size = r(w).slice(2); w.move_resize_frame(true, 178, 91, 1180, 633); await T.wait(400); await T.shot('native-set', [0, 0, 1536, 864]);
        await T.click(1130, 700); await T.wait(600); await T.shot('native-combo', [0, 0, 1536, 864]); const p = popups()[0]?.get_frame_rect(); await T.key('Escape'); await T.wait(300); await T.click(1042, 461); await T.wait(400); const n = T.bar.native._labels.map(l => l.x); await T.shot('native-numbers', [0, 0, 3456, 1080]); T.bar.native._identified(); w.delete(global.get_current_time()); await T.wait(600); return p?.y < 700 && p.y + p.height > 700 && same([...n, ...size], [40, 1576, 1180, 780]); },
    'Task Manager stays on top and lists the windows': async () => { start('task-manager/task-manager'); await T.until(() => find(/Task Manager/), 9000); await T.wait(900); T.bar.native.Above(find(/Task Manager/).get_pid(), true); const on = find(/Task Manager/).is_above(); T.bar.native.Above(find(/Task Manager/).get_pid(), false);
        const list = T.bar.native.Windows().map(x => x[2]); await T.shot('native-tm', [0, 0, 1536, 864]); return on && !find(/Task Manager/).is_above() && list.includes('win11-file-explorer') && list.includes('win11-task-manager') && list.length === 2 || list; },
    'started again, it comes to the front': async () => { const t = find(/Task Manager/); find(names).activate(global.get_current_time()); await T.wait(300); start('task-manager/task-manager'); await T.until(() => t.has_focus(), 5000); return t.has_focus() && wins().length === 2; },
    'everything keeps its place when the scale changes': async () => { start('file-explorer/file-explorer', '--properties', `${home}/Desktop/One.txt`); await T.until(() => find(/Properties/), 9000); await T.wait(900); find(/Task Manager/).minimize(); await T.wait(400);
        const n = wins().length; await lay('0,0,1,main', '1920,0,1'); await T.wait(500); const ok = wins().length === n && find(/Properties/)?.has_focus() && find(/Task Manager/)?.minimized; await T.shot('native-100', [0, 0, 1920, 1080]);
        await lay('0,0,1.25,main', '1536,0,1'); await T.wait(500); await T.shot('native-125', [0, 0, 1536, 864]); return ok && wins().length === n && find(/Properties/)?.has_focus() && find(/Task Manager/)?.minimized; },
});
return result;
