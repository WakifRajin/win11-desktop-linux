// Swipes in a real shell. No fingers can be made up there, so the events are, and go through GNOME's handlers and then ours.
const FILE = GLib.build_filenamev([GLib.get_user_config_dir(), 'win11-settings', 'gestures.json']);
const ours = Main.extensionManager.lookup('win11-gestures@azwad.local')?.stateObj;
const {BEGIN, UPDATE, END} = Clutter.TouchpadGesturePhase;
const vertical = Main.overview._swipeTracker._touchpadGesture, horizontal = Main.wm._workspaceAnimation._swipeTracker._touchpadGesture;
const send = (n, phase, dx, dy) => {
    const e = {type: () => Clutter.EventType.TOUCHPAD_SWIPE, get_gesture_phase: () => phase, get_touchpad_gesture_finger_count: () => n,
        get_time: () => global.get_current_time() || Math.floor(GLib.get_monotonic_time() / 1000), get_coords: () => [700, 400], get_gesture_motion_delta_unaccelerated: () => [dx, dy]};
    for (const f of [() => vertical._handleEvent(global.stage, e), () => horizontal._handleEvent(global.stage, e), () => ours._event(e)])
        if (f() === Clutter.EVENT_STOP)
            break;
};
const swipe = async (n, x, y, lift = true) => {
    send(n, BEGIN, 0, 0);
    for (let i = 0; i < 20; i++) { send(n, UPDATE, x / 20, y / 20); await T.wait(12); }
    if (lift) { send(n, END, 0, 0); await T.wait(900); }
};
const choose = async data => { GLib.mkdir_with_parents(GLib.path_get_dirname(FILE), 0o755); GLib.file_set_contents(FILE, JSON.stringify(data)); await T.wait(700); };
const pressed = [], press = ours?._press;
const watch = () => { pressed.length = 0; ours._press = (...k) => pressed.push(k.join('+')); };
const plain = () => { delete ours._press; };
const P = GLib.getenv('WIN11_SETTINGS'), wins = [];
for (const page of ['display', 'sound']) {
    const n = global.display.list_all_windows().length;
    Gio.Subprocess.new(['env', 'XDG_RUNTIME_DIR=' + GLib.getenv('XDG_RUNTIME_DIR'), P.replace('settings/settings', 'file-explorer/file-explorer'), page === 'sound' ? '/etc' : '/usr'], Gio.SubprocessFlags.NONE);
    await T.until(() => global.display.list_all_windows().length > n && !wins.includes(global.display.focus_window) && global.display.focus_window, 8000);
    await T.wait(500); wins.push(global.display.focus_window);
}
if (global.workspace_manager.n_workspaces < 2)
    global.workspace_manager.append_new_workspace(false, global.get_current_time());
const shown = () => wins.map(w => w.minimized ? '-' : '+').join(''), at = () => global.workspace_manager.get_active_workspace_index();
const A = {up: 'taskview', down: 'desktop', left: 'apps', right: 'apps'}, D = {up: 'taskview', down: 'desktop', left: 'desktop-right', right: 'desktop-left'};
const S = {up: 'volume-up', down: 'volume-down', left: 'previous', right: 'next'};
const back = async () => { Main.overview.hide(); await T.until(() => !Main.overview.visible); await T.wait(300); };
return await T.checks({
    'it runs': () => !!ours || Main.extensionManager.lookup('win11-gestures@azwad.local')?.error,
    'two windows': () => shown() === '++' || shown(),
    'as GNOME: up shows all windows': async () => { await swipe(3, 0, -250); const r = Main.overview.visible; await back(); return r; },
    'as GNOME: left is the next desktop': async () => { await swipe(3, -350, 0); const r = at(); await swipe(3, 350, 0); return r === 1 && at() === 0 || [r, at()]; },
    'as GNOME: four fingers do nothing': async () => { await swipe(4, 0, -250); await swipe(4, -350, 0); return !Main.overview.visible && at() === 0; },
    'desktops: down shows the desktop': async () => { await choose({3: D}); await swipe(3, 0, 200); return shown() === '--' && !Main.overview.visible || shown(); },
    'and up brings the windows back': async () => { await swipe(3, 0, -200); return shown() === '++' && !Main.overview.visible || [shown(), Main.overview.visible]; },
    'and up again shows all windows': async () => { await swipe(3, 0, -250); return Main.overview.visible; },
    'there down goes back and no further': async () => { await swipe(3, 0, 250); await T.wait(400); return !Main.overview.visible && shown() === '++' || [Main.overview.visible, shown()]; },
    'left still follows the fingers': async () => { await swipe(3, -350, 0); const r = at(); await swipe(3, 350, 0); return r === 1 && at() === 0 || [r, at()]; },
    'apps: the switcher stays until the fingers lift': async () => {
        await choose({3: A}); const f = global.display.focus_window; await swipe(3, 90, 0, false); await T.wait(400);
        const open = Main.modalCount > 0; send(3, END, 0, 0); await T.wait(700);
        return open && Main.modalCount === 0 && global.display.focus_window !== f || [open, Main.modalCount, global.display.focus_window === f]; },
    'sound: louder for as long as it goes': async () => { await choose({3: S, 4: S}); watch(); await swipe(4, 0, -110); return pressed.join() === Array(4).fill('AudioRaiseVolume').join() || pressed.join(); },
    'the next track only once': async () => { watch(); await swipe(3, 300, 0); return pressed.join() === 'AudioNext' || pressed.join(); },
    'and no overview': async () => { watch(); await swipe(3, 0, -200); return !Main.overview.visible && pressed.length > 4 || pressed.join(); },
    'a small move does nothing': async () => { watch(); await swipe(3, 40, 0); plain(); return !pressed.length; },
    'maximize': async () => { await choose({3: {...S, up: 'maximize', down: 'minimize'}}); const w = global.display.focus_window; await swipe(3, 0, -200); return T.maximized(w) === 3; },
    'minimize': async () => { await swipe(3, 0, 200); const r = shown(); wins.forEach(w => w.unminimize()); await T.wait(400); return r.includes('-') || r; },
    'nothing at all': async () => { const no = {up: 'nothing', down: 'nothing', left: 'nothing', right: 'nothing'}; await choose({3: no}); await swipe(3, 0, -250); await swipe(3, -350, 0); return !Main.overview.visible && at() === 0 && shown() === '++'; },
    'a broken file is as usual': async () => { GLib.file_set_contents(FILE, '{"3"'); await T.wait(700); await swipe(3, 0, -250); const r = Main.overview.visible; await back(); return r; },
    'fingers going the other way': async () => {
        const s = new Gio.Settings({schema_id: 'org.gnome.desktop.peripherals.touchpad'}); s.set_boolean('natural-scroll', false); await choose({}); await swipe(3, 0, -250);
        const r = Main.overview.visible; await back(); await swipe(3, -350, 0); const n = at(); await swipe(3, 350, 0); s.reset('natural-scroll'); return r && n === 1 && at() === 0 || [r, n, at()]; },
    'off gives everything back': async () => {
        await choose({3: S}); Main.extensionManager.disableExtension?.('win11-gestures@azwad.local'); await T.wait(700);
        const open = [vertical, horizontal].map(g => g._allowedModes); return open.every(m => m !== 0) || open; },
});
