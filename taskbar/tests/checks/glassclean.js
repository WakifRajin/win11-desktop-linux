// A panel that opens while another one is on its way out must not have that one in its glass.
const {default: GdkPixbuf} = await import('gi://GdkPixbuf');
await T.until(() => !Main.overview.visible && T.bar.acrylic._wallpaper);
const {acrylic, start, tray} = T.bar, bar = T.bar._bars[0], {quickSettings, dateMenu} = Main.panel.statusArea;
// Something plain behind it, so that every difference is one of the glass.
const wall = new St.Widget({x: 0, y: 0, width: global.stage.width, height: global.stage.height, style: 'background-color: #404040;'});
Main.layoutManager.uiGroup.insert_child_above(wall, global.window_group);
const panels = {
    'quick settings': {menu: quickSettings.menu, open: () => T.clickActor(quickSettings)},
    'notifications': {menu: dateMenu.menu, open: () => T.clickActor(dateMenu)},
    'Start': {menu: start, open: () => T.clickActor(bar.startButton ?? bar._startButton ?? bar._start)},
    'hidden icons': {menu: tray._overflow, open: () => T.clickActor(tray._chevron)},
};
const boxOf = menu => [...acrylic._glass.keys()].find(w => menu.actor.contains(w));
const away = async () => {
    Object.values(panels).forEach(p => p.menu.close());
    await T.until(() => [...acrylic._glass.keys()].every(w => !w.mapped), 3000);
    await T.move(bar.monitor.x + 300, 60);
    await T.wait(250);
};
const read = async (menu, name) => {
    if (!await T.until(() => menu.isOpen && boxOf(menu)?.content, 2500))
        return null;
    await T.move(bar.monitor.x + 300, 60);
    await T.wait(500);
    const box = boxOf(menu), [x, y] = box.get_transformed_position();
    await T.shot(name, [x, y, box.width, box.height].map(Math.round));
    return GdkPixbuf.Pixbuf.new_from_file(`${GLib.getenv('WIN11_TEST_SHOTS')}/${name}.png`);
};
// How much of it looks different, in percent.
const other = (a, b) => {
    if (!a || !b || a.get_width() !== b.get_width() || a.get_height() !== b.get_height())
        return `no picture, or of another size: ${[a, b].map(p => p && `${p.get_width()}x${p.get_height()}`)}`;
    const [p, q] = [a.get_pixels(), b.get_pixels()], n = a.get_n_channels(), row = a.get_rowstride();
    let differ = 0, all = 0;
    for (let y = 0; y < a.get_height(); y += 3) {
        for (let x = 0; x < a.get_width(); x += 3, all++) {
            const at = y * row + x * n;
            differ += Math.max(...[0, 1, 2].map(c => Math.abs(p[at + c] - q[at + c]))) > 4;
        }
    }
    return Math.round(1000 * differ / all) / 10;
};
const out = {}, clean = {};
for (const [name, {menu, open}] of Object.entries(panels)) {
    // Twice: the first time some have more in them.
    for (let i = 0; i < 2; i++) {
        await away();
        await open();
        await T.until(() => menu.isOpen, 1500);
        await T.wait(300);
    }
    clean[name] = await read(menu, `clean ${name}`);
}
for (const [first, a] of Object.entries(panels)) {
    for (const [second, b] of Object.entries(panels)) {
        if (first === second)
            continue;
        await away();
        await a.open();
        await T.until(() => a.menu.isOpen, 1500);
        await T.wait(350);
        await b.open();
        const differ = other(clean[second], await read(b.menu, `${second} after ${first}`));
        out[`${second} after ${first}`] = differ < 1 || differ;
    }
}

// Something that goes only after the picture was taken.
await away();
const {x, y, width, height} = bar.monitor, late = new St.Widget({x: x + width - 420, y: y + 100, width: 400, height: height - 160});
late.add_child(new St.Widget({width: 400, height: height - 160, style: 'background-color: #30b0ff;'}));
Main.uiGroup.insert_child_above(late, wall);
acrylic.behind(late);
quickSettings.menu.open();
const with_ = other(clean['quick settings'], await read(quickSettings.menu, 'before'));
out['seen in the glass while it is there'] = with_ > 20 || with_;
late.destroy();
let differ = other(clean['quick settings'], await read(quickSettings.menu, 'late'));
out['what goes later goes from the glass too'] = differ < 1 || differ;
out['nothing stays cut off'] = [...acrylic._glass.keys()].every(w => !w.has_clip) && Main.uiGroup.get_children().every(a => !a.has_clip || a.get_clip()[2] > 0);
await away();
wall.destroy();
return out;
