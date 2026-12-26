// Right-click menus and the edit mode of quick settings: drag tiles to reorder
// them, unpin them, and add them again.
import Clutter from 'gi://Clutter';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {ContextMenu, pointerAnchor, scaleFactor} from './flyout.js';
import {lookup, openApp} from './menus.js';

const {EventType} = Clutter;
const within = (actor, x, y) => {
    const [ax, ay] = actor.get_transformed_position(), [w, h] = actor.get_transformed_size();
    return x >= ax && x < ax + w && y >= ay && y < ay + h;
};
const centre = actor => {
    const [x, y] = actor.get_transformed_position(), [w, h] = actor.get_transformed_size();
    return [x + w / 2 - actor.translation_x, y + h / 2 - actor.translation_y];
};

// The settings page that belongs to each part.
const SETTINGS = {
    _network: ['Go to network settings', 'gnome-wifi-panel.desktop'],
    _bluetooth: ['Go to Bluetooth settings', 'gnome-bluetooth-panel.desktop'],
    _volumeOutput: ['Go to sound settings', 'gnome-sound-panel.desktop'],
    _volumeInput: ['Go to sound settings', 'gnome-sound-panel.desktop'],
    _brightness: ['Go to display settings', 'gnome-display-panel.desktop'],
    _nightLight: ['Go to display settings', 'gnome-display-panel.desktop'],
    _darkMode: ['Go to appearance settings', 'gnome-ubuntu-panel.desktop'],
    _powerProfiles: ['Go to power settings', 'gnome-power-panel.desktop'],
    _system: ['Go to power settings', 'gnome-power-panel.desktop'],
    _rfkill: ['Go to network settings', 'gnome-network-panel.desktop'],
};

export class QuickEdit {
    constructor(panel) {
        this._panel = panel;
        this._host = panel._host;
        this._menu = panel._menu;
        this._indicator = panel._indicator;
        this.editing = false;
        this._menu.actor.connectObject('captured-event', (_a, event) => this._onEvent(event), this);
        this._menu.connectObject('open-state-changed', (_m, open) => !open && this.leave(), this);
        // The shell closes the panel on Escape before we see the key; in edit mode
        // that should only end editing.
        this._menu.close = animate => {
            const event = Clutter.get_current_event();
            if (this.editing && event?.type() === EventType.KEY_PRESS && event.get_key_symbol() === Clutter.KEY_Escape)
                this.leave();
            else
                Object.getPrototypeOf(this._menu).close.call(this._menu, animate);
        };
        // On the taskbar a right click opens a menu too, not the panel.
        this._indicator.connectObject('captured-event', (_a, event) => {
            if (event.type() !== EventType.BUTTON_PRESS || event.get_button() !== Clutter.BUTTON_SECONDARY)
                return Clutter.EVENT_PROPAGATE;
            const [x, y] = event.get_coords();
            this._host.tooltips.hide();
            this._showIndicatorMenu(x, y);
            return Clutter.EVENT_STOP;
        }, this);
    }

    // -- right click ------------------------------------------------------------

    _newMenu() {
        const {flyouts, subFlyouts} = this._host;
        return new ContextMenu(this._host, pointerAnchor(), {alignment: 0, manager: this._menu.isOpen ? subFlyouts : flyouts});
    }

    _addSettings(menu, [label, id]) {
        const target = lookup(id) ? id : 'org.gnome.Settings.desktop';
        menu.add(label, this._host.icon('settings-symbolic'), () => {
            this._menu.close();
            Main.overview.hide();
            openApp(target);
        });
    }

    _settingsOf(item) {
        if (item._win11Settings)
            return ['Go to settings', item._win11Settings];
        const name = Object.keys(SETTINGS).find(n => this._indicator[n]?.quickSettingsItems?.includes(item));
        return name ? SETTINGS[name] : ['Go to settings', 'org.gnome.Settings.desktop'];
    }

    _showIndicatorMenu(x, y) {
        const at = Object.keys(SETTINGS).find(n => this._indicator[n]?.mapped && within(this._indicator[n], x, y));
        const menu = this._newMenu();
        this._addSettings(menu, SETTINGS[at] ?? ['Go to settings', 'org.gnome.Settings.desktop']);
        menu.add('Edit quick settings', this._host.icon('edit-symbolic'), () => this.open());
        menu.popup();
    }

