// Task View: all windows of a desktop at a glance, and the desktops below them.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Meta from 'gi://Meta';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Background from 'resource:///org/gnome/shell/ui/background.js';
import * as DND from 'resource:///org/gnome/shell/ui/dnd.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {ContextMenu, monitorInUse, pointerAnchor, scaleFactor} from './flyout.js';
import {appOf, HEADER, neighbour, PADDING, RoundedCorners, rows, usableWindows, WindowCard, WindowPicture} from './pictures.js';
import {GroupCard, sizeOf, withGroups} from './altTab.js';
import {hasSizes} from './snap.js';
import {HALVES, LEFT, RIGHT} from './snapLayouts.js';
import {isPicker} from './pickers.js';
import {VERTICAL} from './versions.js';

const OPEN = {duration: 260, mode: Clutter.AnimationMode.EASE_OUT_CUBIC};
const CLOSE = {duration: 200, mode: Clutter.AnimationMode.EASE_OUT_CUBIC};
const THUMB = 156;
const PEEK_DELAY = 260;

export const desktopName = i => {
    const name = Meta.prefs_get_workspace_name(i);
    // GNOME makes up "Workspace 1" for those without a name.
    return !name || /\d$/.test(name) && !namesSettings().get_strv('workspace-names')[i] ? `Desktop ${i + 1}` : name;
};

let _names = null;
const namesSettings = () => (_names ??= new Gio.Settings({schema_id: 'org.gnome.desktop.wm.preferences'}));

// One of our own: the desktop's leaves out what windows cover.
function wallpaper(monitor) {
    const group = new Clutter.Actor({width: monitor.width, height: monitor.height, clip_to_allocation: true});
    const manager = new Background.BackgroundManager({container: group, monitorIndex: monitor.index, controlPosition: false});
    group.connect('destroy', () => manager.destroy());
    return group;
}

