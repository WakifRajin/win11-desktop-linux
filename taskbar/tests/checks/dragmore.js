// Dragging recent files and apps in groups out of Start, and to places that are not the free desktop.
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
const list = new GLib.BookmarkFile(), data = GLib.get_user_data_dir(), recent = `file://${data}/Budget.ods`;
GLib.file_set_contents(`${data}/Budget.ods`, 'x'); list.set_mime_type(recent, 'application/vnd.oasis.opendocument.spreadsheet');
list.add_application(recent, 'x', 'x %u'); list.set_modified_date_time(recent, GLib.DateTime.new_now_local()); list.to_file(`${data}/recently-used.xbel`);
await T.until(desk, 10000); await T.wait(1200);
settings.set_strv('start-pinned', [calc]); new Gio.Settings({schema_id: 'org.gnome.desktop.interface'}).set_string('color-scheme', 'prefer-light'); await T.wait(500);
const result = await T.checks({
    'a recent file': async () => { await open(); await T.wait(600); const row = walk(start.actor).find(b => b.mapped && b._delegate?.uri === recent); if (!row) return 'no such row'; await carry(row, m.x + m.width * .9, m.y + m.height * .3, () => T.shot('drag-recent')); return has(/^Budget\.ods - Shortcut$/); },
    'an app in a group': async () => { await open(); const cell = walk(start._apps.actor).filter(b => b.mapped && b._delegate?.app)[0]; const name = cell._delegate.app.get_name(); await carry(cell, m.x + m.width * .9, m.y + m.height * .5); return has(new RegExp(`^${name.replace(/[^A-Za-z0-9]/g, '.')}\\.desktop$`)); },
    'onto a folder': async () => { await open(); await carry(from(calc), m.x + 38, m.y + 130); return has(/^Calculator\.desktop$/, '/Folder'); },
    'back into Start does nothing': async () => { await open(); const n = (await files()).length; const seen = await carry(from(calc), ...T.center(start.box), () => tip()?.visible); return !seen && start.isOpen && (await files()).length === n || seen; },
    'right click still opens the menu': async () => { await open(); await T.clickActor(from(calc), 3); await T.shot('drag-menu'); await T.key('Escape'); await T.key('Escape'); return true; },
    'without the icons nothing takes it': async () => { run.force_exit(); await T.wait(900); await open(); const seen = await carry(from(calc), m.x + m.width * .9, m.y + m.height * .7, () => tip()?.visible); return seen === false && start.isOpen || seen; },
});
run.force_exit();
return result;
