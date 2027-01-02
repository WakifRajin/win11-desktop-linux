// Lays the shell's own quick settings out like Windows 11: three columns of
// icon tiles with their names below, sliders, and a footer with the battery.
// The switches stay GNOME's; all of it is undone in destroy().
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import St from 'gi://St';
import GLib from 'gi://GLib';

import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {attempt, scaleFactor} from './flyout.js';
import {BatteryIcon} from './battery.js';
import {createExtraTiles} from './extraTiles.js';
import {settingsApp} from './menus.js';
import {QuickEdit} from './quickEdit.js';
import {Redraw} from './redraw.js';
import {VERTICAL} from './versions.js';
import {glide} from './glide.js';
import {WifiList} from './wifi.js';

import {ensureActorVisibleInScrollView} from 'resource:///org/gnome/shell/misc/animationUtils.js';

const WIDTH = 360, PADDING = 24, COLUMNS = 3, COLUMN_GAP = 12, ROW_GAP = 14, SLIDER_GAP = 4;

// The shell does not export its layout, whose type items are added with, so
// this one is derived from the layout in use, once.
let Layout = null;
function layoutClass(original) {
    Layout ??= GObject.registerClass({GTypeName: 'Win11QuickLayout'},
        class Win11QuickLayout extends original.constructor {
            // [[children, x step or null for full width, gap above], ...]
            _lines(container) {
                const lines = [];
                let tiles = null;
                for (const child of container) {
                    if (!child.visible || child === this._overlay)
                        continue;
                    const kind = child._win11Kind ?? 'wide';
                    if (kind === 'tile') {
                        if (!tiles || tiles.children.length === COLUMNS)
                            lines.push(tiles = {kind, children: []});
                        tiles.children.push(child);
                    } else {
                        tiles = null;
                        lines.push({kind, children: [child]});
                    }
                }
                const scale = scaleFactor(), inner = (WIDTH - 2 * PADDING) * scale;
                const tile = Math.floor((inner - (COLUMNS - 1) * COLUMN_GAP * scale) / COLUMNS);
                let y = PADDING * scale;
                lines.forEach((line, i) => {
                    const footer = line.kind === 'footer', before = lines[i - 1]?.kind;
                    line.width = footer ? WIDTH * scale : line.kind === 'tile' ? tile : inner;
                    line.x = footer ? 0 : PADDING * scale;
                    if (before)
                        y += (footer ? 16 : line.kind === 'slider' && before === 'slider' ? SLIDER_GAP : ROW_GAP) * scale;
                    line.y = y;
                    line.height = Math.max(...line.children.map(c => c.get_preferred_height(line.width)[1]));
                    y += line.height;
                });
                this.linesHeight = lines.at(-1)?.kind === 'footer' ? y : y + PADDING * scale;
                return lines;
            }

            vfunc_get_preferred_width() {
                return [WIDTH * scaleFactor(), WIDTH * scaleFactor()];
            }

            // An open page covers the panel instead of pushing the rows apart.
            vfunc_get_preferred_height(container) {
                this._lines(container);
                const height = Math.max(this.linesHeight, this._overlay.get_preferred_height(-1)[1]);
                return [height, height];
            }

            vfunc_allocate(container, box) {
                this._overlay.allocate_available_size(0, 0, box.get_width(), box.get_height());
                const rtl = container.text_direction === Clutter.TextDirection.RTL;
                const childBox = new Clutter.ActorBox();
                for (const line of this._lines(container)) {
                    line.children.forEach((child, i) => {
                        const x = line.x + i * (line.width + COLUMN_GAP * scaleFactor());
                        childBox.set_origin(rtl ? box.x2 - x - line.width : box.x1 + x, box.y1 + line.y);
                        childBox.set_size(line.width, line.height);
                        child.allocate(childBox);
                    });
                }
            }
        });
    return Layout;
}

const SETTINGS_LINKS = {'All Networks': 'More Wi-Fi settings', 'Bluetooth Settings': 'More Bluetooth settings', 'VPN Settings': 'More VPN settings'};

