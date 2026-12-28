// Scrolling our own programs with two fingers and with the wheel, as Wayland programs.
const root = GLib.getenv('WIN11_EXPLORER').replace('file-explorer/file-explorer', ''), here = GLib.getenv('WIN11_TEST_HERE');
const log = `${GLib.get_home_dir()}/scrolled.txt`, rep = (n, d) => Array(n).fill(d);
const read = () => new TextDecoder().decode(GLib.file_get_contents(log)[1]).trim().split('\n').filter(l => l).map(l => l.split(' '));
let f, w, seen = 0;
const open = async (name, dir, ...a) => { w?.delete(global.get_current_time()); await T.wait(500); seen = 0;
    Gio.Subprocess.new(['python3', here + '/scrolled.py', name, root + dir, log, ...a], Gio.SubprocessFlags.NONE); await T.wait(3300); w = global.display.focus_window; f = w.get_frame_rect(); };
const fresh = async () => { await T.wait(1500); const all = read(), now = all.slice(seen); seen = all.length; return now; };
// Slow, quick, and quick again before anything could come to rest: always down, never back.
const down = async (x, y) => { await T.move(f.x + x, f.y + y); await fresh(); await T.swipe(rep(40, [0, .4])); await T.swipe(rep(15, [.3, 6])); await T.wait(40); await T.swipe([...rep(10, [0, 5]), ...rep(15, [0, .3])]);
    const now = await fresh(), v = now.map(l => +l[1]); return {who: [...new Set(now.map(l => l[0]))].join(), far: v.at(-1) - v[0], steady: v.every((n, i) => !i || n >= v[i - 1])}; };
const x11 = GLib.getenv('TEST_X11');     // cannot tell two fingers from a wheel, so how far it goes is up to the wheel's steps
const good = (r, who) => r.who === who && r.steady && (x11 ? r.far > 200 : r.far > 300 && r.far < 1100) || JSON.stringify(r);
const checks = {
    'a long folder follows the fingers': async () => { await open('explorer', 'file-explorer', '/usr/bin'); return good(await down(700, 400), 'ItemView'); },
    'it rolls on after a flick, and not after a careful move': async () => { await T.swipe(rep(12, [0, 8])); await T.wait(30); const all = read().length, at = +read().at(-1)[1]; await T.wait(250); const a = +read().at(-1)[1] - at; await fresh();
        await T.swipe(rep(20, [0, .8])); await T.wait(30); const b = +read().at(-1)[1]; const c = +(await fresh()).at(-1)[1] - b; return a > (x11 ? 5 : 80) && c < (x11 ? 60 : 12) || [a, c].join(); },
    'sideways is not up or down': async () => { await T.swipe(rep(20, [6, 0])); return (await fresh()).length === 0; },
    'the wheel glides on': async () => { await T.scroll(f.x + 700, f.y + 400, 3); const now = await fresh(); return +now.at(-1)[1] - +now[0][1] > 150 && now.at(-1)[1] >= 300 && now.every(l => l[0] === 'ItemView') || JSON.stringify([now.length, now[0], now.at(-1)]); },
    'the pane at the left does not move the list': async () => { await T.move(f.x + 90, f.y + 400); await T.swipe(rep(20, [0, 6])); await T.scroll(f.x + 90, f.y + 400, 2); return (await fresh()).every(l => l[0] !== 'ItemView'); },
    'the list still scrolls': async () => good(await down(700, 400), 'ItemView'),
    'a page of Settings': async () => { await open('winsettings', 'settings', 'display'); return good(await down(700, 500), 'Display'); },
    'then another page': async () => { await T.click(f.x + 90, f.y + 372); await T.wait(900); await T.shot('scroll-page', [0, 0, 1536, 864]); const r = await down(700, 500); return r.who && r.who !== 'Display' && r.steady && r.far > 100 || JSON.stringify(r); },
    'and by the wheel': async () => { await T.scroll(f.x + 700, f.y + 500, -3); const now = await fresh(); return now.length > 3 && now.every(l => l[0] !== 'Display'); },
    'Task Manager': async () => { await open('taskman', 'task-manager'); return good(await down(500, 400), 'Tree'); },
};
const out = {};
for (const [name, fn] of Object.entries(checks)) { let r; try { r = await fn(); } catch (e) { r = String(e); } out[name] = r === true ? 'ok' : r; }
w?.delete(global.get_current_time());
return out;
