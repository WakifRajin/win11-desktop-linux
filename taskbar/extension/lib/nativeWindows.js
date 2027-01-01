// What our own programs cannot do themselves as Wayland programs: a shadow, staying on top, coming to
// the front, knowing which windows are open, and being the desktop. They run on Wayland only while this
// is on the bus.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {makeDesktop, maximizedIn, onWayland, startClient} from './versions.js';

const NAME = 'io.github.WakifRajin.Win11Shell';
const PATH = '/io/github/WakifRajin/Win11Shell';
const XML = `<node><interface name="${NAME}">
  <method name="Windows"><arg type="a(iss)" direction="out"/></method>
  <method name="Room"><arg type="(iiii)" direction="out"/></method>
  <method name="Above"><arg type="i" direction="in"/><arg type="b" direction="in"/></method>
  <method name="Raise"><arg type="i" direction="in"/></method>
  <method name="Remember"><arg type="i" direction="in"/></method>
  <method name="Areas"><arg type="as" direction="in"/><arg type="a(iiii)" direction="out"/></method>
  <method name="MainOf"><arg type="as" direction="in"/><arg type="s" direction="out"/></method>
  <method name="Beside"><arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="i" direction="out"/><arg type="i" direction="out"/></method>
  <signal name="AreasChanged"/>
  <method name="Identify"><arg type="a{ss}" direction="in"/></method>
  <method name="Desktop"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
</interface></node>`;
const IDS = ['win11-file-picker', 'win11-file-explorer', 'win11-settings', 'win11-task-manager', 'win11-desktop'];
const DESKTOP = 'Desktop on ';       // and the name of the display: the title of the windows with the icons
const IDENTIFY_TIME = 3000, REMEMBER_TIME = 1500;
const {WindowType} = Meta;
const MENUS = [WindowType.DROPDOWN_MENU, WindowType.POPUP_MENU, WindowType.OVERRIDE_OTHER, WindowType.COMBO];
const FRAMED = [WindowType.NORMAL, WindowType.DIALOG, WindowType.MODAL_DIALOG];

// These outlast a locked screen, during which extensions are off.
const above = new Set();        // process ids
let desktop = null;             // the Meta.WaylandClient that shows the icons

export function isNative(window) {
    return window.get_client_type() === Meta.WindowClientType.WAYLAND && IDS.includes(window.get_wm_class());
}

// Without fractional scaling X11 programs are sharp already, and Qt 5 mistakes the size of a display with
// a scale such as 200%. So then they are left to X11.
export function wantsNative(mutter) {
    const old = 'experimental-features';        // since GNOME 51 it is no experiment any more, but always on
    return onWayland() && (!mutter.settings_schema.has_key(old) || mutter.get_strv(old).includes('scale-monitor-framebuffer'));
}

export class NativeWindows {
    constructor() {
        this._shadows = new Map();      // window: its shadow
        this._labels = [];
        this._remembered = [];
        this._object = Gio.DBusExportedObject.wrapJSObject(XML, this);
        this._object.export(Gio.DBus.session, PATH);
        this._name = Gio.DBus.session.own_name(NAME, Gio.BusNameOwnerFlags.REPLACE, null, null);
        global.window_manager.connectObject('map', (_w, actor) => {
            if (!this._bringBack(actor.meta_window))
                this._place(actor.meta_window);
            this._add(actor.meta_window);
            this._layDesktop();
        }, this);
        global.display.connectObject('window-created', (_d, window) => {
            this._adopt(window);
            if (this._remembered.some(r => r.pid === window.get_pid()))
                Main.wm.skipNextEffect(window.get_compositor_private());
        },
            'workareas-changed', () => this._object.emit_signal('AreasChanged', null), this);
        Main.layoutManager.connectObject('monitors-changed', () => {
            this._layDesktop();
            // Another main display alone does not change the work areas since 50.
            this._object.emit_signal('AreasChanged', null);
        }, this);
        global.get_window_actors().forEach(actor => {
            this._adopt(actor.meta_window);
            this._add(actor.meta_window);
        });
    }

    destroy() {
        global.window_manager.disconnectObject(this);
        global.display.disconnectObject(this);
        Main.layoutManager.disconnectObject(this);
        this._identified();
        this._forget();
        this._panes().forEach(window => window.disconnectObject(this));
        Gio.DBus.session.unown_name(this._name);
        this._object.unexport();
        [...this._shadows.keys()].forEach(window => this._remove(window));
    }

    // -- on the bus ------------------------------------------------------------