    showMenu(item) {
        const menu = this._newMenu();
        this.contextMenu = menu;
        if (item) {
            if (item.menu && item._win11Kind === 'tile')
                menu.add('Show more', this._host.icon('chevron-right-symbolic'), () => item.menu.open());
            this._addSettings(menu, this._settingsOf(item));
            if (item._win11Kind === 'tile')
                menu.add('Unpin', this._host.icon('unpin-symbolic'), () => this._panel.setPinned(item, false));
            menu.addSeparator();
        }
        menu.add('Edit quick settings', this._host.icon('edit-symbolic'), () => this.enter());
        menu.popup();
    }

    // -- edit mode --------------------------------------------------------------

    open() {
        this._menu.open();
        this.enter();
    }

    enter() {
        if (this.editing || !this._menu.isOpen)
            return;
        this.editing = true;
        this._host.tooltips.hide();
        this._menu.box.add_style_class_name('win11-quick-editing');
        const system = this._system = this._indicator._system?._systemItem;
        if (!system)
            return;
        const button = (label, icon, callback) => {
            const box = new St.BoxLayout({style_class: 'win11-quick-edit-label'});
            box.add_child(new St.Icon({gicon: this._host.icon(icon), icon_size: 14, y_align: Clutter.ActorAlign.CENTER}));
            box.add_child(new St.Label({text: label, y_align: Clutter.ActorAlign.CENTER}));
            const actor = new St.Button({style_class: 'win11-quick-edit-button', child: box, can_focus: true, x_expand: true, accessible_name: label});
            actor.connect('clicked', () => callback(actor));
            return actor;
        };
        this._row = system.child;
        this.bar = new St.BoxLayout({x_expand: true, style_class: 'win11-quick-edit-bar'});
        this.done = button('Done', 'check-symbolic', () => this.leave());
        this.add = button('Add', 'add-symbolic', actor => this._showAdd(actor));
        this.bar.add_child(this.done);
        this.bar.add_child(this.add);
        // The usual row is hidden in place: the battery in it goes on changing,
        // and something off the stage cannot be restyled.
        this._holder = new St.Widget({layout_manager: new Clutter.BinLayout(), x_expand: true});
        system.set_child(null);
        this._row.hide();
        this._holder.add_child(this._row);
        this._holder.add_child(this.bar);
        system.set_child(this._holder);
        this._keepFocus();
    }

    leave() {
        this._endDrag();
        if (!this.editing)
            return;
        this.editing = false;
        this._menu.box.remove_style_class_name('win11-quick-editing');
        if (this._row) {
            this._holder.remove_child(this._row);
            this._system.set_child(null);
            this._system.set_child(this._row);
            this._row.show();
            this._row = null;
            this._holder.destroy();
            this._holder = this.bar = this.done = this.add = null;
            this._keepFocus();
        }
    }

    // The button that was pressed is gone, and without a focus Escape does nothing.
    _keepFocus() {
        if (this._menu.isOpen)
            this._menu.actor.grab_key_focus();
    }

    _showAdd(source) {
        const menu = new ContextMenu(this._host, source, {manager: this._host.subFlyouts});
        this.contextMenu = menu;
        const hidden = this._panel.unpinned();
        for (const item of hidden)
            menu.add(item.title, item.gicon ?? item.icon_name, () => this._panel.setPinned(item, true));
        if (!hidden.length)
            menu.addHeader('Everything is already shown');
        menu.addSeparator();
        menu.add('Reset to the usual tiles', 'edit-undo-symbolic', () => this._panel.reset());
        menu.popup();
    }