// The sound when the volume slider is let go. GNOME's own is silent while anything plays and when alert sounds are off;
// in Windows it is there to hear how loud it is now, always. The volume keys stay silent.
class Feedback {
    constructor() {
        this._player = ['pw-play', 'paplay'].map(p => GLib.find_program_in_path(p)).find(Boolean);
        this._file = ['freedesktop', 'Yaru'].map(t => `/usr/share/sounds/${t}/stereo/audio-volume-change.oga`)
            .find(f => GLib.file_test(f, GLib.FileTest.EXISTS));
    }

    get able() {
        return !!(this._player && this._file);
    }

    play() {
        this.stop();
        attempt(() => (this._sound = Gio.Subprocess.new([this._player, this._file], Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)));
    }

    stop() {
        this._sound?.force_exit();
        this._sound = null;
    }
}

// The handle of a slider, a ring and a dot in it.
function drawMiddle(slider) {
    const node = slider.get_theme_node(), radius = node.get_length('-slider-handle-radius');
    const [width, height] = slider.get_surface_size(), part = slider.value / (slider.maximum_value || 1);
    const x = Math.ceil(radius) + (width - 2 * Math.ceil(radius)) * part;
    const cr = slider.get_context();
    for (const [colour, size] of [['-slider-handle-border-color', radius], ['-barlevel-active-background-color', radius * 0.6]]) {
        cr.setSourceColor(node.get_color(colour));
        cr.arc(slider.text_direction === Clutter.TextDirection.RTL ? width - x : x, height / 2, size, 0, 2 * Math.PI);
        cr.fill();
    }
    cr.$dispose();
}

export class QuickPanel {
    constructor(host, indicator) {
        this._host = host;
        this._indicator = indicator;
        this._menu = indicator.menu;
        this._grid = this._menu._grid;
        this._items = new Map();        // item: function that undoes its changes
        this._order = this._grid.get_children();
        this._syncId = 0;
        this._redraw = new Redraw(host);
        this._redraw.watch(indicator._indicators ?? indicator);

        const old = this._oldLayout = this._grid.layout_manager;
        this._placeholder = old._overlay;
        this._spans = new Map(this._rows().map(i => [i, old.get_child_meta(this._grid, i).columnSpan]));
        this._setLayout(new (layoutClass(old))(this._placeholder, {nColumns: COLUMNS}));
        this._detached = new Set();     // unpinned tiles, out of the panel
        this._extra = [];
        attempt(() => {
            this._extra = createExtraTiles(host);
            this._extra.forEach(({item}) => this._menu.addItem(item));
        });

        // Pages replace the panel, so nothing is left to dim.
        this._menu._setDimmed = () => {};
        this._menu.box.add_style_class_name('win11-quick');
        this._grid.connectObject(
            'child-added', (_g, child) => {
                if (this._sorting)
                    return;
                const at = this._grid.get_children().indexOf(child);
                this._order.splice(at, 0, child);
                this._queueSync();
            },
            'child-removed', (_g, child) => {
                if (this._sorting)
                    return;
                this._order = this._order.filter(c => c !== child);
                this._items.delete(child);
                this._spans.delete(child);
            },
            'destroy', () => {
                this._gone = true;
                this._items.clear();
            }, this);
        // Opened with the mouse, nothing has the focus yet: the first key gives it.
        this._menu.actor.connectObject('key-press-event', (actor, event) => {
            const key = event.get_key_symbol(), {DirectionType} = St;
            const direction = {
                [Clutter.KEY_Tab]: DirectionType.TAB_FORWARD, [Clutter.KEY_ISO_Left_Tab]: DirectionType.TAB_BACKWARD,
                [Clutter.KEY_Down]: DirectionType.TAB_FORWARD, [Clutter.KEY_Right]: DirectionType.TAB_FORWARD,
                [Clutter.KEY_Up]: DirectionType.TAB_BACKWARD, [Clutter.KEY_Left]: DirectionType.TAB_BACKWARD,
            }[key];
            if (direction === undefined || global.stage.key_focus !== actor)
                return Clutter.EVENT_PROPAGATE;
            this._grid.navigate_focus(null, direction, false);
            return Clutter.EVENT_STOP;
        }, this);
        this._edit = new QuickEdit(this);
        host.settings.connectObject('changed::quick-order', () => this._sync(), 'changed::quick-unpinned', () => this._sync(), this);
        this._sync();
    }

    get edit() {
        return this._edit;
    }

    // -- which tiles, and in what order -----------------------------------------

