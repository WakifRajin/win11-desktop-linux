// The right end of the bar: hidden icons, status icons, quick settings, clock
// and the show-desktop strip. Also the widget area at the far left.
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {BarButton} from './buttons.js';
import {Clock} from './clock.js';
import {Flyout, scaleFactor} from './flyout.js';
import {WhiteIcons} from './whiteIcons.js';
import {backend, VERTICAL} from './versions.js';

const STATUS = ['screenRecording', 'screenSharing', 'dwellClick', 'a11y', 'keyboard'];
const ICONS_PER_ROW = 5;
const NAMES = {
    'vitalsMenu': 'Vitals (sensors)',
    'clipboardIndicator': 'Clipboard history',
    'apps-menu': 'Apps menu',
    'places-menu': 'Places menu',
    'KiwiMenuButton': 'Kiwi Menu',
};

// GNOME's signs for a recording and a shared screen: a click on them ends it.
const SIGNS = {
    'screenRecording': {tip: 'Stop recording', icons: ['stop-symbolic']},
    'screenSharing': {tip: 'Your screen is being shared. Click to stop.', icons: ['screen-share-symbolic', 'stop-symbolic']},
};

export class Tray {
    constructor(host) {
        this._host = host;
        this._items = new Map();
        this._layoutId = 0;
        this._signs = new Map();
        this._whiteIcons = new WhiteIcons(host.theme);

        this.left = new St.BoxLayout({style_class: 'win11-widgets', y_expand: true});
        this.actor = new St.BoxLayout({style_class: 'win11-tray', y_expand: true});

        this._chevron = new BarButton('Show hidden icons');
        this._chevron.usual = this._chevron.narrowest = 32;
        this._chevronIcon = new St.Icon({gicon: host.icon('chevron-up-symbolic'), style_class: 'win11-small-icon'});
        this._chevronIcon.set_pivot_point(0.5, 0.5);
        this._chevron.setIcon(this._chevronIcon);
        this._chevron.connect('clicked', () => this._overflow.toggle());
        host.tooltips.attach(this._chevron, () => this._overflow.isOpen ? '' : 'Show hidden icons');
        this.actor.add_child(this._chevron);

        this._zones = {left: this.left};
        for (const zone of ['bar', 'status', 'quick', 'clock']) {
            this._zones[zone] = new St.BoxLayout({style_class: `win11-zone win11-zone-${zone}`, y_expand: true});
            this.actor.add_child(this._zones[zone]);
        }
        this._addLockKeys();

        this._desktop = new St.Button({
            style_class: 'win11-show-desktop', reactive: true, track_hover: true, can_focus: true,
            accessible_name: 'Show desktop', y_expand: true,
            child: new St.Widget({style_class: 'win11-show-desktop-line', y_align: Clutter.ActorAlign.CENTER}),
        });
        this._desktop.connect('clicked', () => host.desktop.toggle());
        this._desktop.pressFromFlyout = () => host.desktop.toggle();
        host.tooltips.attach(this._desktop, 'Show desktop');
        this.actor.add_child(this._desktop);

        this._overflow = new Flyout(host, this._chevron, {styleClass: 'win11-overflow'});
        // Holds the icons while they are out of sight; an indicator without a
        // parent would lose its styling and its place on the stage.
        this._store = new St.BoxLayout({...VERTICAL});
        this._overflow.box.add_child(this._store);
        this._overflow.connect('open-state-changed', (_m, open) => {
            this._chevronIcon.ease({rotation_angle_z: open ? 180 : 0, duration: 160,
                mode: Clutter.AnimationMode.EASE_OUT_QUAD});
            if (open)
                this._layoutOverflow();
        });

        host.settings.connectObject(
            'changed::tray-left', () => this._replaceAll(),
            'changed::tray-visible', () => this._replaceAll(), this);
    }

    // What menus point at when their own icon is not on screen.
    get anchor() {
        return this._chevron.mapped ? this._chevron : this._zones.clock;
    }

    // Among the hidden icons, and these are on screen.
    isHidden(indicator) {
        return this._overflow.isOpen && this._overflow.actor.contains(indicator);
    }

    // What the menu of a hidden icon points at: as wide as the icon and as high as the whole flyout, which would
    // otherwise cover the end of the menu.
    above(indicator) {
        if (!this._above) {
            this._above = new St.Widget({name: 'win11-above', reactive: false});
            Main.uiGroup.add_child(this._above);
        }
        const {box} = this._overflow, [x] = indicator.get_transformed_position(), [, y] = box.get_transformed_position();
        const [width] = indicator.get_transformed_size(), [, height] = box.get_transformed_size();
        this._above.set_position(Math.round(x), Math.round(y - box.translation_y));       // it may still be sliding in
        this._above.set_size(Math.round(width), Math.round(height));
        return this._above;
    }

    // -- placing indicators ---------------------------------------------------