    _open(pid = null) {
        return global.get_window_actors().map(actor => actor.meta_window)
            .filter(w => FRAMED.includes(w.window_type) && (pid === null || w.get_pid() === pid));
    }

    Windows() {
        return this._open().filter(w => !w.skip_taskbar).map(w => [w.get_pid(), w.title ?? '', w.get_wm_class() ?? '']);
    }

    Room() {
        const {x, y, width, height} = this._room();
        return [x, y, width, height];
    }

    // The room on both sides of a menu that this program has open; -1 when there is none of this size.
    Beside(pid, width, height) {
        const menu = global.get_window_actors().map(actor => actor.meta_window).find(w => {
            const frame = w.get_frame_rect();
            return w.get_pid() === pid && MENUS.includes(w.window_type) && Math.abs(frame.width - width) <= 1 && Math.abs(frame.height - height) <= 1;
        });
        if (!menu)
            return [-1, -1];
        const frame = menu.get_frame_rect(), area = Main.layoutManager.getWorkAreaForMonitor(menu.get_monitor());
        return [frame.x - area.x, area.x + area.width - frame.x - frame.width].map(n => Math.max(0, n));
    }

    // The free part of these displays, from their top left corners.
    Areas(names) {
        return names.map(name => {
            const monitor = this._monitor(name);
            if (!monitor)
                return [0, 0, 0, 0];
            const area = Main.layoutManager.getWorkAreaForMonitor(monitor.index);
            return [area.x - monitor.x, area.y - monitor.y, area.width, area.height];
        });
    }

    // Which of these displays is the main one. GNOME 50 tells others that the one before still is, too.
    MainOf(names) {
        return names.find(name => this._monitor(name)?.index === Main.layoutManager.primaryIndex) ?? '';
    }