    _idOf(item) {
        const {_win11Id} = item;
        if (_win11Id)
            return _win11Id;
        const name = Object.keys(this._indicator).find(n => this._indicator[n]?.quickSettingsItems?.includes(item));
        if (name)
            return this._indicator[name].quickSettingsItems.length > 1 ? `${name.slice(1)}:${item.constructor.name}` : name.slice(1);
        return `${item.constructor.name}:${item.title}`;
    }

    // As they are shown, without those the shell itself hides.
    tiles() {
        return this._rows().filter(i => i._win11Kind === 'tile' && i.visible);
    }

    unpinned() {
        return [...this._detached].filter(i => i.visible);
    }

    itemAt(x, y) {
        return this._rows().filter(i => i.visible).find(i => {
            const [ix, iy] = i.get_transformed_position(), [w, h] = i.get_transformed_size();
            return x >= ix && x < ix + w && y >= iy && y < iy + h;
        }) ?? null;
    }

    setPinned(item, pinned) {
        const {settings} = this._host, id = this._idOf(item);
        const list = settings.get_strv('quick-unpinned').filter(i => i !== id);
        settings.set_strv('quick-unpinned', pinned ? list : [...list, id]);
    }

    reset() {
        ['quick-order', 'quick-unpinned'].forEach(key => this._host.settings.reset(key));
    }

    saveOrder() {
        const {settings} = this._host;
        const shown = this._rows().filter(i => i._win11Kind === 'tile').map(i => this._idOf(i));
        // Unpinned or missing ones keep their place for when they come back.
        const order = settings.get_strv('quick-order').filter(id => !shown.includes(id));
        settings.set_strv('quick-order', [...shown, ...order]);
    }

