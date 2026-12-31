// Around menus and flyouts there is only their shadow: no specks left over from sliding in.
await T.until(() => !Main.overview.visible); await T.wait(800);
new Gio.Settings({schema_id: 'org.gnome.desktop.interface'}).set_string('color-scheme', 'prefer-dark');
const {default: GdkPixbuf} = await import('gi://GdkPixbuf');
const s = T.bar.settings, {width, height} = global.stage; s.set_boolean('clipboard-panel', true); await T.wait(300);
const white = new St.Widget({style: 'background-color: white;', width, height: height - 48}); Main.uiGroup.insert_child_above(white, global.window_group);
const c = T.bar.characters; Main.messageTray._bannerBin.hide();
// How often the brightness jumps up and down on a line right beside the box, where a shadow is smooth.
const jumps = async (box, name) => {
    const [x, y] = box.get_transformed_position().map(Math.round), [w, h] = [box.width, box.height].map(Math.round), area = [x - 3, y - 3, w + 6, h + 3];
    await T.shot(name, area);
    const p = GdkPixbuf.Pixbuf.new_from_file(`${GLib.getenv('WIN11_TEST_SHOTS')}/${name}.png`), data = p.get_pixels(), at = (px, py) => data[py * p.rowstride + px * p.n_channels];
    let n = 0;
    for (const px of [1, w + 4]) for (let i = 14; i < h - 14; i++) n += Math.abs(at(px, i) - at(px, i + 1)) > 8;
    for (let i = 14; i < w - 14; i++) n += Math.abs(at(i, 1) - at(i + 1, 1)) > 8;
    return n;
};
const rounds = async (name, times, open, box, shut) => {
    let n = 0;
    for (let i = 0; i < times; i++) { open(i); await T.wait(380); n += await jumps(box(), name); shut(); await T.wait(230); }
    return n === 0 || n;
};
const panel = () => rounds('specks-panel', 14, i => c.toggle(i % 2 ? 'clipboard' : 'recent'), () => c.panel.box, () => c.panel.close());
const {quickSettings, dateMenu} = Main.panel.statusArea, start = () => T.bar.start.toggle();
const own = menu => rounds('specks-own', 6, () => menu.open(), () => menu.box, () => menu.close());
return T.checks({
    'our panel, acrylic': panel,
    'our panel, solid': async () => { s.set_boolean('transparency', false); await T.wait(300); const n = await panel(); s.set_boolean('transparency', true); await T.wait(300); return n; },
    'calendar': () => own(dateMenu.menu),
    'quick settings': () => own(quickSettings.menu),
    'start': () => rounds('specks-start', 6, start, () => T.bar.start.box, start),
});