const DesktopTile = GObject.registerClass(
class Win11DesktopTile extends St.Button {
    // workspace: null for "New desktop"
    _init(view, workspace) {
        super._init({style_class: 'win11-desktop-tile', reactive: true, track_hover: true, can_focus: true});
        const s = scaleFactor(), {monitor} = view;
        this._view = view;
        this.workspace = workspace;
        this._delegate = this;
        const width = THUMB * s, height = Math.round(width * Math.min(0.75, monitor.height / monitor.width));
        const box = new St.BoxLayout({...VERTICAL});
        this.child = box;
        this.header = new St.BoxLayout({style_class: 'win11-desktop-header', width});
        box.add_child(this.header);
        this._label = new St.Label({text: workspace ? desktopName(workspace.index()) : 'New desktop', x_expand: true,
            y_align: Clutter.ActorAlign.CENTER});
        this._label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        this.accessible_name = this._label.text;
        this.header.add_child(this._label);
        this.picture = new Clutter.Actor({width, height, clip_to_allocation: true});
        this.picture.add_effect(new RoundedCorners(5 * s));
        box.add_child(this.picture);
        if (workspace) {
            this._fill();
            this._addClose();
        } else {
            const plus = new St.Bin({style_class: 'win11-new-desktop', width, height,
                child: new St.Icon({gicon: view.host.icon('add-symbolic'), icon_size: 20, style_class: 'win11-glyph'})});
            this.picture.add_child(plus);
        }
    }

    _fill() {
        const {monitor} = this._view, {width, height} = this.picture;
        this.picture.destroy_all_children();
        this.picture.add_child(new Clutter.Clone({source: this._view.wallpaper, width, height}));
        const windows = global.display.sort_windows_by_stacking(this.workspace.list_windows()
            .filter(w => !w.skip_taskbar && !isPicker(w) && !w.minimized && w.get_monitor() === monitor.index));
        const x = width / monitor.width, y = height / monitor.height;
        for (const w of windows) {
            const f = w.get_frame_rect();
            const one = new WindowPicture(w, f.width * x, f.height * y, 0);
            one.set_position((f.x - monitor.x) * x, (f.y - monitor.y) * y);
            this.picture.add_child(one);
        }
    }

    _addClose() {
        const {view} = {view: this._view};
        const close = new St.Button({style_class: 'win11-window-close', reactive: true, track_hover: true, opacity: 0,
            accessible_name: `Close ${this._label.text}`, y_align: Clutter.ActorAlign.CENTER,
            child: new St.Icon({gicon: view.host.icon('close-symbolic'), style_class: 'win11-small-icon'})});
        close.connect('clicked', () => view.owner.removeDesktop(this.workspace));
        this.header.add_child(close);
        const sync = () => (close.opacity = (this.hover || close.hover) && global.workspace_manager.n_workspaces > 1 ? 255 : 0);
        this.connect('notify::hover', sync);
        close.connect('notify::hover', sync);
    }

    rename() {
        if (!this.workspace || this.entry)
            return;
        this.entry = new St.Entry({style_class: 'win11-desktop-entry', text: this._label.text, x_expand: true,
            y_align: Clutter.ActorAlign.CENTER});
        this._label.hide();
        this.header.insert_child_at_index(this.entry, 0);
        const done = save => {
            if (!this.entry)
                return;
            const text = this.entry.text.trim(), {entry} = this;
            this.entry = null;
            if (save)
                this._view.owner.nameDesktop(this.workspace.index(), text);
            this._label.text = desktopName(this.workspace.index());
            this._label.show();
            this.accessible_name = this._label.text;
            this._view.owner.grabFocus();
            GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
                entry.destroy();
                return GLib.SOURCE_REMOVE;
            });
        };
        this.entry.clutter_text.connect('activate', () => done(true));
        this.entry.clutter_text.connect('key-focus-out', () => done(true));
        this.entry.clutter_text.connect('key-press-event', (_t, event) => {
            if (event.get_key_symbol() !== Clutter.KEY_Escape)
                return Clutter.EVENT_PROPAGATE;
            done(false);
            return Clutter.EVENT_STOP;
        });
        this.entry.grab_key_focus();
        this.entry.clutter_text.set_selection(0, -1);
    }

    // -- a window dropped here -------------------------------------------------

    handleDragOver(source) {
        if (!source.window)
            return DND.DragMotionResult.NO_DROP;
        this.add_style_class_name('drop');
        return DND.DragMotionResult.MOVE_DROP;
    }

    acceptDrop(source) {
        this.remove_style_class_name('drop');
        if (!source.window)
            return false;
        const {window} = source, {owner} = this._view;
        // Not in the middle of the drag: the card goes away with it.
        GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
            window.change_workspace(this.workspace ?? owner.addDesktop(false));
            owner.refresh();
            return GLib.SOURCE_REMOVE;
        });
        return true;
    }
});

// What one display shows.
class DisplayView {
    constructor(owner, monitor) {
        this.owner = owner;
        this.host = owner.host;
        this.monitor = monitor;
        const s = scaleFactor();
        this.actor = new St.Widget({x: monitor.x, y: monitor.y, width: monitor.width, height: monitor.height, clip_to_allocation: true});
        // The plain wallpaper hides the windows at once; the blurred one fades in over it.
        this.wallpaper = wallpaper(monitor);
        this.actor.add_child(this.wallpaper);
        this.blurred = new Clutter.Actor({width: monitor.width, height: monitor.height, opacity: 0});
        const picture = new Clutter.Actor({width: monitor.width, height: monitor.height, clip_to_allocation: true});
        picture.add_child(new Clutter.Clone({source: this.wallpaper, width: monitor.width, height: monitor.height}));
        picture.add_effect(new Shell.BlurEffect({mode: Shell.BlurMode.ACTOR, radius: 90 * s, brightness: 1}));
        this.blurred.add_child(picture);
        const shade = new St.Widget({style_class: 'win11-taskview-shade', width: monitor.width, height: monitor.height});
        this.blurred.add_child(shade);
        this.actor.add_child(this.blurred);
        this.windows = new Clutter.Actor({width: monitor.width, height: monitor.height});
        this.actor.add_child(this.windows);
        this.strip = new St.BoxLayout({style_class: 'win11-desktop-strip'});
        this.actor.add_child(this.strip);
        this.empty = new St.Label({style_class: 'win11-taskview-empty', text: 'No open windows on this desktop', visible: false});
        this.actor.add_child(this.empty);
        this.cards = [];
        this.places = [];
    }