    place(role, indicator, container) {
        this._items.set(role, {indicator, container});
        this._signature = null;
        this._zoneActor(this._zoneOf(role, indicator)).add_child(container);
        container.y_expand = true;
        if (role === 'dateMenu')
            this._clock ??= new Clock(this._host, indicator);
        if (role === 'quickSettings' && !this._quickTip) {
            this._quickTip = indicator;
            this._host.tooltips.attach(indicator, () => indicator.menu.isOpen ? '' : 'Network, sound, battery and quick settings');
        }
        if (SIGNS[role])
            this._dress(role, indicator);
        this._whiteIcons.watch(container);
        this.queueLayout();
    }

    // Small icons of our own on these: outside its top bar GNOME's are shown very large.
    _dress(role, indicator) {
        const {tip, icons} = SIGNS[role];
        if (this._signs.has(indicator))
            return;
        const theirs = (indicator._box?.get_children() ?? []).filter(c => c instanceof St.Icon);
        const before = theirs.map(icon => [icon, icon.gicon, icon.icon_name]);
        theirs.forEach((icon, i) => {
            const name = icons.at(i - theirs.length);
            if (!name)
                return;
            icon.gicon = this._host.icon(name);
            if (name === 'stop-symbolic')
                icon.add_style_class_name('win11-stop');
        });
        this._host.tooltips.attach(indicator, tip);
        this._signs.set(indicator, before);
        indicator.connectObject('destroy', () => this._signs.delete(indicator), this);
    }

    _undress() {
        for (const [indicator, icons] of this._signs) {
            indicator.disconnectObject(this);
            this._host.tooltips.detach(indicator);
            for (const [icon, gicon, name] of icons) {
                icon.remove_style_class_name('win11-stop');
                if (name)
                    icon.icon_name = name;
                else
                    icon.gicon = gicon;
            }
        }
        this._signs.clear();
    }

    remove(role, container) {
        // The app may have a new icon under the same name by now.
        if (this._items.get(role)?.container === container)
            this._items.delete(role);
        this._signature = null;
        this.queueLayout();
    }

    _zoneActor(zone) {
        return this._zones[zone] ?? this._store;
    }

    _zoneOf(role, indicator) {
        if (role === 'dateMenu')
            return 'clock';
        if (role === 'quickSettings')
            return 'quick';
        if (STATUS.includes(role))
            return 'status';
        const {settings} = this._host;
        const key = keyOf(role, indicator);
        if (settings.get_strv('tray-visible').includes(key))
            return 'bar';
        if (settings.get_strv('tray-left').includes(key))
            return 'left';
        return 'overflow';
    }

    _replaceAll() {
        this._overflow.close();
        for (const [role, {indicator, container}] of this._items) {
            const target = this._zoneActor(this._zoneOf(role, indicator));
            const parent = container.get_parent();
            if (parent === target || (target === this._store && this._store.contains(container)))
                continue;
            parent?.remove_child(container);
            target.add_child(container);
        }
        this.queueLayout();
    }

