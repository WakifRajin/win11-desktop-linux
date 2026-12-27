// The menus of our own programs: something behind them to read them on, and keys that work while one is open.
const {default: GdkPixbuf} = await import('gi://GdkPixbuf');
const tool = GLib.getenv('WIN11_EXPLORER');
await T.until(() => !Main.overview.visible && T.bar.acrylic._wallpaper);
if (GLib.getenv('HOME') === `/home/${GLib.get_user_name()}`)
    return 'not a test home';
// APPS_X11=1: our programs as X11 ones, as in a Wayland session without fractional scaling.
if (GLib.getenv('APPS_X11'))
    GLib.setenv('WIN11_X11', '1', true);
const runs = []; runs.push(Gio.Subprocess.new([tool, '--desktop'], Gio.SubprocessFlags.NONE));
const windows = () => global.get_window_actors().map(a => a.meta_window);
const explorer = () => windows().find(w => w.window_type === Meta.WindowType.NORMAL && /explorer/i.test(w.get_wm_class() ?? ''));
const desk = () => windows().find(w => w.window_type === Meta.WindowType.DESKTOP);
const kinds = [Meta.WindowType.POPUP_MENU, Meta.WindowType.DROPDOWN_MENU, Meta.WindowType.COMBO, Meta.WindowType.OVERRIDE_OTHER];
const menus = () => windows().filter(w => kinds.includes(w.window_type) && w.get_frame_rect().height > 100);
const open = async (x, y) => { await T.click(x, y, 3); await T.until(() => menus().length, 3000); await T.wait(700); return menus().length === 1; };
const gone = async () => { const ok = await T.until(() => !menus().length, 1500); await T.wait(300); return ok; };
// Nothing of a loud wallpaper may be seen through it.
const solid = async name => {
    const {x, y, width, height} = menus()[0].get_frame_rect();
    await T.shot(name, [x, y, width, height]);
    const p = GdkPixbuf.Pixbuf.new_from_file(`${GLib.getenv('WIN11_TEST_SHOTS')}/${name}.png`), px = p.get_pixels(), n = p.get_n_channels(), row = p.get_rowstride();
    const at = (u, v) => { const i = Math.round(v * (p.height - 1)) * row + Math.round(u * (p.width - 1)) * n; return Math.max(...px.slice(i, i + 3)) - Math.min(...px.slice(i, i + 3)); };
    const worst = Math.max(...[.3, .4, .5, .6, .7].map(v => at(.93, v)), ...[.3, .5, .7].map(v => at(.13, v)));
    return worst < 60 || `colour ${worst}`;
};
const look = new Gio.Settings({schema_id: 'org.gnome.desktop.background'});
const checks = {}, {width: W, height: H} = Main.layoutManager.primaryMonitor;
for (const [key, value] of [['picture-options', 'none'], ['primary-color', '#ff2010'], ['color-shading-type', 'solid']])
    look.set_string(key, value);
await T.until(desk, 10000); await T.wait(1200);
const places = {desktop: async () => [W * .55, H * .2],
    'File Explorer': async () => { runs.push(Gio.Subprocess.new([tool, GLib.getenv('HOME')], Gio.SubprocessFlags.NONE)); await T.until(explorer, 10000); await T.wait(1200); const r = explorer().get_frame_rect(); return [r.x + r.width * .6, r.y + r.height * .6]; }};
for (const [where, place] of Object.entries(places)) {
    let at;
    const again = async () => { if (!menus().length) await open(...at); return menus().length === 1; };
    checks[`${where}: opens`] = async () => { at = await place(); return open(...at); };
    checks[`${where}: not see-through`] = () => solid(`appmenu-${where[0]}`);
    checks[`${where}: Escape closes it`] = async () => { await again(); await T.key('Escape'); return gone(); };
    checks[`${where}: arrows and Enter work`] = async () => { await again(); await T.key('Down'); await T.wait(150); await T.key('Right'); await T.wait(700); const two = menus().length; await T.key('Left'); await T.wait(400);
        const one = menus().length; await T.key('Escape'); await gone(); return two === 2 && one === 1 || `${two} then ${one}`; };
    checks[`${where}: the Windows key opens Start`] = async () => { await again(); await T.key('Super_L'); const ok = await T.until(() => T.bar.start.box.mapped, 2000) && await gone(); await T.wait(400); T.bar.start.close(); await T.wait(500); return ok; };
    checks[`${where}: also with a submenu used before`] = async () => { await again(); await T.key('Down'); await T.key('Right'); await T.wait(600); await T.key('Left'); await T.wait(400); await T.key('Super_L');
        const ok = await T.until(() => T.bar.start.box.mapped, 2000) && await gone(); await T.wait(400); T.bar.start.close(); await T.wait(500); return ok; };
    if (where !== 'desktop')      // it needs a window
        checks[`${where}: Alt+Tab opens`] = async () => { await again(); const k = Clutter.get_default_backend().get_default_seat().create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE), t = () => GLib.get_monotonic_time();
        k.notify_keyval(t(), Clutter.KEY_Alt_L, Clutter.KeyState.PRESSED); await T.key('Tab'); const ok = await T.until(() => Main.uiGroup.get_children().some(c => c._switcherList), 1500);
        await T.key('Escape'); k.notify_keyval(t(), Clutter.KEY_Alt_L, Clutter.KeyState.RELEASED); await T.wait(500); return !!ok && !menus().length || `${ok} ${menus().length}`; };
    checks[`${where}: Task View opens`] = async () => { await again(); await T.key('Super_L', 'Tab'); const ok = await T.until(() => T.bar.switching.taskView.views?.length, 2000); await T.wait(500); await T.key('Escape'); await T.wait(600); return !!ok && !menus().length; };
}
const result = await T.checks(checks);
runs.forEach(p => p.force_exit());
return result;