    fillStrip() {
        const s = scaleFactor(), {monitor, owner} = this;
        const manager = global.workspace_manager;
        this.strip.destroy_all_children();
        this.tiles = [];
        for (let i = 0; i < manager.n_workspaces; i++)
            this.tiles.push(new DesktopTile(this, manager.get_workspace_by_index(i)));
        this.tiles.push(new DesktopTile(this, null));
        this.tiles.forEach(tile => {
            if (tile.workspace?.active)
                tile.add_style_class_name('current');
            tile.button_mask = St.ButtonMask.ONE | St.ButtonMask.TWO | St.ButtonMask.THREE;
            tile.connect('clicked', (_t, button) => owner.onDesktop(tile, button));
            tile.connect('notify::hover', () => owner.onHover(tile));
            this.strip.add_child(tile);
        });
        this.strip.ensure_style();
        const [, width] = this.strip.get_preferred_width(-1);
        const [, height] = this.strip.get_preferred_height(width);
        const area = global.workspace_manager.get_active_workspace().get_work_area_for_monitor(monitor.index);
        this.bottom = area.y + area.height - monitor.y;
        // More desktops than fit: they get smaller together.
        const scale = Math.min(1, (monitor.width - 32 * s) / width);
        this.strip.set_pivot_point(0, 1);
        this.strip.set_scale(scale, scale);
        this.strip.set_position(Math.round((monitor.width - width * scale) / 2), Math.round(this.bottom - height - 12 * s));
        this.stripTop = this.bottom - height * scale - 12 * s;
    }

    fillWindows(workspace) {
        const s = scaleFactor(), {monitor, host, owner} = this;
        const items = withGroups(host, usableWindows(workspace).filter(w => w.get_monitor() === monitor.index));
        this.windows.destroy_all_children();
        this.shown = workspace;
        this.empty.visible = items.length === 0;
        const width = monitor.width * 0.9, top = 40 * s, height = this.stripTop - top - 28 * s;
        const frame = [2 * PADDING * s, (HEADER + PADDING) * s];
        const {places, total} = rows(items.map(sizeOf), width, height,
            {gap: 16 * s, tallest: Math.min(height * 0.62, 460 * s), frame});
        const left = (monitor.width - total.width) / 2, down = top + Math.max(0, (height - total.height) / 2);
        this.places = places;
        this.cards = items.map((item, i) => {
            const p = places[i];
            const card = item.window ? new WindowCard(host, item.window, p.width, p.height)
                : new GroupCard(host.snap, item.group, p.width, p.height);
            card.item = item;
            card.set_position(Math.round(left + p.x), Math.round(down + p.y));
            card.place = {x: Math.round(left + p.x) + PADDING * s, y: Math.round(down + p.y) + HEADER * s};
            card.connect('clicked', (_c, button) => owner.onCard(card, button));
            if (item.window) {
                card.connect('close-window', () => item.window.delete(global.get_current_time()));
                this._makeDraggable(card);
            }
            return card;
        });
        // The last used window flies over the others.
        [...this.cards].reverse().forEach(card => this.windows.add_child(card));
        if (this.empty.visible) {
            const [, w] = this.empty.get_preferred_width(-1);
            this.empty.set_position(Math.round((monitor.width - w) / 2), Math.round(this.stripTop / 2));
        }
    }

    _makeDraggable(card) {
        card._delegate = card;
        const height = 96 * scaleFactor();
        card.getDragActor = () => new WindowPicture(card.window, card.picture.width * height / card.picture.height, height);
        card.getDragActorSource = () => card.picture;
        const draggable = DND.makeDraggable(card, {timeoutThreshold: 250, dragActorOpacity: 235});
        draggable.connect('drag-begin', () => card.ease({opacity: 70, duration: 120}));
        draggable.connect('drag-end', () => {
            this.tiles.forEach(t => t.remove_style_class_name('drop'));
            if (card.get_stage())
                card.ease({opacity: 255, duration: 120});
        });
    }

