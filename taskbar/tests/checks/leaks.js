// Opening Start and menus again and again must not take more and more memory.
await T.until(() => !Main.overview.visible && T.bar.acrylic._wallpaper);
const {start, acrylic, settings} = T.bar, pid = new Gio.Credentials().get_unix_pid();
const memory = () => { const [, b] = GLib.file_get_contents(`/proc/${pid}/smaps_rollup`); return Number(/Pss:\s+(\d+)/.exec(new TextDecoder().decode(b))[1]) / 1024; };
const rounds = async n => { for (let i = 0; i < n; i++) { start.open(); await T.wait(90); start.close(0); await T.wait(40); } };
const times = [], screen = acrylic._screen.bind(acrylic), put = acrylic._put.bind(acrylic);
const timed = fn => (...a) => { const s = GLib.get_monotonic_time(), r = fn(...a); times.push((GLib.get_monotonic_time() - s) / 1000); return r; };
settings.set_boolean('transparency', false); await T.wait(300);
await rounds(40); const a = memory(); await rounds(80); const without = memory() - a;
settings.set_boolean('transparency', true); await T.wait(900);
await rounds(40); const b = memory();
acrylic._screen = timed(screen); acrylic._put = timed(put);
await rounds(80); const grown = memory() - b;
times.sort((x, y) => x - y);
return {'memory (MB)': Math.round(b), 'grown without acrylic': Math.round(without), 'grown with acrylic': Math.round(grown),
    'a step takes (ms)': `${times[Math.floor(times.length / 2)].toFixed(1)}, at most ${times.at(-1).toFixed(1)}`, fine: grown < without + 40};
