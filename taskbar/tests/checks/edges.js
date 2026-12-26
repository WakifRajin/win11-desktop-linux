// Clicking, dragging and resizing at the edges of our apps must not leave them deaf to the pointer.
// A popup over a file shows that they listen. X11 only: DISPLAY of the test session.
const tool = GLib.getenv('WIN11_EXPLORER'), home = GLib.getenv('HOME'), x11 = GLib.getenv('TEST_X11');
if (!x11) return 'X11 only';
if (home === `/home/${GLib.get_user_name()}`) return 'not a test home';
await T.until(() => !Main.overview.visible);
const dir = `${home}/edges`, s = 2; GLib.mkdir_with_parents(dir, 0o755);
for (const n of 'abcdef') GLib.file_set_contents(`${dir}/${n} document.txt`, 'x');
const run = Gio.SubprocessLauncher.new(0); run.setenv('DISPLAY', x11, true); run.setenv('QT_QPA_PLATFORM', 'xcb', true); run.setenv('QT_SCALE_FACTOR', `${s}`, true); run.unsetenv('WAYLAND_DISPLAY');
const app = run.spawnv([tool, dir]);
const win = () => global.get_window_actors().map(a => a.meta_window).find(w => /explorer/i.test(w.wm_class ?? '') && w.get_window_type() === Meta.WindowType.NORMAL);
const popup = () => global.get_window_actors().some(a => a.meta_window.is_override_redirect() && a.visible && /explorer/i.test(a.meta_window.wm_class ?? ''));
await T.until(win, 10000); await T.wait(1200);
const f = () => win().get_frame_rect();
const listens = async () => { const {x, y} = f(); await T.move(x + 296 * s, y + 280 * s); await T.wait(80); await T.move(x + 300 * s, y + 283 * s); const ok = await T.until(popup, 2500); await T.move(x + 300 * s, y + 480 * s); await T.until(() => !popup(), 1500); return ok; };
const result = await T.checks({
    'a popup over a file': listens,
    'after a click on the edge': async () => { const r = f(); await T.click(r.x + r.width - 1, r.y + 300 * s); return listens(); },
    'after a click outside the edge': async () => { const r = f(); await T.click(r.x + r.width + 3, r.y + 300 * s); return listens(); },
    'after resizing': async () => { const r = f(); await T.drag(r.x + r.width + 3, r.y + 300 * s, r.x + r.width + 123, r.y + 300 * s); await T.wait(400); return f().width > r.width + 60 && listens(); },
    'after a click on the title bar': async () => { const r = f(); await T.click(r.x + 500 * s, r.y + 18 * s); return listens(); },
    'after moving': async () => { const r = f(); await T.drag(r.x + 500 * s, r.y + 18 * s, r.x + 500 * s - 90, r.y + 18 * s + 60); await T.wait(400); return f().x < r.x - 40 && listens(); },
});
app.force_exit();
return result;
