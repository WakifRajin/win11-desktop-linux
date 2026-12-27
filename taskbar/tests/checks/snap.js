// Snapping: keys, layouts panel, dragging, suggestions and shared borders.
const {snap} = T.bar, calc = 'org.gnome.Nautilus.desktop', s = St.ThemeContext.get_for_stage(global.stage).scale_factor;
await T.until(() => !Main.overview.visible);
for (let i = 1; i <= 3; i++)
    await T.openApp(calc, i);
const wins = () => T.app(calc).get_windows();
const area = global.workspace_manager.get_active_workspace().get_work_area_for_monitor(0);
const near = (a, b) => ['x', 'y', 'width', 'height'].every(k => Math.abs(a[k] - b[k]) <= 2);
const frame = w => { const f = w.get_frame_rect(); return {x: f.x, y: f.y, width: f.width, height: f.height}; };
const part = (x, y, w, h) => ({x: area.x + area.width * x, y: area.y + area.height * y, width: area.width * w, height: area.height * h});
const is = async (w, r) => (await T.until(() => near(frame(w), r), 1500)) || frame(w);
const [a, b, c] = wins();
Main.activateWindow(a); await T.wait(300);
const before = frame(a);
const press = (...k) => T.key('Super_L', ...k);
const L = Object.fromEntries(['Left', 'Right', 'Up', 'Down'].map(k => [k, () => press(k)]));
return await T.checks({
    'Super+Left: left half': async () => { await L.Left(); return is(a, part(0, 0, .5, 1)); },
    'suggestions open in the free half': () => T.until(() => snap._assist, 2000),
    'they show the other windows': async () => { await T.wait(400); await T.shot('snap-assist'); return snap._assist.cards.length === 2 || snap._assist.cards.length; },
    'clicking one snaps it right': async () => { const w = snap._assist.cards[0].window; await T.clickActor(snap._assist.cards[0]); return is(w, part(.5, 0, .5, 1)); },
    'no more suggestions, both in one group': async () => { await T.wait(500); return !snap._assist && snap.groupOf(a)?.windows.length === 2; },
    'Super+Up: quarter': async () => { Main.activateWindow(a); await T.wait(200); await L.Up(); return is(a, part(0, 0, .5, .5)); },
    'Escape dismisses': async () => { await T.until(() => snap._assist, 2000); await T.key('Escape'); await T.wait(200); return !snap._assist; },
    'Super+Down: half again': async () => { await L.Down(); await T.wait(400); snap._assist?.finish(null); return is(a, part(0, 0, .5, 1)); },
    'Super+Right: its own size back': async () => { await L.Right(); return is(a, before); },
    'Super+Up and Down: maximize and back': async () => { await L.Up(); const m = a.get_maximized(); await T.wait(300); await L.Down(); return m === 3 && !a.get_maximized() && is(a, before); },
    'Super+Z opens the layouts': async () => { await press('z'); await T.wait(300); await T.shot('snap-panel'); const p = snap._panel?.actor; return !!p && p.mapped && p.opacity === 255 && !p.has_clip || p?.opacity || 'none'; },
    'numbers pick a place': async () => { await T.key('2'); await T.wait(150); await T.shot('snap-numbers'); await T.key('1'); return is(a, part(0, 0, 2 / 3, 1)); },
    'the rest is offered': async () => { const ok = await T.until(() => snap._assist, 2000); await T.wait(300); await T.shot('snap-assist-third'); snap._assist?.finish(null); return ok; },
    'dragging away gives the size back': async () => {
        await T.wait(300); const f = frame(a);
        await T.drag(f.x + f.width * .5, f.y + 14 * s, area.x + area.width * .55, area.y + area.height * .4);
        const n = frame(a); return Math.abs(n.width - before.width) < 3 && Math.abs(n.height - before.height) < 3 || n; },
    'and it stays under the pointer': () => { const f = frame(a), [x, y] = global.get_pointer(); return x > f.x && x < f.x + f.width && y >= f.y && y < f.y + 60 * s || [x, y, f]; },
    'dragging to the right edge': async () => { const f = frame(a); await T.drag(f.x + f.width * .5, f.y + 14 * s, area.x + area.width - 1, area.height * .5); return is(a, part(.5, 0, .5, 1)); },
    'dragging to a corner': async () => { await T.until(() => snap._assist, 1500); snap._assist?.finish(null); await T.wait(200); const f = frame(a);
        await T.drag(f.x + f.width * .5, f.y + 14 * s, area.x, area.height * .97 | 0); return is(a, part(0, .5, .5, .5)); },
    'dragging to the top maximizes': async () => { await T.until(() => snap._assist, 1500); snap._assist?.finish(null); await T.wait(200); const f = frame(a);
        await T.drag(f.x + f.width * .5, f.y + 14 * s, area.x + area.width * .1, area.y); await T.wait(300); return a.get_maximized() === 3; },
    'back to its first size after all that': async () => { a.unmaximize(3); await T.wait(300); const n = frame(a); return Math.abs(n.width - before.width) < 3 && Math.abs(n.height - before.height) < 3 || n; },
});
