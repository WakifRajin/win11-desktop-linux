// A window of one size has no maximize button, so there are no snap layouts for it; and the red of Close keeps to the round corner.
const {default: GdkPixbuf} = await import('gi://GdkPixbuf');
const P = GLib.getenv('WIN11_EXPLORER').replace('file-explorer/file-explorer', ''), home = GLib.getenv('HOME'), out = {};
if (home === `/home/${GLib.get_user_name()}`)
    return `not a test home: ${home}`;
const check = (name, ok) => (out[name] = ok === true || ok || false);
const wins = () => global.get_window_actors().map(a => a.meta_window), find = re => wins().find(w => re.test(w.title));
const start = (...a) => Gio.Subprocess.new([P + a[0], ...a.slice(1)], Gio.SubprocessFlags.NONE);
const {snap} = T.bar;
// The size of the display is another one with ONE_SCALE, and the corners are not on whole pixels then.
const scale = GLib.getenv('ONE_SCALE');
if (scale) {
    const p = Gio.Subprocess.new(['python3', `${GLib.getenv('WIN11_TEST_HERE')}/setlayout.py`, `0,0,${scale},main`], 0);
    await new Promise(k => p.wait_async(null, k));
    await T.wait(1500);
}
const pixels = async (x, y, w, h, name) => { await T.shot(name, [x, y, w, h]); const p = GdkPixbuf.Pixbuf.new_from_file(`${GLib.getenv('WIN11_TEST_SHOTS')}/${name}.png`), n = p.get_n_channels(), all = p.get_pixels(), row = p.get_rowstride();
    return (a, b) => { const i = Math.round(b * (p.height - 1)) * row + Math.round(a * (p.width - 1)) * n; return [...all.slice(i, i + 3)]; }; };
const red = ([r, g, b]) => r > 150 && g < 80 && b < 80;
for (const [name, args, re, fixed] of [['switch window', ['desktop/win11-desktop'], /^Windows 11 Desktop$/, true], ['Task Manager', ['task-manager/task-manager'], /Task Manager/, false],
    ['File Explorer', ['file-explorer/file-explorer', home], /File Explorer/, false]]) {
    start(...args);
    if (!await T.until(() => find(re), 9000)) { check(`${name} opens`, false); continue; }
    await T.wait(1200);
    const w = find(re), f = w.get_frame_rect();
    w.activate(global.get_current_time());
    await T.wait(300);
    await T.move(f.x + f.width - 69, f.y + 16);
    await T.wait(1600);
    check(`${name}: ${fixed ? 'no ' : ''}snap layouts`, !!snap._panel === !fixed || [w.allows_resize(), w.can_maximize(), w.window_type]);
    await T.move(f.x + f.width - 300, f.y + f.height - 60);
    await T.wait(900);
    await T.move(f.x + f.width - 22, f.y + 16);
    await T.wait(700);
    const at = await pixels(f.x + f.width - 46, f.y - 4, 50, 40, `close-${name.replace(' ', '-').toLowerCase()}`);
    check(`${name}: Close is red`, red(at(24 / 50, 10 / 40)) || at(24 / 50, 10 / 40));
    check(`${name}: round at the corner`, !red(at(45.5 / 50, 4.5 / 40)) || at(45.5 / 50, 4.5 / 40));
    w.delete(global.get_current_time());
    await T.wait(500);
}
return out;
