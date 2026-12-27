// The Open and Save windows that File Explorer shows for other programs: each belongs to the program that asked.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const NAME = 'io.github.WakifRajin.Win11Pickers', PATH = '/io/github/WakifRajin/Win11Pickers';
const XML = `<node><interface name="${NAME}"><method name="Guard"><arg type="i" direction="in"/></method></interface></node>`;
const {WindowType} = Meta;
const FRAMED = [WindowType.NORMAL, WindowType.DIALOG, WindowType.MODAL_DIALOG];

// A part of the program that asked, so not in the taskbar or Alt+Tab.
export const isPicker = window => [window.get_wm_class(), window.get_wm_class_instance()].some(name => name?.toLowerCase() === 'win11-file-picker');

export class Pickers {
    constructor() {
        this._guards = new Set();
        this._awaited = null;
        this._object = Gio.DBusExportedObject.wrapJSObject(XML, this);
        this._object.export(Gio.DBus.session, PATH);
        this._name = Gio.DBus.session.own_name(NAME, Gio.BusNameOwnerFlags.REPLACE, null, null);
        global.window_manager.connectObject('map', (_w, actor) => {
            if (this._awaited && actor.meta_window.get_pid() === this._awaited) {
                const pid = this._awaited;
                this._awaited = null;
                this.Guard(pid);
            }
        }, this);
        global.display.connectObject('notify::focus-window', () => {
            const window = global.display.focus_window;
            if (window && window !== this._now)
                [this._before, this._now] = [this._now, window];
        }, this);
        this._now = global.display.focus_window;
    }

    destroy() {
        [...this._guards].forEach(over => over());
        this._before = this._now = null;
        global.window_manager.disconnectObject(this);
        global.display.disconnectObject(this);
        Gio.DBus.session.unown_name(this._name);
        this._object.unexport();
    }

    _open(pid) {
        return global.get_window_actors().map(actor => actor.meta_window)
            .filter(w => FRAMED.includes(w.window_type) && w.get_pid() === pid);
    }

    // The Open or Save window of another program: as long as it is there, a click on that program leads to it, as in
    // Windows. Which program that is only the shell knows: the one in use when the window comes.
    Guard(pid) {
        const window = this._open(pid).at(-1);
        const owner = global.display.focus_window === window ? this._before : global.display.focus_window;
        if (!window) {
            this._awaited = pid;        // not on the screen yet
            return;
        }
        if (owner && owner !== window && owner.get_pid() !== pid)
            window._win11Owner = owner;
        Main.activateWindow(window);
        global.display.notify('focus-window');     // the taskbar shows the owner in use
        if (!owner || owner === window || owner.get_pid() === pid)
            return;
        const front = () => {
            const last = this._open(pid).at(-1);        // it may ask something itself
            if (last && global.display.focus_window === owner && !owner.minimized)
                Main.activateWindow(last, global.display.get_current_time_roundtrip());     // newer than the click, or X11 refuses
        };
        const guard = {};
        const over = () => {
            global.display.disconnectObject(guard);
            window.disconnectObject(guard);
            owner.disconnectObject(guard);
            this._guards.delete(over);
        };
        this._guards.add(over);
        global.display.connectObject('notify::focus-window', () => {
            if (global.display.focus_window === owner)
                global.compositor.get_laters().add(Meta.LaterType.BEFORE_REDRAW, () => {
                    front();
                    return GLib.SOURCE_REMOVE;
                });
        }, guard);
        window.connectObject('unmanaged', () => {
            over();
            if (owner.get_compositor_private() && !owner.minimized)
                Main.activateWindow(owner);
        }, guard);
        owner.connectObject('unmanaged', over, guard);
    }
}
