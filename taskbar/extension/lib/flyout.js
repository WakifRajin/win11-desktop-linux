// Windows 11 style flyouts and menus, built on the shell's own popup menus so
// that focus, grabs, Escape and clicking elsewhere behave as usual.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as BoxPointer from 'resource:///org/gnome/shell/ui/boxpointer.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

// For Blur my Shell: these have their own glass and colours, and its rules would win over ours.
export const NOT_BLURRED = 'bms-popup-blur-skip';

export const scaleFactor = () => St.ThemeContext.get_for_stage(global.stage).scale_factor;

// The display being worked on: that of the window in use, or else of the pointer.
export function monitorInUse() {
    const window = global.display.focus_window, {monitors, primaryMonitor} = Main.layoutManager;
    const normal = window && !window.is_skip_taskbar() && !window.minimized && window.get_window_type() !== 1 /* DESKTOP */;
    return monitors[normal ? window.get_monitor() : global.display.get_current_monitor()] ?? primaryMonitor;
}

// For switching off: whatever goes wrong in one step, the next ones still run,
// so that the desktop always comes back whole.
export function attempt(step) {
    try {
        step();
    } catch (e) {
        logError(e, 'win11-taskbar');
    }
}

export function slideIn(actor, distance = 40) {
    actor.remove_all_transitions();
    actor.translation_y = distance * scaleFactor();
    actor.ease({
        translation_y: 0,
        duration: 220,
        mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
        // The last step can leave a line of the one before at the border.
        onStopped: () => actor.queue_redraw(),
    });
}

// Large flyouts rise from behind the taskbar, not over it.
export function riseBehind(bar, actor) {
    if (bar?.get_parent() === Main.uiGroup && actor.get_parent() === Main.uiGroup)
        Main.uiGroup.set_child_below_sibling(actor, bar);
}

// Unlike the top bar's menus, these do not jump from one to the next when the
// pointer passes over another button, and one click is enough to switch.
export class FlyoutManager extends PopupMenu.PopupMenuManager {
    constructor(host) {
        super(Main.layoutManager.dummyCursor);
        this._host = host;
        onPressOutside(this, (menu, event) => host.forwardPress(menu, event));
    }

    // Since 51 there are controllers instead of the events further below.
    _checkHoveredMenu() {
    }

    _keyPress() {
        const [, symbol] = this._keyController.get_key(), [, pressed] = this._keyController.get_state();
        const menu = this.activeMenu;
        if (symbol === Clutter.KEY_Escape && menu.onEscape?.())
            return Clutter.EVENT_STOP;
        if (symbol === Clutter.KEY_F4 && pressed & Clutter.ModifierType.MOD1_MASK) {
            menu.close();
            return Clutter.EVENT_STOP;
        }
        return super._keyPress();
    }

    // Until 50.
    _onCapturedEvent(actor, event) {
        const type = event.type();
        if (type === Clutter.EventType.ENTER)
            return Clutter.EVENT_PROPAGATE;
        const menu = actor._delegate;
        if (type === Clutter.EventType.KEY_PRESS &&
            event.get_key_symbol() === Clutter.KEY_Escape && menu.onEscape?.())
            return Clutter.EVENT_STOP;
        if (type === Clutter.EventType.KEY_PRESS && event.get_key_symbol() === Clutter.KEY_F4 &&
            event.get_state() & Clutter.ModifierType.MOD1_MASK) {
            menu.close();
            return Clutter.EVENT_STOP;
        }
        const outside = isPressOutside(actor, event);
        const result = super._onCapturedEvent(actor, event);
        if (outside)
            this._host.forwardPress(menu, event);
        return result;
    }
}

export function isPressOutside(actor, event) {
    const type = event.type();
    return (type === Clutter.EventType.BUTTON_PRESS || type === Clutter.EventType.TOUCH_BEGIN) &&
        !actor.contains(global.stage.get_event_actor(event));
}

// Calls back with the menu and the event when a press elsewhere closes one of a manager's menus. Only since 51, where
// such a press no longer comes by the menu itself; returns a function that ends it.
export function onPressOutside(manager, callback) {
    const gesture = manager._clickGesture;
    if (!gesture)
        return () => {};
    // Once the menu is closed the gesture has forgotten them both.
    let menu = null, event = null;
    const ids = [
        gesture.connect('may-recognize', () => {       // answers just what GNOME's own does
            menu = manager.activeMenu;
            event = gesture.get_point_event(0);
            return !menu.actor.contains(global.stage.get_event_actor(event));
        }),
        gesture.connect('recognize', () => {
            if (menu && event)
                callback(menu, event);
            menu = event = null;
        }),
    ];
    return () => ids.forEach(id => gesture.disconnect(id));
}