    // Sees every event of the panel first, so that in edit mode nothing switches.
    _onEvent(event) {
        const type = event.type();
        if (this._menu._activeMenu)
            return Clutter.EVENT_PROPAGATE;
        if (type === EventType.BUTTON_PRESS && event.get_button() === Clutter.BUTTON_SECONDARY) {
            const [x, y] = event.get_coords();
            if (!within(this._menu.box, x, y))
                return Clutter.EVENT_PROPAGATE;
            if (!this.editing) {
                this._host.tooltips.hide();
                this.showMenu(this._panel.itemAt(x, y));
            }
            return Clutter.EVENT_STOP;
        }
        if (type === EventType.KEY_PRESS)
            return this._onKey(event);
        if (!this.editing)
            return Clutter.EVENT_PROPAGATE;
        if (type === EventType.BUTTON_PRESS || type === EventType.TOUCH_BEGIN) {
            const [x, y] = event.get_coords(), item = this._panel.itemAt(x, y);
            if (item?._win11Kind !== 'tile')
                return Clutter.EVENT_PROPAGATE;
            this._endDrag();
            const [ix, iy] = item.get_transformed_position();
            this._drag = {item, x, y, dx: x - ix, dy: y - iy, clone: null};
            return Clutter.EVENT_STOP;
        }
        if (!this._drag)
            return Clutter.EVENT_PROPAGATE;
        if (type === EventType.MOTION || type === EventType.TOUCH_UPDATE) {
            this._moveTo(...event.get_coords());
            return Clutter.EVENT_STOP;
        }
        if (type === EventType.BUTTON_RELEASE || type === EventType.TOUCH_END || type === EventType.TOUCH_CANCEL) {
            const {item, clone} = this._drag, [x, y] = event.get_coords();
            this._endDrag();
            if (clone)
                this._panel.saveOrder();
            else if (item._win11Badge && within(item._win11Badge, x, y))
                this._panel.setPinned(item, false);
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    }

    // Arrow keys with Ctrl move the tile that has the focus, Delete unpins it.
    _onKey(event) {
        const key = event.get_key_symbol(), focus = global.stage.key_focus;
        const item = focus && this._panel.tiles().find(t => t.contains(focus));
        if ((key === Clutter.KEY_Menu || key === Clutter.KEY_F10 && event.get_state() & Clutter.ModifierType.SHIFT_MASK) && !this.editing) {
            this.showMenu(item ?? null);
            return Clutter.EVENT_STOP;
        }
        if (!this.editing)
            return Clutter.EVENT_PROPAGATE;
        if (!item)
            return Clutter.EVENT_PROPAGATE;
        const step = {[Clutter.KEY_Left]: -1, [Clutter.KEY_Right]: 1, [Clutter.KEY_Up]: -3, [Clutter.KEY_Down]: 3}[key];
        if (step && event.get_state() & Clutter.ModifierType.CONTROL_MASK) {
            const tiles = this._panel.tiles();
            this._panel.moveTile(item, Math.clamp(tiles.indexOf(item) + step, 0, tiles.length - 1));
            this._panel.saveOrder();
            return Clutter.EVENT_STOP;
        }
        if (key === Clutter.KEY_Delete) {
            this._panel.setPinned(item, false);
            return Clutter.EVENT_STOP;
        }
        return [Clutter.KEY_Return, Clutter.KEY_KP_Enter, Clutter.KEY_space].includes(key) ? Clutter.EVENT_STOP : Clutter.EVENT_PROPAGATE;
    }

    _moveTo(x, y) {
        const drag = this._drag, {item} = drag;
        if (!drag.clone) {
            if (Math.hypot(x - drag.x, y - drag.y) < 6 * scaleFactor())
                return;
            drag.clone = new Clutter.Clone({source: item, reactive: false});
            // A size of its own, or it is squeezed near the edge of the panel.
            drag.clone.set_size(item.width, item.height);
            this._menu.actor.add_child(drag.clone);
            item.opacity = 0;
            item.connectObject('destroy', () => this._endDrag(), this);
        }
        const [ax, ay] = this._menu.actor.get_transformed_position();
        drag.clone.set_position(x - drag.dx - ax, y - drag.dy - ay);
        // The place whose middle is nearest to the middle of what is dragged.
        const mx = x - drag.dx + item.width / 2, my = y - drag.dy + item.height / 2, tiles = this._panel.tiles();
        const far = tiles.map(t => centre(t)).map(([cx, cy]) => Math.hypot(cx - mx, cy - my));
        const at = far.indexOf(Math.min(...far));
        if (tiles[at] !== item)
            this._panel.moveTile(item, at);
    }

    _endDrag() {
        const drag = this._drag;
        this._drag = null;
        if (!drag?.clone)
            return;
        drag.item.disconnectObject(this);
        drag.clone.destroy();
        drag.item.opacity = 255;
    }

    destroy() {
        this.leave();
        delete this._menu.close;
        this._menu.actor.disconnectObject(this);
        this._menu.disconnectObject(this);
        this._indicator.disconnectObject(this);
    }
}
