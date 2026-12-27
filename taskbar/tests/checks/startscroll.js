// What is really on the screen after scrolling Start is what a full redraw gives. X11 only: it reads the screen itself.
const {start} = T.bar, display = GLib.getenv('TEST_X11');
if (!display) return true;
await T.until(() => !Main.overview.visible);
const find = (root, test) => { for (const c of root.get_children()) { if (test(c)) return c; const f = find(c, test); if (f) return f; } return null; };
const file = `${GLib.getenv('WIN11_TEST_SHOTS') ?? GLib.get_tmp_dir()}/screen.raw`;
const grab = async () => {
    const [x, y, w, h] = T.box(start._pages).map(Math.round);
    const p = Gio.Subprocess.new(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'x11grab', '-draw_mouse', '0', '-video_size', `${w}x${h}`,
        '-i', `${display}+${x},${y}`, '-frames:v', '1', '-f', 'rawvideo', file], 0);
    await new Promise(r => p.wait_async(null, r));
    const sum = GLib.compute_checksum_for_data(GLib.ChecksumType.MD5, GLib.file_get_contents(file)[1]);
    GLib.unlink(file);
    return sum;
};
const clean = async scroll => {
    const adj = scroll.vadjustment, room = adj.upper - adj.page_size, bad = [];
    if (room < 20) return `nothing to scroll: ${room}`;
    for (const step of [0.6, 1, 0.2]) {
        const from = adj.value;
        for (let i = 1; i <= 6; i++) { adj.value = from + (room * step - from) * i / 6; await T.wait(25); }
        await T.wait(250);
        let real = await grab();
        for (let i = 0; i < 10; i++) {          // what still moves on a busy computer is not left over; old pixels stay
            await T.wait(150);
            const later = await grab();
            if (later === real) break;
            real = later;
        }
        global.stage.queue_redraw(); await T.wait(200);
        if (real !== await grab()) bad.push(step);
    }
    return bad.length === 0 || `old pixels left at ${bad}`;
};
start.open(); await T.wait(900);
return await T.checks({
    'the page': () => clean(start._homeScroll),
    'the page as a list': async () => { T.bar.settings.set_string('start-view', 'list'); await T.wait(400); const r = await clean(start._homeScroll); T.bar.settings.reset('start-view'); await T.wait(400); return r; },
    'an open group': async () => { const g = start._apps.groups().sort(([, a], [, b]) => b.length - a.length)[0]; start._apps.overlay.open(g[0], [...g[1], ...g[1], ...g[1]], start._entry); await T.wait(400); const r = await clean(find(start._apps.overlay.actor, c => c instanceof St.ScrollView)); start._apps.overlay.close(); return r; },
    'search results': async () => { start.box.style = 'height: 380px; width: 642px;'; await T.type('e'); await T.wait(1500); const r = await clean(start._search._scroll); start.close(); return r; },
});
