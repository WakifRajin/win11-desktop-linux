// Menus are drawn whole on a display with another scale than the main one.
const {default: GdkPixbuf} = await import('gi://GdkPixbuf');
const P = GLib.getenv('WIN11_EXPLORER').replace('file-explorer/file-explorer', ''), shots = GLib.getenv('WIN11_TEST_SHOTS');
const run = async (...a) => { const p = Gio.Subprocess.new(a, Gio.SubprocessFlags.NONE); await new Promise(k => p.wait_async(null, k)); };
await run('python3', `${GLib.getenv('WIN11_TEST_HERE')}/setlayout.py`, '0,0,1.25,main', '1536,0,1'); await T.wait(1200);
T.bar.settings.set_boolean('transparency', false);      // acrylic is not of one colour
// How much of a strip down the menu, left of its icons, is the menu's own even colour.
const whole = async (name, x, y, height) => {
    await T.shot(name, [x, y, 5, height]);
    const p = GdkPixbuf.Pixbuf.new_from_file(`${shots}/${name}.png`), d = p.get_pixels(), n = p.get_n_channels(), seen = new Map();
    for (let row = 0; row < p.get_height(); row++) { const i = row * p.get_rowstride() + 2 * n, c = [d[i], d[i + 1], d[i + 2]].join(); seen.set(c, (seen.get(c) ?? 0) + 1); }
    return Math.max(...seen.values()) / p.get_height() > 0.75 || [...seen.values()].sort((a, b) => b - a).slice(0, 3).join();
};
Gio.Subprocess.new([P + 'file-explorer/file-explorer', '--desktop'], Gio.SubprocessFlags.NONE); await T.wait(4000);
const menu = async (name, x, y, height, hover = 60) => { await T.click(x, y, 3); await T.wait(300); await T.move(x + 60, y + hover); await T.wait(150); await T.move(x + 60, y + hover + 40); await T.wait(300); const r = await whole(name, x + 3, y + 12, height); await T.key('Escape'); await T.key('Escape'); await T.wait(300); return r; };
const open = async (app, ...a) => { await T.move(2500, 500); Gio.Subprocess.new([P + app, ...a], Gio.SubprocessFlags.NONE); await T.wait(3000); return global.display.focus_window.get_frame_rect(); };
return await T.checks({
    'desktop, main display': () => menu('sm1', 600, 250, 260),
    'desktop, second display': () => menu('sm2', 2300, 250, 260),
    'desktop, second display again': () => menu('sm3', 2700, 300, 260),
    'File Explorer there': async () => { const f = await open('file-explorer/file-explorer', '/usr'); return menu('sm4', f.x + 330, f.y + 200, 280); },
    'Task Manager there': async () => { const f = await open('task-manager/task-manager'); return menu('sm5', f.x + 300, f.y + 330, 150, 30); },
});
