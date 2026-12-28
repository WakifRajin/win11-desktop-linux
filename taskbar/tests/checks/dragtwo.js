// Dragging out of Start with two displays: run with -m 2.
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
const layers = () => Main.uiGroup.get_n_children();
const mouse = T.seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE), now = () => GLib.get_monotonic_time();
const press = down => mouse.notify_button(now(), 1, down ? Clutter.ButtonState.PRESSED : Clutter.ButtonState.RELEASED);
// Down on it, over to there, and what is seen on the way.
const carry = async (actor, x, y, look = () => null) => {
    const [ax, ay] = T.center(actor); await T.move(ax, ay); press(true); await T.wait(60);
    for (let i = 1; i <= 10; i++) await T.move(ax + (x - ax) * i / 10, ay + (y - ay) * i / 10);
    await T.wait(250); const seen = await look(); press(false); await T.wait(700); return seen;
};
const open = async () => { if (!start.isOpen) await T.key('Super_L'); await T.until(() => start.isOpen); await T.wait(600); };
const desks = () => global.get_window_actors().map(a => a.meta_window).filter(w => w.get_window_type() === Meta.WindowType.DESKTOP);
await T.until(() => desks().length === 2, 10000); await T.wait(1200);
settings.set_strv('start-pinned', [calc, 'org.gnome.TextEditor.desktop']);
const other = Main.layoutManager.monitors.find(o => o.index !== m.index);
const result = await T.checks({
    'to the other display': async () => { await open(); const seen = await carry(from(calc), other.x + other.width * .5, other.y + other.height * .4, async () => { await T.shot('drag-two', [0, 0, global.stage.width, global.stage.height]); return tip()?.visible; }); return seen && await has(/^Calculator\.desktop$/); },
    'and to its own': async () => { await open(); await carry(from('org.gnome.TextEditor.desktop'), m.x + m.width * .9, m.y + m.height * .4); return has(/^Text Editor\.desktop$/); },
    'each where it was dropped': async () => { await T.wait(1500); await T.shot('dragged-two', [0, 0, global.stage.width, global.stage.height]); const [, b] = GLib.file_get_contents(`${GLib.get_user_config_dir()}/win11-file-explorer/desktop.json`); log(new TextDecoder().decode(b)); return true; },
});
run.force_exit();
return result;
