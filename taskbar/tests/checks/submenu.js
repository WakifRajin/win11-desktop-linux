// A menu inside a menu lies beside it, as in Windows, on either side and on every display (run with -m 2 -s 1920x1080).
const P = GLib.getenv('WIN11_EXPLORER'), home = GLib.getenv('HOME'), out = {}, M = 14;
if (home === `/home/${GLib.get_user_name()}`)
    return `not a test home: ${home}`;
const check = (name, ok) => (out[name] = ok === true || ok || false);
const run = async (...a) => { const p = Gio.Subprocess.new(a, Gio.SubprocessFlags.STDOUT_PIPE); await new Promise(k => p.communicate_utf8_async(null, null, (o, r) => k(o.communicate_utf8_finish(r)))); };
await run('python3', `${GLib.getenv('WIN11_TEST_HERE')}/setlayout.py`, '0,0,1.25,main', '1536,0,1');
await T.wait(1500);
const all = () => global.get_window_actors().map(a => a.meta_window);
Gio.Subprocess.new([P, '--desktop'], Gio.SubprocessFlags.NONE);
await T.until(() => all().filter(w => w.window_type === Meta.WindowType.DESKTOP).length === 2, 9000);
await T.wait(1000);
const menus = () => all().filter(w => ![0, 1].includes(w.window_type)).map(w => w.get_frame_rect()).filter(r => r.width > 100);
const close = async () => { for (let n = 0; n < 5 && menus().length; n++) { await T.key('Escape'); await T.wait(300); } };
const tried = async (name, x, y, side, find = first => [first.x + 50, first.y + M + 16]) => {
    await T.move(x - 20, y);
    await T.move(x, y);
    await T.click(x, y, 3);
    await T.until(() => menus().length === 1, 3000);
    await T.wait(400);
    const first = menus()[0];
    if (!first) { check(name, 'no menu'); return; }
    const [px, py] = find(first);
    for (const step of [0, 8, 16, 24])
        await T.move(px + step, py);
    await T.until(() => menus().length === 2, 3000);
    await T.wait(600);
    const second = menus().find(r => r.x !== first.x || r.y !== first.y);
    await T.shot(`submenu-${Object.keys(out).length}`, [Math.max(0, Math.min(first.x, second?.x ?? first.x) - 10), 150, 700, 520]);
    // What is seen of them, without the margins.
    const over = second && (side > 0 ? first.x + first.width - M - (second.x + M) : second.x + second.width - M - (first.x + M));
    check(name, second && Math.abs(over) <= 1 || [over, first.x, first.width, second?.x, second?.width]);
    await close();
};
await tried('desktop, left display', 300, 200, 1);
await tried('desktop, right display', 2000, 200, 1);
await tried('desktop, right edge', 1500, 200, -1);
await tried('desktop, right edge of the right display', 3420, 200, -1);

// An app window does not know where it is.
Gio.Subprocess.new([P, `${home}/Documents`], Gio.SubprocessFlags.NONE);
GLib.mkdir_with_parents(`${home}/Documents`, 0o755);
await T.until(() => all().some(w => w.window_type === 0 && /File Explorer/.test(w.title)), 9000);
await T.wait(1000);
const w = all().find(o => o.window_type === 0 && /File Explorer/.test(o.title));
for (const [name, left, width] of [['left display', 0, 1536], ['right display', 1536, 1920]]) {
    w.move_frame(true, left + 60, 60);
    await T.wait(700);
    const f = w.get_frame_rect();
    await tried(`app, ${name}`, f.x + 480, f.y + 380, 1);
    w.move_frame(true, left + width - f.width - 4, 60);
    await T.wait(700);
    const g = w.get_frame_rect();
    await tried(`app, at the edge of the ${name}`, g.x + g.width - 60, g.y + 380, -1);
    await tried(`app, room for one menu only, ${name}`, g.x + g.width - 330, g.y + 380, -1);
}
return out;
