// Swipes with three and four fingers on the touchpad, as chosen in Settings. GNOME has no settings for them.
// Where a choice is what GNOME does itself, its own gesture stays, because the screen follows the fingers there.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const FILE = GLib.build_filenamev([GLib.get_user_config_dir(), 'win11-settings', 'gestures.json']);
const GNOME = {up: 'taskview', down: 'nothing', left: 'desktop-right', right: 'desktop-left'};
const NOTHING = {up: 'nothing', down: 'nothing', left: 'nothing', right: 'nothing'};
// In the units of the touchpad, as GNOME counts them: the way until the direction is clear, and until something happens.
const CLEAR = 16, ENOUGH = 60;
const EVERY = {'volume-up': 25, 'volume-down': 25, 'apps': 70};       // these go on for as long as the fingers move
const KEYS = {
    'volume-up': ['AudioRaiseVolume'], 'volume-down': ['AudioLowerVolume'], 'mute': ['AudioMute'], 'play': ['AudioPlay'],
    'next': ['AudioNext'], 'previous': ['AudioPrev'], 'back': ['Alt_L', 'Left'], 'forward': ['Alt_L', 'Right'],
    'snap-left': ['Super_L', 'Left'], 'snap-right': ['Super_L', 'Right'],
};

export default class Gestures {
    enable() {
        const seat = (Clutter.get_default_backend?.() ?? global.stage.get_context().get_backend()).get_default_seat();
        this._keyboard = seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
        this._touchpad = new Gio.Settings({schema_id: 'org.gnome.desktop.peripherals.touchpad'});
        this._touchpad.connectObject('changed::natural-scroll', () => this._share(), this);
        this._away = [];
        this._rest();
        GLib.mkdir_with_parents(GLib.path_get_dirname(FILE), 0o755);       // changes in a folder that is not there are noticed late
        const file = Gio.File.new_for_path(FILE);
        this._monitor = file.monitor(Gio.FileMonitorFlags.WATCH_MOVES, null);
        this._monitor.connect('changed', () => this._load());
        this._load();
        this._watchDown();
        global.stage.connectObject('captured-event::touchpad', (_a, event) => this._event(event), this);
    }

    disable() {
        global.stage.disconnectObject(this);
        Main.overview.disconnectObject(this);
        this._then = null;
        this._touchpad.disconnectObject(this);
        this._monitor.cancel();
        this._letGo();
        for (const g of [this._vertical, this._horizontal])
            g?.disconnectObject(this);
        this._gnome(this._vertical, true);
        this._gnome(this._horizontal, true);
        this._keyboard = this._touchpad = this._monitor = this._vertical = this._horizontal = this._away = null;
    }

    _load() {
        let data = {};
        try {
            data = JSON.parse(new TextDecoder().decode(GLib.file_get_contents(FILE)[1])) ?? {};
        } catch {
            // not there yet, or half written: the next change is told too
        }
        this._ways = {3: {...GNOME, ...data['3']}, 4: {...NOTHING, ...data['4']}};
        this._share();
    }

    // Who takes care of three fingers: GNOME or this.
    _share() {
        if (this._moving)       // never in the middle of a swipe, or it would count twice; this is called again at its end
            return;
        this._vertical ??= Main.overview._swipeTracker?._touchpadGesture;
        this._horizontal ??= Main.wm._workspaceAnimation?._swipeTracker?._touchpadGesture;
        const w = this._ways[3], same = this._touchpad.get_boolean('natural-scroll');       // without it GNOME's go the other way
        // After "Show desktop" the next swipe up brings the windows back, which GNOME's does not.
        this._ownVertical = !(same && w.up === GNOME.up && !EVERY[w.down] && !this._away.length && this._vertical);
        this._ownHorizontal = !(same && w.left === GNOME.left && w.right === GNOME.right && this._horizontal);
        this._gnome(this._vertical, !this._ownVertical);
        this._gnome(this._horizontal, !this._ownHorizontal);
    }

    // GNOME's vertical gesture does nothing on the way down from the windows. What is chosen for it is done when it ends.
    _watchDown() {
        let far = null;
        this._vertical?.connectObject('begin', () => {
            far = this._hadOverview ? null : 0;
        }, 'update', (_g, _time, delta) => {
            if (far !== null)
                far -= delta;
        }, 'end', () => {
            const down = far !== null && far >= ENOUGH && this._ways[3].down;
            far = null;
            if (!down || down === 'nothing')
                return;
            this._afterOverview(() => this._act(down, true));
        }, this);
        // The gesture itself opens the overview, so whether it was open is noted before.
        this._hadOverview = Main.overview.visible;
        Main.overview.connectObject('shown', () => (this._hadOverview = true), 'hidden', () => {
            this._hadOverview = false;
            const then = this._then;
            this._then = null;
            then?.();
        }, this);
    }

    _afterOverview(fn) {
        if (Main.overview.visible)
            this._then = fn;
        else
            fn();
    }

    // Only its touchpad part: the same trackers also serve touchscreens.
    _gnome(gesture, on) {
        if (gesture) {
            gesture._allowedModesBefore ??= gesture._allowedModes;
            gesture._allowedModes = on ? gesture._allowedModesBefore : Shell.ActionMode.NONE;
        }
    }