    // The others slide aside.
    moveTile(item, to) {
        const tiles = this.tiles(), from = tiles.indexOf(item);
        if (from < 0 || from === to)
            return;
        const spots = tiles.map(t => [t.x, t.y]);
        const seen = new Map(tiles.map((t, i) => [t, [spots[i][0] + t.translation_x, spots[i][1] + t.translation_y]]));
        const order = tiles.filter(t => t !== item);
        order.splice(to, 0, item);
        const shown = new Set(tiles), next = order[Symbol.iterator]();
        this._arrange([this._placeholder, ...this._rows().map(r => shown.has(r) ? next.next().value : r)]);
        order.forEach((t, i) => {
            t.remove_all_transitions();
            t.set({translation_x: seen.get(t)[0] - spots[i][0], translation_y: seen.get(t)[1] - spots[i][1]});
            t.ease({translation_x: 0, translation_y: 0, duration: 180, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
        });
    }

    _rows() {
        return this._grid.get_children().filter(c => c !== this._placeholder);
    }

    _setLayout(layout) {
        this._grid.layout_manager = layout;
        for (const [item, span] of this._spans) {
            if (item.get_parent() === this._grid)
                layout.child_set_property(this._grid, item, 'column-span', span);
        }
    }

    _queueSync() {
        this._syncId ||= GLib.idle_add(GLib.PRIORITY_HIGH_IDLE, () => {
            this._syncId = 0;
            this._sync();
            return GLib.SOURCE_REMOVE;
        });
    }

    _sync() {
        const layout = this._grid.layout_manager;
        for (const item of this._rows()) {
            if (this._items.has(item))
                continue;
            if (!this._spans.has(item))
                this._spans.set(item, layout.get_child_meta(this._grid, item).columnSpan);
            const undo = [];
            this._items.set(item, undo);
            this._adopt(item, undo);
        }
        // An unpinned tile leaves the panel, so the shell can go on showing and
        // hiding it without us having to remember which.
        const unpinned = this._host.settings.get_strv('quick-unpinned');
        this._sorting = true;
        for (const item of [...this._items.keys()].filter(i => i._win11Kind === 'tile')) {
            const out = unpinned.includes(this._idOf(item));
            if (out && !this._detached.has(item)) {
                this._detached.add(item);
                item.menu?.close();
                this._grid.remove_child(item);
            } else if (!out && this._detached.delete(item)) {
                this._grid.add_child(item);
            }
        }
        this._sorting = false;
        // Really in this order, so that Tab moves through them as they are seen.
        const rank = this._ranks();
        const sorted = this._rows().map((item, i) => [item, rank(item), i])
            .sort((a, b) => a[1] - b[1] || a[2] - b[2]).map(([item]) => item);
        this._arrange([this._placeholder, ...sorted]);
    }

    _arrange(children) {
        this._sorting = true;
        children.forEach((child, i) => this._grid.set_child_at_index(child, i));
        this._sorting = false;
    }

    _ranks() {
        const of = name => this._indicator[name]?.quickSettingsItems ?? [];
        const tiles = ['_network', '_bluetooth', '_rfkill', '_powerProfiles', '_nightLight', '_darkMode'].flatMap(of);
        this._extra.forEach(({item}) => tiles.push(item));
        const order = this._host.settings.get_strv('quick-order');
        const sliders = ['_brightness', '_volumeOutput', '_volumeInput'].flatMap(of);
        return item => {
            const kind = item._win11Kind;
            const list = kind === 'tile' ? tiles : sliders;
            let at = list.indexOf(item);
            if (kind === 'tile' && order.length) {
                const chosen = order.indexOf(this._idOf(item));
                at = chosen < 0 ? 60 + (at < 0 ? 38 : Math.min(at, 38)) : Math.min(chosen, 59);
            }
            return ['tile', 'slider', 'wide', 'footer'].indexOf(kind) * 100 + (at < 0 ? 99 : at);
        };
    }

    // -- the pieces -------------------------------------------------------------

    _adopt(item, undo) {
        const system = this._indicator._system?.quickSettingsItems ?? [];
        const kind = system.includes(item) ? 'footer'
            : item.slider ? 'slider'
                : this._spans.get(item) > 1 || !item._box || !(item._title || item._menuButton) ? 'wide' : 'tile';
        item._win11Kind = kind;
        item.connectObject('destroy', () => {
            this._detached.delete(item);
            this._items.delete(item);
            this._spans.delete(item);
            this._order = this._order.filter(c => c !== item);
        }, this._detached);
        undo.push(() => item.disconnectObject(this._detached));
        undo.push(() => delete item._win11Kind);
        this._addClass(item, `win11-quick-${kind}`, undo);
        if (kind === 'tile')
            this._makeTile(item, undo);
        else if (kind === 'footer')
            this._makeFooter(item, undo);
        else if (kind === 'slider')
            this._makeSlider(item, undo);
        if (item.menu) {
            this._makePage(item, undo);
            if (item.menu._header && item.constructor.name === 'NMWirelessToggle') {
                attempt(() => {
                    const list = new WifiList(this._host, item);
                    undo.push(() => list.destroy());
                });
            }
            this._redraw.watch(item.menu.actor);
        }
        this._redraw.watch(item);
    }

    _addClass(actor, name, undo) {
        actor.add_style_class_name(name);
        undo.push(() => actor.remove_style_class_name(name));
    }

    _set(actor, values, undo) {
        const before = Object.fromEntries(Object.keys(values).map(key => [key, actor[key]]));
        actor.set(values);
        undo.push(() => actor.set(before));
    }

    _makeTile(item, undo) {
        const {CENTER} = Clutter.ActorAlign;
        const inner = item._box, toggle = item._title ? item : inner.get_first_child();
        this._set(toggle._title.get_parent(), {visible: false}, undo);
        this._set(toggle._icon, {x_expand: true, x_align: CENTER}, undo);

        // Its name since GNOME 47.
        if (item._menuButton && !item._menuButton.has_style_class_name('quick-toggle-arrow'))
            this._addClass(item._menuButton, 'quick-toggle-arrow', undo);
        // GNOME brightens the arrow's half; in Windows both halves look the same.
        item._menuButton?.get_effects().forEach(e => this._set(e, {enabled: false}, undo));

        const label = new St.Label({style_class: 'win11-quick-label', x_align: CENTER});
        label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        // As in Windows, the network's own name rather than "Wi-Fi".
        const update = () => {
            label.text = item.subtitle || item.title || '';
        };
        item.connectObject('notify::title', update, 'notify::subtitle', update, this);
        update();

        item.set_child(null);
        this._set(inner, {x_expand: true, y_expand: true}, undo);
        const face = new St.Widget({style_class: 'win11-quick-face', layout_manager: new Clutter.BinLayout(), x_expand: true});
        face.add_child(inner);
        const badge = item._win11Badge = new St.Bin({
            style_class: 'win11-quick-badge', x_expand: true, y_expand: true,
            x_align: Clutter.ActorAlign.END, y_align: Clutter.ActorAlign.START,
            child: new St.Icon({gicon: this._host.icon('unpin-symbolic'), icon_size: 12}),
        });
        face.add_child(badge);
        const column = new St.BoxLayout({
            ...VERTICAL, x_expand: true, y_expand: true, y_align: Clutter.ActorAlign.START, style_class: 'win11-quick-column',
        });
        column.add_child(face);
        column.add_child(label);
        item.set_child(column);
        this._host.tooltips.attach(item, () => item.subtitle ? `${item.title}: ${item.subtitle}` : '');
        undo.push(() => {
            item.disconnectObject(this);
            this._host.tooltips.detach(item);
            delete item._win11Badge;
            face.remove_child(inner);
            item.remove_all_transitions();
            item.set({translation_x: 0, translation_y: 0, opacity: 255});
            item.set_child(inner);
            column.destroy();
        });
    }

    // Battery on the left, buttons on the right. Lock and power are in Start.
    _makeFooter(item, undo) {
        const row = item.child, before = row.get_children();
        this._drawBattery(item, undo);
        const named = icon => before.find(c => c.icon_name === icon);
        const hidden = [named('system-lock-screen-symbolic'), named('system-shutdown-symbolic')].filter(Boolean);
        hidden.forEach(c => row.remove_child(c));
        if (item._desktopSpacer?.get_parent() === row)
            row.set_child_at_index(item._desktopSpacer, 0);
        const settings = row.get_children().find(c => c._settingsApp);
        if (settings) {
            this._set(settings.child, {gicon: this._host.icon('settings-symbolic')}, undo);
            const theirs = settings._settingsApp;
            settings._settingsApp = settingsApp() ?? theirs;
            undo.push(() => (settings._settingsApp = theirs));
        }
        const pencil = new St.Button({
            style_class: 'icon-button win11-quick-pencil', can_focus: true, accessible_name: 'Edit quick settings',
            child: new St.Icon({gicon: this._host.icon('edit-symbolic')}),
        });
        pencil.connect('clicked', () => this._edit.enter());
        const camera = row.get_children().findIndex(c => c instanceof St.Button && c !== item._powerToggle);
        row.insert_child_at_index(pencil, Math.max(camera, 0));
        undo.push(() => pencil.destroy());
        const buttons = row.get_children().filter(c => c instanceof St.Button && c !== item._powerToggle);
        buttons.forEach(b => this._host.tooltips.attach(b, () => b.accessible_name ?? ''));
        undo.push(() => {
            buttons.forEach(b => this._host.tooltips.detach(b));
            hidden.forEach(c => row.add_child(c));
            before.forEach((c, i) => row.set_child_at_index(c, i));
        });
    }

    // Here and on the taskbar. Without a battery GNOME shows a power sign there.
    _drawBattery(item, undo) {
        const toggle = item._powerToggle, system = this._indicator._system, sign = system?._indicator;
        if (!toggle?._icon || !sign)
            return;
        const saver = this._indicator._powerProfiles?.quickSettingsItems[0];
        const inPanel = new BatteryIcon(this._host, toggle, saver), onBar = new BatteryIcon(this._host, toggle, saver);
        this._set(toggle._icon, {visible: false}, undo);
        toggle._box.insert_child_at_index(inPanel, 0);
        system.insert_child_above(onBar, sign);
        const update = () => {
            onBar.visible = toggle.visible;
            sign.visible = !toggle.visible;
        };
        toggle.connectObject('notify::visible', update, this);
        update();
        this.battery = [inPanel, onBar];
        undo.push(() => {
            toggle.disconnectObject(this);
            sign.visible = true;
            inPanel.destroy();
            onBar.destroy();
        });
    }

    // The value above the handle while it is dragged.
    _makeSlider(item, undo) {
        const {slider} = item, {tooltips} = this._host;
        if (item._notifyVolumeChange && this._indicator._volumeOutput?.quickSettingsItems.includes(item)) {
            const feedback = this.feedback = new Feedback();
            if (feedback.able)
                item._notifyVolumeChange = () => feedback.play();
            undo.push(() => {
                delete item._notifyVolumeChange;
                feedback.stop();
            });
        }
        const middle = slider.connect_after('repaint', () => drawMiddle(slider));
        slider.queue_repaint();
        undo.push(() => {
            slider.disconnect(middle);
            slider.queue_repaint();
        });
        const show = () => {
            if (this._dragged === slider)
                tooltips.showValue(slider, `${Math.round(100 * slider.value / (slider.maximum_value || 1))}`, slider.value / (slider.maximum_value || 1));
        };
        const stop = () => {
            if (this._dragged === slider)
                tooltips.hide();
            this._dragged = null;
        };
        slider.connectObject(
            'drag-begin', () => {
                this._dragged = slider;
                show();
            },
            'notify::value', show, 'drag-end', stop, 'notify::mapped', stop, this);
        undo.push(() => {
            stop();
            slider.disconnectObject(this);
        });
    }

    // What an arrow opens takes the whole panel, with a way back at the top.
    _makePage(item, undo) {
        const {menu} = item, {actor, box} = menu;
        this._addClass(actor, 'win11-quick-page', undo);
        actor.get_constraints().forEach(c => this._set(c, {enabled: false}, undo));
        this._set(actor, {clip_to_allocation: true}, undo);     // it slides, and must not leave the panel
        if (menu._header) {
            const back = new St.Button({
                style_class: 'icon-button win11-quick-back', can_focus: true, accessible_name: 'Back',
                y_align: Clutter.ActorAlign.CENTER, child: new St.Icon({icon_name: 'go-previous-symbolic'}),
            });
            back.connect('clicked', () => menu.close());
            this._set(menu._headerIcon, {visible: false}, undo);
            menu._header.layout_manager.attach(back, 0, 0, 1, 2);
            undo.push(() => back.destroy());
            this._addSwitch(item, undo);
        }
        // Windows' words for the links to the settings. In other languages GNOME's own stay.
        for (const link of menu._getMenuItems?.() ?? []) {
            const words = link.label && SETTINGS_LINKS[link.label.text];
            if (words)
                this._set(link.label, {text: words}, undo);
        }
        // A page is as high as the panel, so that nothing jumps when it comes and goes. The title stays at the top and
        // the link to the settings at the bottom; what is between them scrolls.
        const items = box.get_children(), last = items.findLastIndex(c => c._delegate instanceof PopupMenu.PopupSeparatorMenuItem);
        const first = items.indexOf(menu._header) + 1, middle = items.slice(first, last > 0 ? last : undefined);
        const inside = new St.BoxLayout({...VERTICAL, x_expand: true, style_class: 'win11-quick-inside'});
        // GNOME does not redraw the padding of what scrolls, so it is in a box without any.
        const child = new St.BoxLayout({...VERTICAL, x_expand: true});
        child.add_child(inside);
        items.filter(c => !middle.includes(c)).forEach(c => this._addClass(c, 'win11-quick-still', undo));
        const scroll = menu._win11Page = glide(new St.ScrollView({hscrollbar_policy: St.PolicyType.NEVER, overlay_scrollbars: true,
            x_expand: true, y_expand: true, child}));
        middle.forEach(c => {
            box.remove_child(c);
            inside.add_child(c);
        });
        box.insert_child_at_index(scroll, first);
        menu._getMenuItems = () => box.get_children().flatMap(c => c === scroll ? inside.get_children() : [c]).map(c => c._delegate)
            .filter(d => d instanceof PopupMenu.PopupBaseMenuItem || d instanceof PopupMenu.PopupMenuSection);
        // What the keyboard goes to is scrolled to. The pointer takes the focus along as well, and must not.
        global.stage.connectObject('notify::key-focus', () => {
            const focus = global.stage.key_focus;
            if (focus && scroll.mapped && inside.contains(focus) && Clutter.get_current_event()?.type() === Clutter.EventType.KEY_PRESS)
                ensureActorVisibleInScrollView(scroll, focus);
        }, scroll);
        undo.push(() => {
            delete menu._getMenuItems;
            delete menu._win11Page;
            inside.get_children().forEach((c, i) => {
                inside.remove_child(c);
                box.insert_child_at_index(c, first + i);
            });
            scroll.destroy();
        });
        // After GNOME's own part. Its signal comes before that since 51, which then sets a height of its own.
        for (const name of ['open', 'close']) {
            menu[name] = (...args) => {
                const was = menu.isOpen, said = Object.getPrototypeOf(menu)[name].apply(menu, args);
                if (menu.isOpen !== was)
                    this._turnPage(menu, menu.isOpen);
                return said;
            };
        }
        undo.push(() => {
            delete menu.open;
            delete menu.close;
            box.remove_all_transitions();
            box.set({translation_x: 0, opacity: 255});
            actor.remove_all_transitions();
            actor.height = -1;
            if (!menu.isOpen)
                actor.hide();
        });
    }

    // Wi-Fi and Bluetooth can be switched from their pages too.
    _addSwitch(item, undo) {
        if (!item._win11Switch && !['_network', '_bluetooth'].some(n => this._indicator[n]?.quickSettingsItems.includes(item)))
            return;
        const button = new St.Button({
            style_class: 'win11-quick-switch', can_focus: true, y_align: Clutter.ActorAlign.CENTER,
            child: new PopupMenu.Switch(item.checked), accessible_name: item.title ?? '',
        });
        button.child.reactive = false;      // since 48 it can be dragged, and would keep the click
        // It follows the real state rather than the click, which can fail.
        item.connectObject('notify::checked', () => (button.child.state = item.checked), this);
        button.connect('clicked', () => item._win11Switch ? item._win11Switch() : item.emit('clicked', Clutter.BUTTON_PRIMARY));
        item.menu._header.layout_manager.attach(button, 9, 0, 1, 2);
        undo.push(() => button.destroy());
    }

    _turnPage(menu, open) {
        const {actor, box} = menu, scale = scaleFactor(), mode = Clutter.AnimationMode.EASE_OUT_CUBIC;
        this._grid.remove_all_transitions();
        // One after the other: with both half there the words would lie over each other.
        this._grid.ease({opacity: open ? 0 : 255, duration: open ? 70 : 170, delay: open ? 0 : 60, mode});
        if (open) {
            // The shell measures this while the panel is still sliding in.
            const {bin} = this._menu._boxPointer, panel = this._menu.box;
            const above = [this._grid, panel, bin].reduce((y, a) => y + a.get_allocation_box().y1, 0);
            this._menu._overlay.get_constraints().find(c => c.coordinate === Clutter.BindCoordinate.Y)?.set_offset(above);
            actor.remove_all_transitions();
            box.remove_all_transitions();
            // The switches underneath are out of sight, and must be out of reach.
            actor.set({height: this._grid.layout_manager.linesHeight || this._grid.height});
            menu._win11Page.vadjustment.value = 0;
            box.set({opacity: 0, translation_x: 40 * scale});
            box.ease({opacity: 255, translation_x: 0, duration: 200, delay: 40, mode});
        } else if (actor.visible) {
            actor.remove_all_transitions();
            box.remove_all_transitions();
            box.ease({
                opacity: 0, translation_x: 40 * scale, duration: 90, mode,
                onComplete: () => {
                    box.translation_x = 0;
                    actor.height = -1;
                    actor.hide();
                    menu.emit('menu-closed');
                },
            });
        }
    }

    destroy() {
        if (this._syncId)
            GLib.source_remove(this._syncId);
        this._syncId = 0;
        delete this._menu._setDimmed;
        attempt(() => this._redraw.destroy());
        if (this._gone) {
            this._host.settings.disconnectObject(this);
            return;
        }
        attempt(() => this._edit.destroy());
        this._host.settings.disconnectObject(this);
        this._grid.disconnectObject(this);
        this._menu.actor.disconnectObject(this);
        for (const undo of this._items.values())
            undo.reverse().forEach(step => attempt(step));
        this._items.clear();
        for (const item of this._detached)
            this._grid.add_child(item);
        this._detached.clear();
        for (const tile of this._extra) {
            this._spans.delete(tile.item);
            this._order = this._order.filter(c => c !== tile.item);
            attempt(() => tile.destroy());
        }
        this._grid.remove_all_transitions();
        this._grid.opacity = 255;
        this._menu.box.remove_style_class_name('win11-quick');
        attempt(() => this._arrange(this._order));
        attempt(() => {
            this._setLayout(this._oldLayout);
            this._oldLayout._containerStyleChanged();
        });
    }
}
