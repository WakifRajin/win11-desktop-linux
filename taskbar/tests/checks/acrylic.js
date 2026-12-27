// Acrylic: there when a menu shows, gone with it, readable over anything, and nothing left when it is switched off.
const {default: GdkPixbuf} = await import('gi://GdkPixbuf');
const out = {};
await T.until(() => !Main.overview.visible && T.bar.acrylic._wallpaper);
const {acrylic} = T.bar, bus = Gio.DBus.session, {settings} = T.bar;
const look = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'});
const told = async () => (await new Promise(ok => bus.call('io.github.WakifRajin.Win11Glass', '/io/github/WakifRajin/Win11Glass',
    'org.freedesktop.DBus.Properties', 'Get', new GLib.Variant('(ss)', ['io.github.WakifRajin.Win11Glass', 'Glass']), null, 0, 3000, null,
    (b, r) => ok(b.call_finish(r))))).recursiveUnpack()[0];
const check = (name, ok) => (out[name] = !!ok);
check('on', acrylic.on && await told() >= 1);
check('every bar has it', T.bar._bars.every(b => b.content && b.has_style_class_name('acrylic')));

const start = T.bar.start;
start.open();
await T.wait(500);
check('Start has it', start.box.content);
start.close();
await T.until(() => !start.box.mapped, 3000);
check('gone with Start', !start.box.content);

const {menu} = Main.panel.statusArea.quickSettings;
menu.open();
await T.wait(500);
check('quick settings have it', [...acrylic._glass.keys()].some(w => menu.actor.contains(w) && w.content));
menu.close();
await T.wait(500);

// White, black and glaring behind it: the brightness has to stay near that of the theme.
const lightness = async () => {
    const [x, y] = start.box.get_transformed_position();
    await T.shot('acrylic', [Math.round(x + 100), Math.round(y + 6), 40, 4]);
    const p = GdkPixbuf.Pixbuf.new_from_file(`${GLib.getenv('WIN11_TEST_SHOTS')}/acrylic.png`), at = p.get_rowstride() + 20 * p.get_n_channels();
    return [...p.get_pixels().slice(at, at + 3)];
};
const wall = new St.Widget({x: 0, y: 0, width: global.stage.width, height: global.stage.height});
Main.layoutManager.uiGroup.insert_child_above(wall, global.window_group);
const seen = [];
for (const scheme of ['prefer-dark', 'default']) {
    look.set_string('color-scheme', scheme);
    await T.wait(700);
    for (const colour of ['#ffffff', '#000000', '#ff2010', '#10ff20', '#2040ff']) {
        wall.style = `background-color: ${colour};`;
        start.open();
        await T.wait(450);
        const rgb = await lightness(), y = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2];
        seen.push(`${rgb}`);
        const good = scheme === 'default' ? y > 215 && Math.min(...rgb) > 195 : y < 75 && Math.max(...rgb) < 95;
        if (!good)
            out[`over ${colour} in ${scheme}`] = false;
        start.close();
        await T.wait(350);
    }
}
wall.destroy();
out.colours = seen.join(' ');
check('coloured by what is behind', new Set(seen).size === seen.length);

settings.set_boolean('transparency', false);
await T.wait(400);
start.open();
await T.wait(400);
check('off: solid', !start.box.content && !start.box.has_style_class_name('acrylic') && await told() === 0 &&
    T.bar._bars.every(b => !b.content && !b.has_style_class_name('acrylic')));
start.close();
settings.set_boolean('transparency', true);
await T.wait(600);
check('on again', T.bar._bars.every(b => b.content) && await told() >= 1);

// Taking the picture must not end the fade something appears with.
const fading = new St.Widget({width: 200, height: 100, x: 300, y: 200, opacity: 0});
Main.uiGroup.add_child(fading);
acrylic.behind(fading);
fading.ease({opacity: 255, duration: 150});
await T.wait(500);
check('it still fades in', fading.opacity === 255 && fading.content && !fading.has_clip);
fading.destroy();

// A computer that is too slow for it does without, until it is switched on by hand.
const screen = acrylic._screen;
acrylic._screen = function (...x) { GLib.usleep(80000); return screen.apply(this, x); };
for (let i = 0; i < 5; i++) { start.open(); await T.wait(300); start.close(0); await T.wait(150); }
acrylic._screen = screen;
check('too slow: off', !acrylic.on && await told() === 0);
settings.set_boolean('transparency', false); settings.set_boolean('transparency', true);
await T.wait(500);
check('another chance', acrylic.on);

// What fails once must not be tried at every menu, and leaves solid backgrounds.
const blurred = acrylic._blurred;
acrylic._blurred = () => { throw new Error('a test: no acrylic here'); };
start.open();
await T.wait(400);
check('failing: solid', !acrylic.on && !start.box.content && !start.box.has_style_class_name('acrylic') && start.isOpen && await told() === 0);
start.close();
acrylic._blurred = blurred;
return out;
