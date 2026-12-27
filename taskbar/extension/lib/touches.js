// The small things a hand is used to from Windows: shaking a window to clear the rest away, the combinations with the
// Windows key, windows that are out of the way quickly, and texts of the taskbar that are drawn along with all of it.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {scaleFactor} from './flyout.js';
import {showStartContextMenu} from './menus.js';

const FRAME = 16;
const TURNS = 4, SWING = 40, WITHIN = 1200;     // back and forth so often, at least so many pixels each, in so many ms
const QUICK = 200;                              // ms for a window to go to the taskbar or come from it; GNOME takes 400
// Where GNOME has its own use for some of our keys.
const GNOME_KEYS = {
    'org.gnome.shell.keybindings': ['focus-active-notification', 'toggle-application-view', 'toggle-message-tray',
        'toggle-quick-settings'],
    'org.gnome.desktop.wm.keybindings': ['switch-to-workspace-1'],
};
const OURS = ['minimize-others', 'minimize-all', 'restore-all', 'open-quick-settings', 'open-notifications', 'open-search',
    'open-start-menu', 'open-run', 'open-snip'];

const accelerator = text => (text.toLowerCase().match(/<[^>]+>|[^<>]+/g) ?? []).sort().join('');

export class Touches {
    constructor(host) {
        this._host = host;
        this._away = [];        // what shaking has put away
        this._labels = new Set();
        const {settings} = host;
        global.display.connectObject('grab-op-begin', (_d, window, op) => this._onGrab(window, op),
            'grab-op-end', () => this._stop(), this);
        global.window_manager.connectObject('minimize', (_w, actor) => this._hurry(actor),
            'unminimize', (_w, actor) => this._hurry(actor), this);
        settings.connectObject('changed::windows-keys', () => this._syncKeys(), this);
        this._syncKeys();
    }

    // -- windows on their way ---------------------------------------------------------

    // GNOME has started it by now, as it was connected first.
    _hurry(actor) {
        for (const name of ['x', 'y', 'scale-x', 'scale-y', 'opacity']) {
            const transition = actor.get_transition(name);
            if (transition && transition.duration > QUICK) {
                transition.duration = Math.round(QUICK * St.Settings.get().slow_down_factor);
                transition.progress_mode = Clutter.AnimationMode.EASE_OUT_CUBIC;
            }
        }
    }

    // -- shaking ----------------------------------------------------------------------

