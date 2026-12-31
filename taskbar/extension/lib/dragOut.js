// Dragging an app or a file out of Start or its search: to the desktop, which gets a shortcut there, or an app to the
// taskbar, which pins it. GNOME cannot hand something over to a program that way, so File Explorer, which shows the
// desktop icons, is told on the bus where it was dropped.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import St from 'gi://St';

import * as DND from 'resource:///org/gnome/shell/ui/dnd.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {scaleFactor} from './flyout.js';

import {endDrops} from './favorites.js';

const ICONS = 'io.github.WakifRajin.Win11DesktopIcons', PATH = '/io/github/WakifRajin/Win11DesktopIcons';
const TITLE = 'Desktop on ';        // and the name of the display: the windows with the icons, see desktop.py

function uriOf({app, uri}) {
    const file = app?.get_app_info()?.get_filename();
    return uri ?? (file ? GLib.filename_to_uri(file, null) : null);
}

// The window with the desktop icons at this place, if no other lies over it.
function desktopAt(x, y) {
    for (const actor of global.get_window_actors().reverse()) {
        const window = actor.meta_window, r = window?.get_frame_rect();
        if (!actor.visible || !r || window.minimized || x < r.x || y < r.y || x >= r.x + r.width || y >= r.y + r.height)
            continue;
        return window.window_type === Meta.WindowType.DESKTOP && window.title?.startsWith(TITLE) ? window : null;
    }
    return null;
}

// There for as long as something is dragged. GNOME looks for the target among everything there is, even what lies
// unseen over the desktop such as the room for notifications. So a floor between the windows and Start tells whether
// the pointer is over the windows, and a cover on top of everything is the target then.
class Desktop {
    constructor(host) {
        this.dropped = false;
        const size = {width: global.screen_width, height: global.screen_height};
        this._floor = new St.Widget({...size, reactive: true});
        Main.uiGroup.insert_child_above(this._floor, global.window_group);
        this._cover = new St.Widget({...size, visible: false});
        this._cover._delegate = this;
        Main.uiGroup.add_child(this._cover);
        this._tip = new St.BoxLayout({style_class: 'win11-tooltip win11-drag-tip', visible: false});
        this._tip.add_child(new St.Icon({icon_name: 'insert-link-symbolic', icon_size: 14, y_align: Clutter.ActorAlign.CENTER}));
        this._tip.add_child(new St.Label({text: 'Create link in Desktop', y_align: Clutter.ActorAlign.CENTER}));
        host.theme.track(this._tip);
        Main.uiGroup.add_child(this._tip);
        this._monitor = {dragMotion: ({source, x, y}) => this._over(source, x, y)};
        DND.addDragMonitor(this._monitor);
    }

    _isOver(x, y) {
        return global.stage.get_actor_at_pos(Clutter.PickMode.REACTIVE, x, y) === this._floor;
    }

    _over(source, x, y) {
        this._cover.visible = this._isOver(x, y);
        const here = this._cover.visible && uriOf(source) && desktopAt(x, y);
        this._tip.visible = !!here;
        if (!here)
            return this._cover.visible ? DND.DragMotionResult.NO_DROP : DND.DragMotionResult.CONTINUE;
        const s = scaleFactor(), r = here.get_frame_rect(), [, width] = this._tip.get_preferred_width(-1), [, height] = this._tip.get_preferred_height(-1);
        this._tip.set_position(Math.round(Math.min(x + 18 * s, r.x + r.width - width)), Math.round(Math.min(y + 30 * s, r.y + r.height - height)));
        Main.uiGroup.set_child_above_sibling(this._tip, null);
        return DND.DragMotionResult.COPY_DROP;
    }

    acceptDrop(source, _actor, x, y) {
        const uri = uriOf(source), here = uri && this._isOver(x, y) && desktopAt(x, y);
        if (!here)
            return false;
        this.dropped = true;
        // As a part of the display, because programs count its pixels in another way.
        const r = here.get_frame_rect();
        const args = new GLib.Variant('(sddas)', [here.title.slice(TITLE.length), (x - r.x) / r.width, (y - r.y) / r.height, [uri]]);
        Gio.DBus.session.call(ICONS, PATH, ICONS, 'Drop', args, null, Gio.DBusCallFlags.NO_AUTO_START, 5000, null, (bus, result) => {
            try {
                bus.call_finish(result);
            } catch (e) {
                console.warn(`win11-taskbar: no shortcut on the desktop: ${e.message}`);
            }
        });
        return true;
    }

    destroy() {
        DND.removeDragMonitor(this._monitor);
        [this._tip, this._cover, this._floor].forEach(actor => actor.destroy());
    }
}

function iconIn(actor) {
    if (actor instanceof St.Icon)
        return actor;
    for (const child of actor.get_children()) {
        const icon = iconIn(child);
        if (icon)
            return icon;
    }
    return null;
}

// item: the app, or the uri of a file, and icon(size) for what follows the pointer.
export function dragOut(button, start, {app = null, uri = null, icon}) {
    button._delegate = {
        app, uri,
        getDragActor: () => icon(48) ?? new St.Icon({icon_name: 'text-x-generic', icon_size: 48}),
        getDragActorSource: () => iconIn(button) ?? button,
    };
    const draggable = DND.makeDraggable(button, {timeoutThreshold: 250, dragActorOpacity: 215});
    let desktop = null;
    const end = () => {
        const done = desktop;
        desktop = null;
        done?.destroy();
        return done?.dropped;
    };
    draggable.connect('drag-begin', () => {
        end();
        desktop = new Desktop(start.host);
    });
    draggable.connect('drag-end', () => {
        endDrops();
        if (end())
            start.close();
    });
    button.connect('destroy', end);
}
