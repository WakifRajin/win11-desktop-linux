// Dragging out of Start and its search, to the desktop and to the taskbar.
const calc = 'org.gnome.Calculator.desktop', tool = GLib.getenv('WIN11_EXPLORER'), home = GLib.getenv('HOME');
await T.until(() => !Main.overview.visible);
if (home === `/home/${GLib.get_user_name()}`)
    return `not a test home: ${home}`;
const dir = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP) ?? `${home}/Desktop`;
if (!dir.startsWith(home))
    return `not a test home: ${dir}`;
GLib.mkdir_with_parents(`${dir}/Folder`, 0o755);
const run = Gio.Subprocess.new([tool, '--desktop'], Gio.SubprocessFlags.NONE);
const m = Main.layoutManager.primaryMonitor, start = T.bar.start, {settings} = T.bar;
const desk = () => global.get_window_actors().map(a => a.meta_window).find(w => w.get_window_type() === Meta.WindowType.DESKTOP);
const walk = a => [a, ...a.get_children().flatMap(walk)];
const from = app => walk(start.actor).find(b => b.mapped && b._delegate?.app?.get_id() === app);
const files = async (sub = '') => { const out = []; const e = Gio.File.new_for_path(dir + sub).enumerate_children('standard::name', 0, null); let i; while ((i = e.next_file(null))) out.push(i.get_name()); return out.sort(); };
const has = async (re, sub) => { for (let i = 0; i < 30; i++) { if ((await files(sub)).some(f => re.test(f))) return true; await T.wait(150); } return JSON.stringify(await files(sub)); };
const tip = () => Main.uiGroup.get_children().find(c => c.has_style_class_name?.('win11-drag-tip'));
const layers = () => Main.uiGroup.get_children();
const mouse = T.seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE), now = () => GLib.get_monotonic_time();
const press = down => mouse.notify_button(now(), 1, down ? Clutter.ButtonState.PRESSED : Clutter.ButtonState.RELEASED);
// Down on it, over to there, and what is seen on the way.
const carry = async (actor, x, y, look = () => null) => {
    const [ax, ay] = T.center(actor); await T.move(ax, ay); press(true); await T.wait(60);
    for (let i = 1; i <= 10; i++) await T.move(ax + (x - ax) * i / 10, ay + (y - ay) * i / 10);
    await T.wait(250); const seen = await look(); press(false); await T.wait(700); return seen;
};
const open = async () => { if (!start.isOpen) await T.key('Super_L'); await T.until(() => start.isOpen); await T.wait(600); };
await T.until(desk, 10000); await T.wait(1200);
settings.set_strv('start-pinned', [calc, 'org.gnome.TextEditor.desktop']);
let before;
const result = await T.checks({
    'an app from Start to the desktop': async () => { await open(); before = layers(); const seen = await carry(from(calc), m.x + m.width * .9, m.y + m.height * .3, async () => { await T.shot('drag-out'); return tip()?.visible; }); return seen === true && await has(/^Calculator\.desktop$/) || [seen, await files()]; },
    'and Start is closed': () => !start.isOpen,
    'nothing is left of it': () => { const more = layers().filter(c => !before.includes(c) && !/ ClutterActor\]$/.test(c)).map(c => `${c}`); return !tip() && !more.length || more; },
    'where it was dropped': async () => { await T.wait(900); await T.shot('dragged-out'); return true; },
    'a click still starts apps': async () => { await open(); await T.clickActor(from(calc)); const ok = await T.until(() => T.app(calc).get_n_windows() > 0, 8000); return ok; },
    'not through a window': async () => { const w = T.app(calc).get_windows()[0]; await T.until(() => w.get_compositor_private()?.mapped && w.get_frame_rect().width > 50); await T.wait(900); w.move_frame(true, m.x + m.width - 420, m.y + 200); await T.wait(400); await open(); const n = (await files()).length, r = w.get_frame_rect(); const seen = await carry(from(calc), r.x + r.width / 2, r.y + r.height / 2, () => tip()?.visible); await T.wait(700); return seen === false && (await files()).length === n && !tip() || [seen, n, await files()]; },
    'Escape calls it off': async () => { T.app(calc).get_windows()[0].delete(now() / 1000); await T.wait(600); await open(); const n = (await files()).length; await carry(from(calc), m.x + m.width * .9, m.y + m.height * .5, () => T.key('Escape')); await T.wait(700); return (await files()).length === n && !tip() || await files(); },
    'found by the search': async () => { if (start.isOpen) await T.key('Super_L'); await T.wait(400); await open(); await T.type('text ed'); await T.wait(1500); const row = from('org.gnome.TextEditor.desktop'); await carry(row, m.x + m.width * .9, m.y + m.height * .6, () => T.shot('drag-found')); return has(/^Text Editor\.desktop$/); },
    'to the taskbar pins it': async () => { const f = global.settings; f.set_strv('favorite-apps', ['org.gnome.Nautilus.desktop']); await T.wait(500); await open(); await carry(from(calc), ...T.center(T.button('org.gnome.Nautilus.desktop'))); await T.wait(500); return f.get_strv('favorite-apps').includes(calc) || f.get_strv('favorite-apps'); },
    'dragging again and again leaves nothing': async () => { await open(); const old = layers(); for (let i = 0; i < 4; i++) { await open(); await carry(from(calc), m.x + m.width * .9, m.y + m.height * .7); } await T.wait(500); return layers().length <= old.length + 1 && !tip() || layers().filter(c => !old.includes(c)).map(c => `${c}`); },
    'the end': async () => { await T.shot('dragged-all'); return true; },
});
run.force_exit();
return result;
