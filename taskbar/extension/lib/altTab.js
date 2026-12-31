// Alt+Tab: live pictures of the open windows, and of the groups that were snapped together.
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {SwitcherPopup} from 'resource:///org/gnome/shell/ui/switcherPopup.js';

import {monitorInUse, scaleFactor} from './flyout.js';
import {appIcon, HEADER, neighbour, PADDING, rows, usableWindows, WindowCard, WindowPicture} from './pictures.js';
import {rectOf} from './snapLayouts.js';
import {VERTICAL} from './versions.js';

const DELAY = 70;       // ms before it shows, so that a quick Alt+Tab does not flash

// Snapped windows as one picture, each in its place.
export const GroupCard = GObject.registerClass(
class Win11GroupCard extends St.Button {
    _init(snap, group, width, height) {
        super._init({style_class: 'win11-card', reactive: true, track_hover: true, can_focus: true, accessible_name: 'Group'});
        this.group = group;
        const s = scaleFactor();
        const box = new St.BoxLayout({...VERTICAL});
        this.child = box;
        const header = this.header = new St.BoxLayout({style_class: 'win11-card-header', width});
        group.windows.slice(0, 4).forEach(w => header.add_child(appIcon(w, 16)));
        const title = new St.Label({text: 'Group', x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        title.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        header.add_child(title);
        box.add_child(header);
        const picture = this.picture = new Clutter.Actor({width, height});
        for (const w of group.windows) {
            const r = rectOf(snap.stateOf(w).zone, {x: 0, y: 0, width: width + 3 * s, height: height + 3 * s});
            const one = new WindowPicture(w, Math.max(4, r.width - 3 * s), Math.max(4, r.height - 3 * s), 4);
            one.set_position(r.x, r.y);
            picture.add_child(one);
        }
        box.add_child(picture);
    }
});

// Windows, each followed by its group the first time one of that group comes up.
export function withGroups(host, windows) {
    const seen = new Set();
    return windows.flatMap(window => {
        const group = host.snap?.groupOf(window);
        if (!group || seen.has(group) || !group.windows.every(w => windows.includes(w)))
            return [{window}];
        seen.add(group);
        return [{window}, {group}];
    });
}

export const sizeOf = item => item.window ? item.window.get_frame_rect()
    : Main.layoutManager.monitors[item.group.monitor] ?? {width: 16, height: 9};

const CardList = GObject.registerClass({
    Signals: {
        'item-activated': {param_types: [GObject.TYPE_INT]},
        'item-entered': {param_types: [GObject.TYPE_INT]},
        'item-removed': {param_types: [GObject.TYPE_INT]},
    },
}, class Win11CardList extends St.Widget {
    _init(host, items, monitor) {
        super._init({style_class: 'win11-flyout win11-switcher', reactive: true});
        this._host = host;
        this._monitor = monitor;
        host.theme.track(this);
        host.acrylic?.behind(this);
        this.build(items);
    }

    build(items) {
        const s = scaleFactor();
        const monitor = this._monitor;
        this.destroy_all_children();
        const inside = 16 * s, frame = [2 * PADDING * s, (HEADER + PADDING) * s];
        const {places, total} = rows(items.map(sizeOf), monitor.width * 0.86, monitor.height * 0.82,
            {gap: 8 * s, tallest: Math.min(190 * s, monitor.height * 0.24), frame});
        this.places = places;
        this.cards = items.map((item, i) => {
            const p = places[i];
            const card = item.window ? new WindowCard(this._host, item.window, p.width, p.height)
                : new GroupCard(this._host.snap, item.group, p.width, p.height);
            card.set_position(inside + p.x, inside + p.y);
            card.can_focus = false;
            card.connect('clicked', (_c, button) => button === Clutter.BUTTON_MIDDLE && item.window
                ? item.window.delete(global.get_current_time()) : this.emit('item-activated', i));
            card.connect('notify::hover', () => card.hover && this.emit('item-entered', i));
            if (item.window)
                card.connect('close-window', () => item.window.delete(global.get_current_time()));
            this.add_child(card);
            return card;
        });
        this._size = [total.width + 2 * inside, total.height + 2 * inside];
        this.queue_relayout();
    }

    vfunc_get_preferred_width() {
        return [this._size[0], this._size[0]];
    }

    vfunc_get_preferred_height() {
        return [this._size[1], this._size[1]];
    }

    highlight(n) {
        this.cards.forEach((c, i) => {
            if (i === n)
                c.add_style_class_name('selected');
            else
                c.remove_style_class_name('selected');
        });
        const card = this.cards[n];
        if (card)
            this.accessible_name = card.accessible_name;
    }
});

const Switcher = GObject.registerClass(
class Win11Switcher extends SwitcherPopup {
    _init(host) {
        const workspace = host.settings.get_boolean('alt-tab-all-desktops') ? null : global.workspace_manager.get_active_workspace();
        super._init(withGroups(host, usableWindows(workspace)));
        this.remove_style_class_name('switcher-popup');
        this._host = host;
        this._monitor = monitorInUse();
        this._switcherList = new CardList(host, this._items, this._monitor);
        this._items.filter(i => i.window).forEach(({window}) =>
            window.connectObject('unmanaged', () => this._drop(window), this));
    }

    // GNOME always has it on the main display.
    vfunc_allocate(box) {
        this.set_allocation(box);
        const {x, y, width, height} = this._monitor;
        const [w, h] = [this._switcherList.get_preferred_width(-1)[1], this._switcherList.get_preferred_height(-1)[1]];
        const child = new Clutter.ActorBox();
        child.set_origin(x + Math.max(0, Math.floor((width - w) / 2)), y + Math.max(0, Math.floor((height - h) / 2)));
        child.set_size(Math.min(w, width), h);
        this._switcherList.allocate(child);
    }

    show(...args) {
        const shown = super.show(...args);
        if (this._initialDelayTimeoutId) {
            GLib.source_remove(this._initialDelayTimeoutId);
            this._initialDelayTimeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, DELAY, () => {
                this._showImmediately();
                return GLib.SOURCE_REMOVE;
            });
        }
        return shown;
    }

    _drop(window) {
        if (!this._haveModal)
            return;
        const at = this._items[this._selectedIndex];
        // A group with one window left is none.
        this._items = this._items.filter(i => i.window !== window && !(i.group && (i.group.windows.includes(window) || i.group.windows.length < 2)));
        if (this._items.length === 0) {
            this.fadeAndDestroy();
            return;
        }
        this._switcherList.build(this._items);
        const still = this._items.indexOf(at);
        this._select(still >= 0 ? still : Math.min(this._selectedIndex, this._items.length - 1));
    }

    _initialSelection(backward) {
        // The second one is the window used before this one, unless a group sits there.
        const first = this._items.findIndex((item, i) => i > 0 && item.window);
        this._select(backward ? this._items.length - 1 : Math.max(0, first));
    }

    _keyPressHandler(key, action) {
        const name = {[Clutter.KEY_KP_Left]: Clutter.KEY_Left, [Clutter.KEY_KP_Right]: Clutter.KEY_Right}[key] ?? key;
        const [, , mods] = global.get_pointer();
        if (action === 0 && (name === Clutter.KEY_Tab || name === Clutter.KEY_ISO_Left_Tab) || this._host.switching.isTab(action))
            this._select(mods & Clutter.ModifierType.SHIFT_MASK ? this._previous() : this._next());
        else if ([Clutter.KEY_Left, Clutter.KEY_Right, Clutter.KEY_Up, Clutter.KEY_Down].includes(name))
            this._select(neighbour(this._switcherList.places, this._selectedIndex, name));
        else if (name === Clutter.KEY_Delete)
            this._items[this._selectedIndex]?.window?.delete(global.get_current_time());
        else
            return Clutter.EVENT_PROPAGATE;
        return Clutter.EVENT_STOP;
    }

    _finish(timestamp) {
        const item = this._items[this._selectedIndex];
        super._finish(timestamp);
        if (item?.window)
            Main.activateWindow(item.window);
        else if (item?.group)
            this._host.snap?.raiseGroup(item.group);
    }
});

export function showSwitcher(host, binding) {
    const popup = new Switcher(host);
    if (!popup.show(binding.is_reversed(), binding.get_name(), binding.get_mask()))
        popup.destroy();
    return popup;
}