    // Between where the windows are and where their cards are.
    fly(opening, params, chosen = null) {
        const {monitor} = this;
        const active = this.shown === global.workspace_manager.get_active_workspace();
        for (const card of this.cards) {
            const {picture, header} = card, {window} = card.item;
            const free = window && active && !window.minimized;
            card.reactive = opening;
            if (!free) {
                card.set_pivot_point(0.5, 0.5);
                if (opening)
                    card.set({opacity: 0, scale_x: 0.94, scale_y: 0.94});
                card.ease({opacity: opening ? 255 : 0, scale_x: opening ? 1 : 0.94, scale_y: opening ? 1 : 0.94, ...params});
                continue;
            }
            const f = window.get_frame_rect();
            const away = {translation_x: f.x - monitor.x - card.place.x, translation_y: f.y - monitor.y - card.place.y,
                scale_x: f.width / picture.width, scale_y: f.height / picture.height};
            const home = {translation_x: 0, translation_y: 0, scale_x: 1, scale_y: 1};
            // The rounding works on the small picture, so it waits until that has its size.
            const rounding = picture.get_effects();
            rounding.forEach(e => (e.enabled = false));
            picture.set_pivot_point(0, 0);
            if (opening) {
                picture.set(away);
                header.opacity = 0;
            }
            if (chosen === window)
                card.get_parent().set_child_above_sibling(card, null);
            header.ease({opacity: opening ? 255 : 0, ...params});
            picture.ease({...opening ? home : away, ...params, onStopped: () => {
                if (opening)
                    rounding.forEach(e => (e.enabled = true));
            }});
        }
        const s = scaleFactor();
        this.blurred.ease({opacity: opening ? 255 : 0, ...params});
        if (opening)
            this.strip.set({opacity: 0, translation_y: 40 * s});
        this.strip.ease({opacity: opening ? 255 : 0, translation_y: opening ? 0 : 40 * s, ...params});
    }
}

export class TaskView {
    constructor(host) {
        this.host = host;
        this.views = [];
        this._layer = null;
        this._peekId = this._refreshId = 0;
    }

    get isOpen() {
        return this._layer !== null;
    }

    toggle() {
        this.isOpen ? this.close() : this.open();
    }

    open() {
        const {host} = this;
        if (this.isOpen || Main.sessionMode.isLocked)
            return;
        Main.overview.hide();
        host.start.close(0);
        host._bars.forEach(bar => bar.preview.hide());
        this._layer = new St.Widget({style_class: 'win11-taskview', reactive: true, can_focus: true, accessible_name: 'Task view',
            width: global.stage.width, height: global.stage.height});
        host.theme.track(this._layer);
        Main.uiGroup.add_child(this._layer);
        // Below the bars, which stay in reach.
        const bars = Main.uiGroup.get_children().filter(c => host._bars.includes(c));
        if (bars.length)
            Main.uiGroup.set_child_below_sibling(this._layer, bars[0]);
        this._grab = Main.pushModal(this._layer, {actionMode: Shell.ActionMode.NORMAL});
        this._layer.connect('captured-event', (_a, event) => this._onEvent(event));
        this.grabFocus();
        this._selected = null;
        this.views = Main.layoutManager.monitors.map(m => {
            const view = new DisplayView(this, m);
            this._layer.add_child(view.actor);
            view.fillStrip();
            view.fillWindows(global.workspace_manager.get_active_workspace());
            view.fly(true, OPEN);
            return view;
        });
        const later = () => this.refresh();
        global.workspace_manager.connectObject('active-workspace-changed', later, 'notify::n-workspaces', later,
            'workspaces-reordered', later, this);
        global.display.connectObject('window-created', later, this);
        global.window_manager.connectObject('destroy', later, 'minimize', later, 'unminimize', later, this);
        Main.layoutManager.connectObject('monitors-changed', () => this.close(null, {animate: false}), this);
        host.settings.connectObject('changed::task-view', () => this.close(), this);
        this._bars(true);
    }