    _rest() {
        this._x = this._y = this._done = 0;
        this._way = null;
    }

    _event(event) {
        if (event.type() !== Clutter.EventType.TOUCHPAD_SWIPE)
            return Clutter.EVENT_PROPAGATE;
        const [dx, dy] = event.get_gesture_motion_delta_unaccelerated();
        return this.swipe(event.get_touchpad_gesture_finger_count(), event.get_gesture_phase(), dx, dy);
    }

    swipe(fingers, phase, dx, dy) {
        const {BEGIN, END, CANCEL} = Clutter.TouchpadGesturePhase;
        if (phase === BEGIN) {
            this._letGo();
            this._rest();
            this._moving = true;
        }
        if (phase === END || phase === CANCEL) {
            this._letGo();
            this._rest();
            this._moving = false;
            this._share();
            return Clutter.EVENT_PROPAGATE;
        }
        if (!this._ways[fingers] || !(Main.actionMode & (Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW)) && !this._held)
            return Clutter.EVENT_PROPAGATE;
        this._x += dx;
        this._y += dy;
        if (!this._way) {
            if (Math.hypot(this._x, this._y) < CLEAR)
                return Clutter.EVENT_PROPAGATE;
            this._way = Math.abs(this._x) > Math.abs(this._y) ? 'x' : 'y';
        }
        const across = this._way === 'x';
        if (fingers === 3 && !(across ? this._ownHorizontal : this._ownVertical))
            return Clutter.EVENT_PROPAGATE;
        const far = across ? this._x : this._y, sign = Math.sign(far);
        const action = this._ways[fingers][across ? sign < 0 ? 'left' : 'right' : sign < 0 ? 'up' : 'down'];
        const step = EVERY[action];
        if (step) {
            // Counted from the last time, so that going back undoes it at once.
            const moved = far - this._done;
            if (Math.abs(moved) >= (this._done || step < ENOUGH ? step : ENOUGH)) {
                this._done = far;
                if (action === 'apps')
                    this._switchApps(moved > 0);
                else
                    this._press(...KEYS[Math.sign(moved) === sign ? action : action === 'volume-up' ? 'volume-down' : 'volume-up']);
            }
        } else if (!this._done && Math.abs(far) >= ENOUGH) {
            this._done = far;
            this._act(action, across ? null : sign > 0);
        }
        return Clutter.EVENT_STOP;
    }

    _act(action, down) {
        const window = global.display.focus_window;
        if (Main.overview.visible) {        // there only the way back and other desktops make sense
            if (down)
                Main.overview.hide();
            else if (action.startsWith('desktop-'))
                this._desktop(action);
            return;
        }
        if (KEYS[action])
            this._press(...KEYS[action]);
        else if (action.startsWith('desktop-'))
            this._desktop(action);
        else if (action === 'taskview' && !this._bringBack())
            Main.overview.show();
        else if (action === 'desktop')
            this._showDesktop();
        else if (action === 'maximize' && window?.can_maximize())
            window.get_maximized ? window.maximize(Meta.MaximizeFlags.BOTH) : window.maximize();       // since 49 without a direction
        else if (action === 'minimize' && window?.can_minimize())
            window.minimize();
        else if (action === 'screenshot')
            Main.screenshotUI.open().catch(logError);
    }

    _desktop(action) {
        const now = global.workspace_manager.get_active_workspace();
        const next = now.get_neighbor(action === 'desktop-left' ? Meta.MotionDirection.LEFT : Meta.MotionDirection.RIGHT);
        if (next && next !== now)
            Main.wm.actionMoveWorkspace(next);
    }

    _windows() {
        return global.workspace_manager.get_active_workspace().list_windows().filter(w => !w.minimized && w.can_minimize() && !w.is_skip_taskbar());
    }

    _showDesktop() {
        const open = global.display.sort_windows_by_stacking(this._windows());
        if (open.length)
            this._away = open;
        open.forEach(w => w.minimize());
        this._share();
    }

    // As in Windows, a swipe up after one down brings the windows back first.
    _bringBack() {
        const all = new Set(global.display.list_all_windows());
        const back = this._away.filter(w => all.has(w) && w.minimized);
        this._away = [];
        this._share();
        if (!back.length || this._windows().length)
            return false;
        back.forEach(w => w.unminimize());
        back.at(-1).activate(global.get_current_time());
        return true;
    }

    _key(name, down) {
        this._keyboard.notify_keyval(GLib.get_monotonic_time(), Clutter[`KEY_${name}`], down ? Clutter.KeyState.PRESSED : Clutter.KeyState.RELEASED);
    }

    _press(...names) {
        names.forEach(n => this._key(n, true));
        names.toReversed().forEach(n => this._key(n, false));
    }

    // The switcher stays open until the fingers are lifted, like with Alt held down.
    _switchApps(forward) {
        if (!this._held) {
            this._held = true;
            this._key('Alt_L', true);
        }
        forward ? this._press('Tab') : this._press('Shift_L', 'Tab');
    }

    _letGo() {
        if (this._held)
            this._key('Alt_L', false);
        this._held = false;
    }
}
