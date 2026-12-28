// Acrylic for the menus of our own programs. A program cannot see what is behind its windows, so it leaves the inside
// of a menu empty and the glass is put there. Whether there will be any, it learns from the bus: GLASS is 0 when not,
// and otherwise the size of a pixel of the style sheet.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import St from 'gi://St';

import {scaleFactor} from './flyout.js';
import {onWayland} from './versions.js';

const NAME = 'io.github.WakifRajin.Win11Glass';
const PATH = '/io/github/WakifRajin/Win11Glass';
const XML = `<node><interface name="${NAME}"><property name="Glass" type="i" access="read"/><signal name="Close"/></interface></node>`;
// On X11 a window has two names. Which is which depends on how the program was started, so either will do.
const IDS = ['win11-file-picker', 'win11-file-explorer', 'win11-settings', 'win11-task-manager', 'win11-desktop',
    'File Explorer', 'Task Manager', 'Windows 11 Desktop'];
const known = window => IDS.includes(window.get_wm_class()) || IDS.includes(window.get_wm_class_instance());
const {WindowType} = Meta;
const MENUS = [WindowType.POPUP_MENU, WindowType.DROPDOWN_MENU, WindowType.COMBO, WindowType.OVERRIDE_OTHER];
const [SIDE, TOP] = [13, 11];       // the shadow the program draws around its menu, see glass.py
const LEAST = 60;                   // smaller ones are hints, which have a background of their own

export class AppGlass {
    constructor(acrylic) {
        this._acrylic = acrylic;
        this._panes = new Map();        // window: the widget in it
        this._object = Gio.DBusExportedObject.wrapJSObject(XML, this);
        this._object.export(Gio.DBus.session, PATH);
        this._name = Gio.DBus.session.own_name(NAME, Gio.BusNameOwnerFlags.REPLACE, null, null);
        acrylic.onChanged = () => this._tell();
        St.ThemeContext.get_for_stage(global.stage).connectObject('notify::scale-factor', () => this._tell(), this);
        global.window_manager.connectObject('map', (_w, actor) => this._add(actor), this);
    }

    get Glass() {
        return this._acrylic.on ? scaleFactor() : 0;
    }

    _tell() {
        this._object.emit_property_changed('Glass', new GLib.Variant('i', this.Glass));
        this._object.flush();
    }

    // A menu of an X11 program in a Wayland session does not notice that a shortcut was used.
    closeMenus() {
        if (onWayland() && global.get_window_actors().map(a => a.meta_window).some(w =>
            MENUS.includes(w.window_type) && w.get_client_type() === Meta.WindowClientType.X11 && this._ours(w)))
            this._object.emit_signal('Close', null);
    }

    _ours(window) {
        if (known(window))
            return true;
        const pid = window.get_pid();       // menus of a Wayland program have no class
        return pid > 0 && global.get_window_actors().some(a => a.meta_window.get_pid() === pid && known(a.meta_window));
    }

    _add(actor) {
        const window = actor.meta_window, s = scaleFactor();
        if (!this._acrylic.on || !MENUS.includes(window.window_type) || this._panes.has(window) || !this._ours(window))
            return;
        const pane = new St.Widget({reactive: false, x: SIDE * s, y: TOP * s});
        const fit = () => {
            const {width, height} = window.get_frame_rect();
            pane.visible = height >= LEAST * s;
            pane.set_size(Math.max(1, width - 2 * SIDE * s), Math.max(1, height - 2 * TOP * s));
        };
        fit();
        actor.insert_child_at_index(pane, 0);
        this._panes.set(window, pane);
        this._acrylic.behind(pane, {within: actor, shadow: false});
        window.connectObject('size-changed', fit, 'position-changed', () => this._acrylic.moved(pane),
            'unmanaging', () => this._remove(window), this);
    }

    // The pane stays to fade out with the menu.
    _remove(window) {
        window.disconnectObject(this);
        this._panes.delete(window);
    }

    destroy() {
        this._acrylic.onChanged = null;
        St.ThemeContext.get_for_stage(global.stage).disconnectObject(this);
        global.window_manager.disconnectObject(this);
        [...this._panes].forEach(([window, pane]) => {
            this._remove(window);
            pane.destroy();
        });
        Gio.DBus.session.unown_name(this._name);
        this._object.unexport();
    }
}