    queueLayout() {
        if (this._layoutId)
            return;
        this._layoutId = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
            this._layoutId = 0;
            this._layout();
            return GLib.SOURCE_REMOVE;
        });
    }

    _hidden() {
        return [...this._items.values()].filter(({indicator, container}) =>
            this._store.contains(container) && container.visible && indicator.visible);
    }

    _layout() {
        const hidden = this._hidden();
        this._chevron.visible = hidden.length > 0;
        if (hidden.length === 0)
            this._overflow.close();
        else if (this._overflow.isOpen)
            this._layoutOverflow();
        this._remember();
    }

    // Icons in rows of five, anything wider on a line of its own below them.
    _layoutOverflow() {
        const limit = 56 * scaleFactor();
        const icons = [], wide = [];
        for (const {container} of this._hidden())
            (container.get_preferred_width(-1)[1] <= limit ? icons : wide).push(container);
        const plan = [];
        for (let i = 0; i < icons.length; i += ICONS_PER_ROW)
            plan.push(icons.slice(i, i + ICONS_PER_ROW));
        wide.forEach(c => plan.push([c]));

        // Moving an icon closes its menu, so leave everything alone if nothing changed.
        const signature = plan.map(row => row.map(c => this._idOf(c)).join('+')).join('/');
        if (signature === this._signature)
            return;
        this._signature = signature;

        const rows = this._store.get_children().filter(c => c._win11Row);
        for (const row of plan) {
            const actor = new St.BoxLayout({style_class: 'win11-overflow-row'});
            actor._win11Row = true;
            for (const container of row) {
                container.get_parent()?.remove_child(container);
                container.x_expand = row.length === 1 && wide.includes(container);
                actor.add_child(container);
            }
            this._store.add_child(actor);
        }
        for (const row of rows) {
            row.get_children().forEach(c => {
                row.remove_child(c);
                this._store.add_child(c);
            });
            row.destroy();
        }
    }

    _idOf(container) {
        for (const [role, item] of this._items) {
            if (item.container === container)
                return role;
        }
        return '';
    }

    // Lets the settings window list the icons by name.
    _remember() {
        const {settings} = this._host;
        const known = settings.get_value('tray-known').deepUnpack();
        let changed = false;
        for (const [role, {indicator}] of this._items) {
            if (role === 'dateMenu' || role === 'quickSettings' || STATUS.includes(role))
                continue;
            const key = keyOf(role, indicator);
            const name = NAMES[role] ?? nameOf(role, indicator);
            if (known[key] !== name) {
                known[key] = name;
                changed = true;
            }
        }
        if (changed)
            settings.set_value('tray-known', new GLib.Variant('a{ss}', known));
    }

    // A menu opened from a hidden icon: once it closes and the pointer is
    // elsewhere, the flyout it came from goes too.
    onMenuToggled(indicator, open) {
        if (open || !this.isHidden(indicator))
            return;
        const [x, y] = global.get_pointer();
        const [ok, lx, ly] = this._overflow.box.transform_stage_point(x, y);
        const inside = ok && lx >= 0 && ly >= 0 &&
            lx <= this._overflow.box.width && ly <= this._overflow.box.height;
        if (!inside)
            this._overflow.close();
    }

    // -- caps lock and num lock -------------------------------------------------

    _addLockKeys() {
        const caps = new St.Icon({gicon: this._host.icon('caps-lock-symbolic'), style_class: 'system-status-icon', reactive: true, track_hover: true});
        const num = new St.Icon({gicon: this._host.icon('num-lock-symbolic'), style_class: 'system-status-icon', reactive: true, track_hover: true});
        this._host.tooltips.attach(caps, 'Caps Lock is on');
        this._host.tooltips.attach(num, 'Num Lock is on');
        this._zones.status.add_child(caps);
        this._zones.status.add_child(num);
        this._keymap = backend().get_default_seat().get_keymap();
        const update = () => {
            caps.visible = this._keymap.get_caps_lock_state();
            num.visible = this._keymap.get_num_lock_state();
        };
        this._keymap.connectObject('state-changed', update, this);
        update();
    }

    closeOverflow() {
        this._overflow.close();
    }

    // Before the indicators go back to the top bar.
    release() {
        if (this._quickTip)
            this._host.tooltips.detach(this._quickTip);
        this._quickTip = null;
        this._undress();
        this._clock?.destroy();
        this._clock = null;
        this._overflow.close(0);
        for (const {container} of this._items.values()) {
            container.x_expand = false;
            container.y_expand = false;
        }
    }

    destroy() {
        if (this._layoutId)
            GLib.source_remove(this._layoutId);
        this._layoutId = 0;
        this._whiteIcons.destroy();
        this._keymap.disconnectObject(this);
        this._host.settings.disconnectObject(this);
        this._overflow.destroy();
        this._above?.destroy();
        this.left.destroy();
        this.actor.destroy();
    }
}

// Tray icons of apps get a new role at every login, so go by the app's own id.
function keyOf(role, indicator) {
    if (!role.startsWith('appindicator-'))
        return role;
    const id = indicator._indicator?.id ?? role.replace(/^appindicator-(legacy:)?/, '').replace(/^:[\d.]+@/, '').split(':')[0];
    return `app:${id}`;
}

function nameOf(role, indicator) {
    const name = indicator._indicator?.title || indicator.accessible_name;
    if (name)
        return name;
    const bare = keyOf(role, indicator).replace(/^app:/, '').replace(/@.*/, '').replace(/[-_]+/g, ' ');
    return bare.charAt(0).toUpperCase() + bare.slice(1);
}

// Show desktop, for the strip and for Super+D: a second use brings the same
// windows back.
export class ShowDesktop {
    constructor(host) {
        this._hidden = [];
        Main.wm.setCustomKeybindingHandler('show-desktop', 1 /* Shell.ActionMode.NORMAL */, (...args) => {
            const binding = args.at(-1);        // since 48 the event comes before it
            // Ubuntu has Ctrl+Super+D here as well, which makes a new desktop in Windows.
            const both = Clutter.ModifierType.CONTROL_MASK | Clutter.ModifierType.MOD4_MASK;
            if ((binding.get_mask() & both) === both && host.settings.get_boolean('task-view'))
                host.switching?.taskView.addDesktop(true);
            else
                this.toggle();
        });
        global.display.connectObject('window-created', () => (this._hidden = []), this);
    }

    _open() {
        const workspace = global.workspace_manager.get_active_workspace();
        return global.display.sort_windows_by_stacking(
            workspace.list_windows().filter(w => !w.minimized && w.can_minimize() &&
                !w.is_skip_taskbar() && w.get_window_type() !== Meta.WindowType.DESKTOP));
    }

    minimize() {
        const open = this._open();
        this._hidden = [...this._hidden.filter(w => w.get_compositor_private() && w.minimized), ...open];
        open.forEach(w => w.minimize());
    }

    toggle() {
        Main.overview.hide();
        const open = this._open();
        if (open.length > 0) {
            this._hidden = open;
            open.forEach(w => w.minimize());
        } else {
            this.restore();
        }
    }

    restore() {
        const back = this._hidden.filter(w => w.get_compositor_private() && w.minimized);
        this._hidden = [];
        back.forEach(w => w.unminimize());
        back.at(-1)?.activate(global.get_current_time());
    }

    destroy() {
        global.display.disconnectObject(this);
        Meta.keybindings_set_custom_handler('show-desktop', null);
    }
}
