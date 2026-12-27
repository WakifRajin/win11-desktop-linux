// Two displays, the main one at the right: run with -m 2.
const L = Main.layoutManager;
const layout = async (...a) => {
    const p = Gio.Subprocess.new(['python3', `${GLib.getenv('WIN11_TEST_HERE')}/setlayout.py`, ...a], Gio.SubprocessFlags.STDOUT_SILENCE);
    await new Promise(k => p.wait_async(null, k));
    await T.wait(1200);
};
const bars = () => T.bar._bars, full = () => [0, 0, global.stage.width, global.stage.height];
const width = global.stage.width / 2;
await layout(`${width},0,1,main`, '0,0,1');
const side = () => bars().find(b => !b.tray), main = () => bars().find(b => b.tray);
const {menu} = Main.panel.statusArea.dateMenu, frame = w => { const f = w.get_frame_rect(); return [f.x, f.y, f.width, f.height]; };
const explorer = () => global.get_window_actors().map(a => a.meta_window).filter(w => ['File Explorer', 'win11-file-explorer'].includes(w.get_wm_class()) && !w.skip_taskbar);
const open = async () => { const n = explorer().length; Gio.Subprocess.new([GLib.getenv('WIN11_EXPLORER'), GLib.getenv('HOME')], Gio.SubprocessFlags.NONE); await T.until(() => explorer().length > n, 15000); await T.wait(700); return explorer().at(-1); };
let w;
return T.checks({
    'a bar on each, the tray on the main one': () => bars().length === 2 && main().monitor.index === L.primaryIndex && main().x === width && side().x === 0,
    'the other bar has a clock at its end': async () => { await T.shot('displays', full()); const [x, , cw] = T.box(side().clock); return side().clock.mapped && x + cw <= width && x + cw > width - 30 || [x, cw]; },
    'its calendar opens there': async () => { await T.clickActor(side().clock); await T.wait(600); await T.shot('displays-calendar', full()); const [x, , cw] = T.box(menu.actor); return menu.isOpen && x >= 0 && x + cw <= width || [menu.isOpen, x, cw]; },
    'a second click closes it': async () => { await T.clickActor(side().clock); await T.wait(500); return !menu.isOpen && menu.sourceActor === Main.panel.statusArea.dateMenu; },
    'from that calendar to the one of the main bar': async () => { await T.clickActor(side().clock); await T.wait(500); await T.clickActor(Main.panel.statusArea.dateMenu); await T.wait(600); const [x] = T.box(menu.actor), r = menu.isOpen && x >= width; await T.key('Escape'); await T.wait(400); return r || [menu.isOpen, x]; },
    'the calendar of the main bar opens there': async () => { await T.clickActor(Main.panel.statusArea.dateMenu); await T.wait(600); const [x] = T.box(menu.actor); const r = menu.isOpen && x >= width; await T.key('Escape'); await T.wait(400); return r || x; },
    'Super opens Start on the display in use': async () => { const r = []; for (const b of [side(), main()]) { await T.move(b.x + 600, 300); await T.key('Super_L'); await T.wait(500); r.push(T.bar.start._bar === b); await T.key('Escape'); await T.wait(400); } return r.every(Boolean) || r; },
    'File Explorer opens on the display in use': async () => { await T.move(500, 300); w = await open(); const a = w.get_monitor(); await T.move(width + 500, 300); const v = await open(), b = v.get_monitor(); v.delete(global.get_current_time()); await T.wait(500); return a === side().monitor.index && b === main().monitor.index || [a, b]; },
    'Super+Right goes on to the next display, and is let go there': async () => { Main.activateWindow(w); await T.wait(300); const was = frame(w)[0], r = []; for (let i = 0; i < 3; i++) { await T.key('Super_L', 'Right'); await T.wait(700); r.push(frame(w)[0]); } return `${r}` === `${[width / 2, width, width + was]}` || [was, r]; },
    'the main display moves': async () => { await layout(`${width},0,1`, '0,0,1,main'); return main().x === 0 && side().x === width && Main.panel.statusArea.dateMenu.mapped && side().clock.mapped; },
    'one goes away and comes back': async () => { await layout('0,0,1,main', 'off'); const one = bars().length === 1 && bars()[0].tray && !bars()[0].clock; const f = frame(w); await layout(`${width},0,1,main`, '0,0,1'); return one && f[0] < width && bars().length === 2 && main().x === width || [one, f, bars().length]; },
    'one goes away with its calendar open': async () => { await T.clickActor(side().clock); await T.wait(400); await layout('0,0,1,main', 'off'); return !menu.isOpen && menu.sourceActor === Main.panel.statusArea.dateMenu; },
});
