// What differs between the versions of GNOME, 46 to 51. One and the same extension runs on all of them, so whatever has
// moved is looked up here, by what is there and not by the number of the version.
import Clutter from 'gi://Clutter';
import Cogl from 'gi://Cogl';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import St from 'gi://St';

const REST = 1000;          // ms without anyone at the computer

// From 50 on there is nothing but Wayland.
export const onWayland = () => Meta.is_wayland_compositor?.() ?? true;

// Clutter's own colours went in 47.
export const Color = Clutter.Color ?? Cogl.Color;

// Clutter had it itself until 51.
export const backend = () => Clutter.get_default_backend?.() ?? global.stage.get_context().get_backend();

// Boxes with one thing under the other: `new St.BoxLayout({...VERTICAL})`.
export const VERTICAL = 'orientation' in St.BoxLayout.prototype ? {orientation: Clutter.Orientation.VERTICAL} : {vertical: true};

export function setVertical(box, on) {
    if ('orientation' in box)
        box.orientation = on ? Clutter.Orientation.VERTICAL : Clutter.Orientation.HORIZONTAL;
    else
        box.vertical = on;
}

// The stage as a picture. Since 47 it can be asked for in other colours too, which nobody wants here.
export function stagePicture(area, scale, flags) {
    const {stage} = global;
    return stage.paint_to_content.length > 3 ? stage.paint_to_content(area, scale, null, flags) : stage.paint_to_content(area, scale, flags);
}

// -- where the pointer is ------------------------------------------------------

// Calls back with its place whenever that changed, and rests while nobody is at the computer. GNOME's own, which did
// just this, went in 51.
export class PointerWatch {
    constructor(interval, callback) {
        this._callback = callback;
        this._interval = interval;
        this._last = global.get_pointer();
        this._monitor = global.backend.get_core_idle_monitor();
        this._idle = this._monitor.add_idle_watch(REST, () => this._sleep());
        if (this._monitor.get_idletime() > REST)
            this._sleep();
        else
            this._wake();
    }

    _sleep() {
        this._stop();
        this._active ??= this._monitor.add_user_active_watch(() => {
            this._active = null;        // it is for one time only
            this._look();
            this._wake();
        });
    }

    _wake() {
        if (this._gone || this._id)
            return;
        this._id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, this._interval, () => {
            this._look();
            return this._id ? GLib.SOURCE_CONTINUE : GLib.SOURCE_REMOVE;
        });
    }

    _stop() {
        if (this._id)
            GLib.source_remove(this._id);
        this._id = 0;
    }

    _look() {
        const now = global.get_pointer();
        if (now[0] === this._last[0] && now[1] === this._last[1])
            return;
        this._last = now;
        this._callback(now[0], now[1]);
    }

    remove() {
        this._gone = true;
        this._stop();
        this._monitor.remove_watch(this._idle);
        if (this._active)
            this._monitor.remove_watch(this._active);
        this._active = null;
    }
}

// -- maximizing: since 49 without saying in which direction --------------------

export const maximizedIn = window =>
    (window.maximized_horizontally ? Meta.MaximizeFlags.HORIZONTAL : 0) | (window.maximized_vertically ? Meta.MaximizeFlags.VERTICAL : 0);

export const maximize = window => (window.get_maximized ? window.maximize(Meta.MaximizeFlags.BOTH) : window.maximize());

export const unmaximize = window => (window.get_maximized ? window.unmaximize(Meta.MaximizeFlags.BOTH) : window.unmaximize());

// -- moving a window with the pointer: since 49 there are sprites for pointers and fingers --

export function beginGrab(window, op) {
    const clutter = backend(), time = global.get_current_time();
    if (clutter.get_pointer_sprite)
        window.begin_grab_op(op, clutter.get_pointer_sprite(global.stage), time, null);
    else
        window.begin_grab_op(op, clutter.get_default_seat().get_pointer(), null, time, null);
}

// -- a program that the shell starts itself, and that may be the desktop -------

export function startClient(launcher, command) {
    const {WaylandClient} = Meta;
    if (WaylandClient.new_subprocess)
        return WaylandClient.new_subprocess(global.context, launcher, command);
    const client = WaylandClient.new(global.context, launcher);
    if (!client.make_desktop)
        return null;
    client.spawnv(global.display, command);
    return client;
}

export const makeDesktop = (client, window) =>
    (client.make_desktop ? client.make_desktop(window) : window.set_type(Meta.WindowType.DESKTOP));
