// Aligned left, a click in the very corner opens Start.
const {settings, start} = T.bar, m = Main.layoutManager.primaryMonitor, s = St.ThemeContext.get_for_stage(global.stage).scale_factor;
await T.until(() => !Main.overview.visible);
settings.set_string('alignment', 'left'); await T.wait(500);
const bar = T.bar._bars[0], x = m.x, y = m.y + m.height - 1;
const opens = async () => { await T.click(x, y); const o = await T.until(() => start.isOpen, 1500); await T.wait(300); return o; };
return await T.checks({
    'a click in the corner opens Start': async () => { const o = await opens(); await T.shot('corner'); return o; },
    'and closes it again': async () => { await T.click(x, y); return T.until(() => !start.isOpen, 1500); },
    'a little above and beside too': async () => { await T.click(x + 1, m.y + m.height - 47 * s); const o = await T.until(() => start.isOpen, 1500); await T.wait(300); await T.key('Escape'); await T.wait(300); return o; },
    'a right click there: its menu': async () => { await T.click(x, y, 3); await T.wait(400); const o = T.bar.flyouts.current ?? true; await T.shot('corner-menu'); await T.key('Escape'); return !!o; },
    'nothing overlaps': () => { const [a, , w] = T.box(bar._center), [l, , lw] = T.box(bar.tray.left), [r] = T.box(bar.tray.actor); return a === x && a + w <= l && l + lw <= r + 1 || [a, w, l, lw, r]; },
    'centred, the corner is free': async () => { settings.set_string('alignment', 'center'); await T.wait(400); await T.click(x + m.width * .25, y); await T.wait(300); return !start.isOpen; },
});