    _onGrab(window, op) {
        this._stop();
        if (![Meta.GrabOp.MOVING, Meta.GrabOp.MOVING_UNCONSTRAINED].includes(op) || !this._host.settings.get_boolean('shake-to-minimize') ||
            window?.get_window_type() !== Meta.WindowType.NORMAL)
            return;
        const [x, y] = global.get_pointer(), swing = SWING * scaleFactor();
        const axes = [x, y].map(at => ({far: at, way: 0, turns: []}));
        this._shakeId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, FRAME, () => {
            const now = GLib.get_monotonic_time() / 1000, pointer = global.get_pointer();
            for (const [i, axis] of axes.entries()) {
                const d = pointer[i] - axis.far;
                if (d * axis.way > 0) {
                    axis.far = pointer[i];
                } else if (Math.abs(d) >= swing) {
                    if (axis.way)
                        axis.turns = [...axis.turns.filter(t => now - t < WITHIN), now];
                    axis.way = Math.sign(d);
                    axis.far = pointer[i];
                }
                if (axis.turns.length >= TURNS) {
                    axes.forEach(a => (a.turns = []));
                    this.clearAround(window);
                }
            }
            return GLib.SOURCE_CONTINUE;
        });
    }

    _stop() {
        if (this._shakeId)
            GLib.source_remove(this._shakeId);
        this._shakeId = 0;
    }

    // Puts all windows but this one away, or those back that it had put away.
    clearAround(window) {
        if (!window)
            return;
        const others = global.display.sort_windows_by_stacking(window.get_workspace().list_windows().filter(w => w !== window &&
            !w.minimized && w.can_minimize() && !w.is_skip_taskbar() && w.get_window_type() === Meta.WindowType.NORMAL &&
            w.get_transient_for() !== window && window.get_transient_for() !== w));
        if (others.length > 0) {
            this._away = others;
            others.forEach(w => w.minimize());
            return;
        }
        const back = this._away.filter(w => w.get_compositor_private() && w.minimized);
        this._away = [];
        back.forEach(w => w.unminimize());
        window.raise();
    }

    // -- keys -------------------------------------------------------------------------

    _syncKeys() {
        this._releaseKeys();
        const {borrowed, settings, desktop} = this._host;
        if (!settings.get_boolean('windows-keys')) {
            borrowed.giveBack(name => this._isGnomeKey(name));
            return;
        }
        const own = new Set(OURS.flatMap(name => settings.get_strv(name)).map(accelerator));
        for (const [schema, names] of Object.entries(GNOME_KEYS)) {
            const keys = new Gio.Settings({schema_id: schema});
            for (const name of names) {
                const was = keys.get_strv(name), left = was.filter(k => !own.has(accelerator(k)));
                if (left.length < was.length)
                    borrowed.set(schema, name, new GLib.Variant('as', left));
            }
        }
        const {NORMAL, POPUP} = Shell.ActionMode, area = Main.panel.statusArea;
        const bar = () => this._host.currentBar();
        const bind = (name, modes, fn) => {
            Main.wm.addKeybinding(name, settings, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT, modes, fn);
            this._keys.push(name);
        };
        bind('minimize-others', NORMAL, () => this.clearAround(global.display.focus_window));
        bind('minimize-all', NORMAL, () => desktop.minimize());
        bind('restore-all', NORMAL, () => desktop.restore());
        bind('open-quick-settings', NORMAL | POPUP, () => area.quickSettings?.menu.toggle());
        bind('open-notifications', NORMAL | POPUP, () => {
            const {menu} = area.dateMenu;
            if (menu.isOpen)
                menu.close();
            else if (bar()?.clock)
                bar().clock.pressFromFlyout();
            else
                menu.open();
        });
        bind('open-search', NORMAL | POPUP, () => this._host.start.toggleFrom(bar(), {search: true}));
        bind('open-start-menu', NORMAL, () => bar() && showStartContextMenu(this._host, bar().startButton, this._host.start));
        bind('open-run', NORMAL, () => Main.openRunDialog());
        bind('open-snip', NORMAL | POPUP, () => Main.screenshotUI.open().catch(logError));
    }

    _isGnomeKey(name) {
        const [schema, key] = name.split(' ');
        return !!GNOME_KEYS[schema]?.includes(key);
    }

    _releaseKeys() {
        this._keys?.forEach(name => Main.wm.removeKeybinding(name));
        this._keys = [];
    }

    // -- texts in the taskbar -----------------------------------------------------------

    // Only the spot of a text is drawn again when it changes. Some screens leave traces around such spots, so the
    // whole bar is drawn along.
    keepWhole(actor) {
        if (this._labels.has(actor))
            return;
        this._labels.add(actor);
        actor.connectObject('destroy', () => this._labels.delete(actor), this);
        if (actor instanceof St.Label) {
            actor.connectObject('notify::text', () => {
                let bar = actor;
                while (bar && bar.name !== 'win11Taskbar')
                    bar = bar.get_parent();
                bar?.queue_redraw();
            }, this);
            return;
        }
        actor.connectObject('child-added', (_a, child) => this.keepWhole(child), this);
        actor.get_children().forEach(child => this.keepWhole(child));
    }

    destroy() {
        this._stop();
        this._releaseKeys();
        global.display.disconnectObject(this);
        global.window_manager.disconnectObject(this);
        this._host.settings.disconnectObject(this);
        this._labels.forEach(actor => actor.disconnectObject(this));
        this._labels.clear();
        this._away = [];
    }
}