    // Shows a number on each display.
    Identify(numbers) {
        this._identified();
        for (const [name, number] of Object.entries(numbers)) {
            const monitor = this._monitor(name);
            if (!monitor)
                continue;
            const scale = St.ThemeContext.get_for_stage(global.stage).scale_factor;
            const label = new St.Label({style_class: 'win11-display-number', text: number, reactive: false});
            Main.uiGroup.add_child(label);
            label.set_position(monitor.x + 40 * scale, monitor.y + monitor.height - 250 * scale);
            this._labels.push(label);
        }
        this._identifyId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, IDENTIFY_TIME, () => {
            this._identifyId = 0;
            this._identified();
            return GLib.SOURCE_REMOVE;
        });
    }

    _identified() {
        if (this._identifyId)
            GLib.source_remove(this._identifyId);
        this._identifyId = 0;
        this._labels.splice(0).forEach(label => label.destroy());
    }

    // By the name of its connector, such as eDP-1.
    _monitor(name) {
        return Main.layoutManager.monitors[global.backend.get_monitor_manager().get_monitor_for_connector(name)];
    }

    // -- the desktop icons --------------------------------------------------------

    // Only a program that the shell itself has started can be the desktop.
    Desktop(program) {
        try {
            const launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.NONE);
            launcher.set_cwd(GLib.get_home_dir());
            const client = startClient(launcher, [program, '--desktop-native']);
            desktop = client ?? desktop;
            return !!client;
        } catch (e) {
            console.warn(`win11-taskbar: the icons cannot run on Wayland: ${e.message}`);
            return false;
        }
    }

    _owned(window) {
        try {
            return !!desktop?.owns_window(window);
        } catch {
            return false;
        }
    }

    _panes() {
        return global.display.list_all_windows().filter(w => w.title?.startsWith(DESKTOP) && this._owned(w));
    }

    _adopt(window) {
        if (window.get_client_type() !== Meta.WindowClientType.WAYLAND || !this._owned(window) || window.get_transient_for())
            return;
        window.connectObject('notify::title', () => this._lay(window), 'unmanaged', () => window.disconnectObject(this), this);
        this._lay(window);
    }

    _lay(window) {
        if (!window.title?.startsWith(DESKTOP))
            return;
        if (window.window_type !== WindowType.DESKTOP)
            makeDesktop(desktop, window);
        const monitor = this._monitor(window.title.slice(DESKTOP.length));
        const frame = window.get_frame_rect();
        if (monitor && (frame.x !== monitor.x || frame.y !== monitor.y || frame.width !== monitor.width || frame.height !== monitor.height))
            window.move_resize_frame(false, monitor.x, monitor.y, monitor.width, monitor.height);
    }

    _layDesktop() {
        this._panes().forEach(window => this._lay(window));
    }

    Above(pid, on) {
        if (on)
            above.add(pid);
        else
            above.delete(pid);
        this._open(pid).filter(isNative).forEach(w => (on ? w.make_above() : w.unmake_above()));
    }

    Raise(pid) {
        const window = this._open(pid).filter(isNative).at(-1);
        if (window)
            Main.activateWindow(window);
    }

    // -- where they open ----------------------------------------------------------

    _room() {
        return Main.layoutManager.getWorkAreaForMonitor(global.display.get_current_monitor());
    }

    // In the middle of the display in use, each further one of the same kind a little lower.
    _place(window) {
        if (!isNative(window) || window.window_type !== WindowType.NORMAL || window.get_transient_for())
            return;
        if (maximizedIn(window) || window.is_fullscreen()) {
            window.move_to_monitor(global.display.get_current_monitor());
            return;
        }
        const area = this._room(), frame = window.get_frame_rect();
        const width = Math.min(frame.width, area.width), height = Math.min(frame.height, area.height);
        const others = this._open().filter(w => w !== window && isNative(w) && w.get_wm_class() === window.get_wm_class() && !w.get_transient_for());
        const step = 28 * (others.length % 8);
        window.move_resize_frame(false,
            area.x + Math.min(Math.floor((area.width - width) / 2) + step, area.width - width),
            area.y + Math.min(Math.floor((area.height - height) / 2) + step, area.height - height), width, height);
    }

    // The windows of this program are about to be made anew, and should not seem to have moved.
    Remember(pid) {
        // Several programs do this at the same time, when the scale changes.
        if (this._rememberId)
            GLib.source_remove(this._rememberId);
        else
            this._focus = global.display.focus_window;
        this._remembered = this._remembered.filter(r => r.pid !== pid).concat(this._open(pid).filter(isNative).map(window => ({
            pid, title: window.title, child: !!window.get_transient_for(), frame: window.get_frame_rect(), minimized: window.minimized,
            workspace: window.on_all_workspaces ? null : window.get_workspace(), focused: window === this._focus,
        })));
        this._rememberId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, REMEMBER_TIME, () => {
            this._rememberId = 0;
            this._forget();
            return GLib.SOURCE_REMOVE;
        });
    }

    _bringBack(window) {
        const child = !!window.get_transient_for();
        const i = this._remembered.findIndex(r => r.pid === window.get_pid() && r.title === window.title && r.child === child);
        if (i < 0)
            return false;
        const [{frame, minimized, workspace, focused}] = this._remembered.splice(i, 1);
        if (workspace && workspace !== window.get_workspace())
            window.change_workspace(workspace);
        if (!maximizedIn(window) && !window.is_fullscreen())
            window.move_resize_frame(false, frame.x, frame.y, frame.width, frame.height);
        else
            window.move_to_monitor(global.display.get_monitor_index_for_rect(frame));
        if (minimized) {
            Main.wm.skipNextEffect(window.get_compositor_private());
            window.minimize();
        }
        if (focused)
            this._focus = window;
        if (this._remembered.length === 0)
            this._forget();
        return true;
    }

    _forget() {
        if (this._rememberId)
            GLib.source_remove(this._rememberId);
        this._rememberId = 0;
        this._remembered = [];
        const focus = this._focus;
        this._focus = null;
        if (focus?.get_compositor_private() && !focus.minimized && global.display.focus_window !== focus)
            focus.focus(global.get_current_time());
    }

    // -- shadows ----------------------------------------------------------------

    _add(window) {
        const actor = window.get_compositor_private();
        if (!actor || this._shadows.has(window) || !isNative(window) || !FRAMED.includes(window.window_type))
            return;
        if (above.has(window.get_pid()))
            window.make_above();
        const shadow = new St.Widget({style_class: 'win11-window-shadow', reactive: false});
        shadow.add_constraint(new Clutter.BindConstraint({source: actor, coordinate: Clutter.BindCoordinate.SIZE}));
        actor.insert_child_at_index(shadow, 0);
        this._shadows.set(window, shadow);
        // The window's picture can go before the window does, and takes the shadow with it.
        shadow.connect('destroy', () => {
            window.disconnectObject(this);
            this._shadows.delete(window);
        });
        const sync = () => {
            shadow.visible = !maximizedIn(window) && !window.is_fullscreen();
            shadow[window.appears_focused ? 'add_style_pseudo_class' : 'remove_style_pseudo_class']('focus');
        };
        window.connectObject(
            'notify::maximized-horizontally', sync, 'notify::maximized-vertically', sync, 'notify::fullscreen', sync,
            'notify::appears-focused', sync, 'unmanaged', () => this._remove(window), this);
        sync();
    }

    _remove(window) {
        this._shadows.get(window)?.destroy();
    }
}