    grabFocus() {
        this._layer?.grab_key_focus();
    }

    _bars(on) {
        this.host._bars.forEach(bar => on ? bar.taskViewButton.add_style_class_name('active')
            : bar.taskViewButton.remove_style_class_name('active'));
    }

    // Shows windows and desktops as they are now, a moment later.
    refresh() {
        if (!this.isOpen || this._refreshId)
            return;
        this._refreshId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 60, () => {
            this._refreshId = 0;
            const manager = global.workspace_manager;
            const still = w => w && w.index() >= 0 && w.index() < manager.n_workspaces;
            for (const view of this.views) {
                if (view.tiles.some(t => t.entry))
                    continue;
                view.fillStrip();
                view.fillWindows(still(view.shown) && this._peeking ? view.shown : manager.get_active_workspace());
            }
            this._selected = null;
            return GLib.SOURCE_REMOVE;
        });
    }

    close(window = null, {animate = true} = {}) {
        if (!this.isOpen)
            return;
        const layer = this._layer, {views} = this;
        this._layer = null;
        [this._peekId, this._refreshId].filter(id => id).forEach(id => GLib.source_remove(id));
        this._peekId = this._refreshId = 0;
        this._peeking = false;
        for (const obj of [global.workspace_manager, global.display, global.window_manager, Main.layoutManager, this.host.settings])
            obj.disconnectObject(this);
        Main.popModal(this._grab);
        this._grab = null;
        this._bars(false);
        layer.reactive = false;
        this.views = [];
        if (window)
            Main.activateWindow(window);
        if (!animate) {
            layer.destroy();
            return;
        }
        views.forEach(view => view.fly(false, CLOSE, window));
        this._closing?.destroy();
        this._closing = layer;
        layer.connect('destroy', () => {
            if (this._closing === layer)
                this._closing = null;
        });
        GLib.timeout_add(GLib.PRIORITY_DEFAULT, CLOSE.duration, () => {
            if (this._closing === layer)
                layer.destroy();
            return GLib.SOURCE_REMOVE;
        });
    }

    // -- clicks ------------------------------------------------------------------

    onCard(card, button) {
        const {window, group} = card.item;
        if (button === Clutter.BUTTON_SECONDARY) {
            if (window)
                this._windowMenu(window);
        } else if (button === Clutter.BUTTON_MIDDLE) {
            window?.delete(global.get_current_time());
        } else if (group) {
            this.close();
            this.host.snap.raiseGroup(group);
        } else {
            this.close(window);
        }
    }

    onDesktop(tile, button) {
        if (button === Clutter.BUTTON_SECONDARY) {
            if (tile.workspace)
                this._desktopMenu(tile);
        } else if (!tile.workspace) {
            this.addDesktop(false);
            this.refresh();
        } else if (button === Clutter.BUTTON_MIDDLE) {
            this.removeDesktop(tile.workspace);
        } else {
            const already = tile.workspace.active;
            if (!already)
                tile.workspace.activate(global.get_current_time());
            this.close(null, {animate: already});
        }
    }

    // Resting on a desktop shows its windows without going there.
    onHover(tile) {
        if (this._peekId)
            GLib.source_remove(this._peekId);
        this._peekId = 0;
        if (!tile.hover || !tile.workspace)
            return;
        this._peekId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, PEEK_DELAY, () => {
            this._peekId = 0;
            for (const view of this.views) {
                if (view.shown === tile.workspace || tile.workspace.index() < 0)
                    continue;
                this._peeking = !tile.workspace.active;
                view.fillWindows(tile.workspace);
                view.windows.opacity = 0;
                view.windows.ease({opacity: 255, duration: 160, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
            }
            this._selected = null;
            return GLib.SOURCE_REMOVE;
        });
    }

    _windowMenu(window) {
        const menu = new ContextMenu(this.host, pointerAnchor(), {alignment: 0, side: St.Side.TOP});
        const {snap} = this.host;
        if (snap && hasSizes(window)) {
            for (const [label, icon, zone] of [['Snap left', 'go-first-symbolic', LEFT], ['Snap right', 'go-last-symbolic', RIGHT]]) {
                menu.add(label, icon, () => {
                    this.close(window);
                    snap.snap(window, zone, HALVES);
                });
            }
        }
        const manager = global.workspace_manager;
        const move = menu.addSubMenu('Move to', 'focus-windows-symbolic');
        for (let i = 0; i < manager.n_workspaces; i++) {
            const to = manager.get_workspace_by_index(i);
            if (to !== window.get_workspace() || window.is_on_all_workspaces()) {
                move.add(desktopName(i), '', () => {
                    menu.close();
                    window.unstick();
                    window.change_workspace(to);
                    this.refresh();
                });
            }
        }
        move.add('New desktop', '', () => {
            menu.close();
            window.change_workspace(this.addDesktop(false));
            this.refresh();
        });
        const all = window.is_on_all_workspaces();
        menu.add('Show this window on all desktops', all ? 'object-select-symbolic' : '', () => {
            all ? window.unstick() : window.stick();
            this.refresh();
        });
        const app = appOf(window);
        const others = app?.get_windows() ?? [window];
        if (others.length > 1) {
            const every = others.every(w => w.is_on_all_workspaces());
            menu.add('Show windows from this app on all desktops', every ? 'object-select-symbolic' : '', () => {
                others.forEach(w => every ? w.unstick() : w.stick());
                this.refresh();
            });
        }
        if (window.can_close())
            menu.add('Close', 'window-close-symbolic', () => window.delete(global.get_current_time()));
        menu.popup();
    }

    _desktopMenu(tile) {
        const {workspace} = tile, manager = global.workspace_manager, i = workspace.index();
        const menu = new ContextMenu(this.host, pointerAnchor(), {alignment: 0});
        if (i > 0)
            menu.add('Move left', 'go-previous-symbolic', () => this._moveDesktop(workspace, i - 1));
        if (i < manager.n_workspaces - 1)
            menu.add('Move right', 'go-next-symbolic', () => this._moveDesktop(workspace, i + 1));
        menu.add('Rename', 'document-edit-symbolic', () => {
            // The menu gives the keyboard back when it is gone.
            GLib.timeout_add(GLib.PRIORITY_DEFAULT, 120, () => {
                if (this.isOpen && tile.get_stage())
                    tile.rename();
                return GLib.SOURCE_REMOVE;
            });
        });
        if (manager.n_workspaces > 1)
            menu.add('Close', 'window-close-symbolic', () => this.removeDesktop(workspace));
        menu.popup();
    }

    // -- desktops ------------------------------------------------------------------

    addDesktop(go) {
        const workspace = global.workspace_manager.append_new_workspace(false, global.get_current_time());
        if (go) {
            this.close(null, {animate: false});
            Main.wm.actionMoveWorkspace(workspace);
        }
        return workspace;
    }

    // Its windows move over to the desktop before it.
    removeDesktop(workspace) {
        const manager = global.workspace_manager, time = global.get_current_time(), i = workspace.index();
        if (manager.n_workspaces < 2 || i < 0)
            return;
        const to = manager.get_workspace_by_index(i > 0 ? i - 1 : 1);
        workspace.list_windows().filter(w => !w.is_on_all_workspaces()).forEach(w => w.change_workspace(to));
        const names = namesSettings().get_strv('workspace-names');
        if (i < names.length) {
            names.splice(i, 1);
            namesSettings().set_strv('workspace-names', names);
        }
        if (workspace.active)
            to.activate(time);
        manager.remove_workspace(workspace, time);
        this.refresh();
    }

    _moveDesktop(workspace, to) {
        const from = workspace.index(), names = namesSettings().get_strv('workspace-names');
        if (names.some(n => n)) {
            while (names.length < global.workspace_manager.n_workspaces)
                names.push('');
            names.splice(to, 0, ...names.splice(from, 1));
            namesSettings().set_strv('workspace-names', names);
        }
        global.workspace_manager.reorder_workspace(workspace, to);
        this.refresh();
    }

    nameDesktop(i, name) {
        const names = namesSettings().get_strv('workspace-names');
        while (names.length <= i)
            names.push('');
        names[i] = name === `Desktop ${i + 1}` ? '' : name;
        while (names.length && !names.at(-1))
            names.pop();
        namesSettings().set_strv('workspace-names', names);
    }

    // -- keys --------------------------------------------------------------------------

    _select(view, kind, i) {
        const list = k => k === 'cards' ? view.cards : view.tiles;
        if (this._selected)
            this._selected.actor.remove_style_class_name('selected');
        const actor = list(kind)[i];
        actor?.add_style_class_name('selected');
        this._selected = actor ? {view, kind, i, actor} : null;
    }

    _onEvent(event) {
        const type = event.type();
        if (type === Clutter.EventType.BUTTON_PRESS || type === Clutter.EventType.TOUCH_BEGIN) {
            const under = global.stage.get_event_actor(event);
            if (!this._layer.contains(under)) {
                const bar = this.host._bars.find(b => b.contains(under));
                this.close();
                if (bar && !bar.taskViewButton.contains(under))
                    this.host.forwardPress(null, event);
                return Clutter.EVENT_STOP;
            }
            if (under === this._layer || this.views.some(v => v.actor === under || v.windows === under || v.strip === under)) {
                this.close();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        }
        if (type !== Clutter.EventType.KEY_PRESS || this.views.some(v => v.tiles.some(t => t.entry)))
            return Clutter.EVENT_PROPAGATE;
        const key = event.get_key_symbol();
        const now = this._selected, view = now?.view ?? this.views.find(v => v.monitor.index === monitorInUse().index) ?? this.views[0];
        const arrows = [Clutter.KEY_Left, Clutter.KEY_Right, Clutter.KEY_Up, Clutter.KEY_Down];
        if (key === Clutter.KEY_Escape) {
            this.close();
        } else if (key === Clutter.KEY_Tab || key === Clutter.KEY_ISO_Left_Tab) {
            const toCards = now?.kind === 'tiles' && view.cards.length > 0;
            this._select(view, toCards || !now && view.cards.length ? 'cards' : 'tiles',
                toCards || !now ? 0 : global.workspace_manager.get_active_workspace_index());
        } else if (arrows.includes(key)) {
            if (!now)
                this._select(view, view.cards.length ? 'cards' : 'tiles', 0);
            else if (now.kind === 'tiles' && key === Clutter.KEY_Up && view.cards.length)
                this._select(view, 'cards', 0);
            else if (now.kind === 'tiles')
                this._select(view, 'tiles', Math.clamp(now.i + (key === Clutter.KEY_Left ? -1 : key === Clutter.KEY_Right ? 1 : 0), 0, view.tiles.length - 1));
            else if (key === Clutter.KEY_Down && view.places[now.i].row === Math.max(...view.places.map(p => p.row)))
                this._select(view, 'tiles', global.workspace_manager.get_active_workspace_index());
            else
                this._select(view, 'cards', neighbour(view.places, now.i, key));
        } else if ([Clutter.KEY_Return, Clutter.KEY_KP_Enter, Clutter.KEY_space].includes(key) && now) {
            now.kind === 'cards' ? this.onCard(now.actor, 1) : this.onDesktop(now.actor, 1);
        } else if (key === Clutter.KEY_Delete && now) {
            now.kind === 'cards' ? now.actor.item.window?.delete(global.get_current_time())
                : now.actor.workspace && this.removeDesktop(now.actor.workspace);
        } else if (key === Clutter.KEY_F2 && now?.kind === 'tiles') {
            now.actor.rename();
        } else {
            return Clutter.EVENT_PROPAGATE;
        }
        return Clutter.EVENT_STOP;
    }

    destroy() {
        this.close(null, {animate: false});
        this._closing?.destroy();
        _names = null;
    }
}