// How a menu fades: a number until 50, words since 51.
export const NAMED = !!PopupMenu.PopupMenu.prototype._getPopupAnimationFromParams;
const FADE = NAMED ? {fadeOnly: true} : BoxPointer.PopupAnimation.FADE;

export class Flyout extends PopupMenu.PopupMenu {
    constructor(host, sourceActor, params = {}) {
        super(null, params.alignment ?? 0.5, params.side ?? St.Side.BOTTOM);
        this.host = host;
        this.sourceActor = sourceActor;
        this._slide = params.slide ?? 40;
        this.actor.style_class = `win11-boxpointer ${NOT_BLURRED}`;
        // GNOME shows a menu from a picture of it, in which the last step of the slide leaves specks beside the border. For
        // fading in and out that picture is enough.
        this.actor.set_offscreen_redirect(Clutter.OffscreenRedirect.AUTOMATIC_FOR_OPACITY);
        this.box.style_class = `win11-flyout ${NOT_BLURRED} ${params.styleClass ?? ''}`;
        host.theme.track(this.box);
        host.acrylic?.behind(this.box);
        Main.uiGroup.add_child(this.actor);
        this.actor.hide();
        (params.manager ?? host.flyouts).addMenu(this);
    }

    open() {
        if (this.isOpen)
            return;
        super.open(FADE);
        if (this.isOpen && this._slide)
            slideIn(this.box, this._slide);
    }

    close(animate = FADE) {
        super.close(animate === 0 && NAMED ? {animate: false} : animate);
    }
}

export class ContextMenu extends Flyout {
    constructor(host, sourceActor, params = {}) {
        super(host, sourceActor, {styleClass: 'win11-menu', slide: 12, ...params});
        this.connect('menu-closed', () => {
            // Not from inside its own signal.
            GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
                this.destroy();
                return GLib.SOURCE_REMOVE;
            });
        });
    }

    destroy() {
        if (this._gone)
            return;
        this._gone = true;
        super.destroy();
    }

    // icon: an icon name, a Gio.Icon, or a function returning an actor
    add(label, icon, callback) {
        const item = new PopupMenu.PopupBaseMenuItem();
        item.add_child(menuIcon(icon));
        item.label = new St.Label({text: label, y_align: Clutter.ActorAlign.CENTER});
        item.label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        item.add_child(item.label);
        item.label_actor = item.label;
        item.connect('activate', (_i, event) => callback(event));
        this.addMenuItem(item);
        return item;
    }

    addHeader(text) {
        const item = new PopupMenu.PopupBaseMenuItem({reactive: false, can_focus: false, style_class: 'win11-menu-header'});
        item.add_child(new St.Label({text}));
        this.addMenuItem(item);
    }

    addSeparator() {
        this.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
    }

    addSubMenu(label, icon) {
        const item = new PopupMenu.PopupSubMenuMenuItem(label, true);
        if (typeof icon === 'string')
            item.icon.icon_name = icon;
        this.addMenuItem(item);
        item.menu.add = (text, _icon, callback) => item.menu.addAction(text, callback);
        return item.menu;
    }

    popup() {
        if (this.isEmpty()) {
            this.destroy();
            return;
        }
        this.open();
        this.actor.navigate_focus(null, St.DirectionType.TAB_FORWARD, false);
        // Highlight nothing until a key is pressed, as with a mouse-opened menu.
        this.actor.grab_key_focus();
    }
}

function menuIcon(icon) {
    if (typeof icon === 'function')
        return icon();
    if (!icon)      // still keeps the texts in line
        return new St.Widget({width: 16 * scaleFactor()});
    const params = {style_class: 'popup-menu-icon'};
    if (icon instanceof Gio.Icon)
        params.gicon = icon;
    else
        params.icon_name = icon;
    return new St.Icon(params);
}

// Where the pointer is, as something a menu can point at.
export function pointerAnchor() {
    const [x, y] = global.get_pointer();
    Main.layoutManager.setDummyCursorGeometry(x, y, 0, 0);
    return Main.layoutManager.dummyCursor;
}
