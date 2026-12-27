// Settings > Themes > Desktop icon settings: chooses which system icons are on the desktop (run with -m 2 -s 1920x1080).
const P = GLib.getenv('WIN11_EXPLORER'), home = GLib.getenv('HOME'), out = {};
if (home === `/home/${GLib.get_user_name()}`)
    return `not a test home: ${home}`;
const check = (name, ok) => (out[name] = ok === true || ok || false);
const all = () => global.get_window_actors().map(a => a.meta_window), find = re => all().find(w => re.test(w.title ?? ''));
const chosen = () => { try { return JSON.parse(new TextDecoder().decode(GLib.file_get_contents(`${home}/.config/win11-file-explorer/desktop.json`)[1])).special.join(); } catch { return null; } };
const desktops = () => all().filter(w => w.window_type === Meta.WindowType.DESKTOP).length;
Gio.Subprocess.new([P, '--desktop'], Gio.SubprocessFlags.NONE);
await T.until(() => desktops() >= 1, 9000);
await T.wait(1200);
Gio.Subprocess.new([P.replace('file-explorer/file-explorer', 'settings/settings'), 'themes'], Gio.SubprocessFlags.NONE);
await T.until(() => find(/^Settings/), 9000);
await T.wait(1800);
const s = find(/^Settings/).get_frame_rect();
await T.shot('themes', [s.x, s.y, s.width, s.height]);
find(/^Settings/).minimize();
await T.wait(400);

const {monitors} = Main.layoutManager;
for (const m of monitors) {
    await T.move(m.x + 900, m.y + 500);
    Gio.Subprocess.new([P, '--desktop-icon-settings'], Gio.SubprocessFlags.NONE);
    const w = await T.until(() => find(/^Desktop Icon Settings$/), 6000) && find(/^Desktop Icon Settings$/);
    if (!w) { check('opens', false); return out; }
    await T.wait(700);
    check(`opens on display ${m.index}, in front`, w.get_monitor() === m.index && w.has_focus() || [w.get_monitor(), w.has_focus(), w.window_type]);
    const f = w.get_frame_rect();
    await T.shot(`iconsettings-${m.index}`, [f.x, f.y, f.width, f.height]);
    if (m === monitors.at(-1)) {
        const inner = f.height > 380 ? 20 : 0;          // the shadow an X11 window draws itself
        await T.click(f.x + inner + 24 + 34 + 12, f.y + inner + 32 + 12 + 78);
        await T.wait(300);
        await T.click(f.x + inner + 140, f.y + f.height - inner - 33);
        await T.wait(1200);
        check('This PC is added', chosen()?.startsWith('thispc:') || chosen());
        await T.shot('icons-added', [monitors[0].x, monitors[0].y, 500, 400]);
    } else {
        w.delete(global.get_current_time());
        await T.wait(500);
    }
}
return out;
