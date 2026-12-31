// The app icons in the middle of the bar.
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Mtk from 'gi://Mtk';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as AppFavorites from 'resource:///org/gnome/shell/ui/appFavorites.js';
import * as DND from 'resource:///org/gnome/shell/ui/dnd.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {BarButton} from './buttons.js';
import {dropRows, endDrops, pin} from './favorites.js';
import {scaleFactor} from './flyout.js';
import {glide} from './glide.js';
import {showAppMenu} from './menus.js';
import {isPicker} from './pickers.js';
import {VERTICAL} from './versions.js';

const HOVER_DELAY = 400;
const FILE_DRAG_DELAY = 500;

export function windowsOf(app, isolate, monitorIndex = -1) {
    const workspace = global.workspace_manager.get_active_workspace();
    return app.get_windows().filter(w => !w.skip_taskbar && !isPicker(w) &&
        (!isolate || w.located_on_workspace(workspace)) &&
        (monitorIndex < 0 || w.get_monitor() === monitorIndex));
}

// GNOME Shell aborts when it is asked for the name or icon of a program that has
// no menu entry once its last window is gone, so ask this first.
export const hasName = app => !app.is_window_backed() || app.get_windows().length > 0;

// Worked out from the windows: docks replace the shell's own get_running(), and
// can leave it broken behind them.
function runningApps() {
    const tracker = Shell.WindowTracker.get_default();
    const windows = global.get_window_actors().map(a => a.meta_window)
        .sort((a, b) => a.get_stable_sequence() - b.get_stable_sequence());
    return [...new Set(windows.map(w => tracker.get_window_app(w)).filter(app => app))];
}

export const AppButton = GObject.registerClass(
class Win11AppButton extends BarButton {
    _init(bar, app) {
        super._init(app.get_name(), {style_class: 'win11-bar-button win11-app-button'});
        this._bar = bar;
        this._host = bar.host;
        this.app = app;
        this._name = app.get_name();
        this._delegate = this;
        this.setIcon(app.create_icon_texture(24));

        this._second = new St.Widget({style_class: 'win11-stack-edge', visible: false,
            x_expand: true, x_align: Clutter.ActorAlign.END, y_expand: true});
        this._stack.add_child(this._second);
        this._progress = new St.Widget({style_class: 'win11-progress', visible: false,
            x_expand: true, x_align: Clutter.ActorAlign.START, y_expand: true, y_align: Clutter.ActorAlign.END});
        this._stack.add_child(this._progress);
        this._pill = new St.Widget({style_class: 'win11-pill',
            x_expand: true, x_align: Clutter.ActorAlign.CENTER, y_expand: true, y_align: Clutter.ActorAlign.END});
        this._stack.add_child(this._pill);
        this._badge = new St.Label({style_class: 'win11-badge', visible: false,
            x_expand: true, x_align: Clutter.ActorAlign.END, y_expand: true, y_align: Clutter.ActorAlign.START});
        this._stack.add_child(this._badge);

        this._draggable = DND.makeDraggable(this, {timeoutThreshold: 200});
        this._draggable.connect('drag-begin', () => {
            this.opacity = 90;
            this._bar.preview.hide();
        });
        this._draggable.connect('drag-end', () => {
            this.opacity = 255;
            endDrops();
        });

        this.connect('clicked', (_b, button) => this._onClicked(button));
        this.connect('notify::hover', () => this._onHover());
        this.connect('destroy', () => this._cancelTimers());
        this._host.tooltips.attach(this, () =>
            this.windows.length || this._bar.preview.visible ? '' : this._name);
        app.connectObject(
            'windows-changed', () => this.sync(),
            'notify::state', () => this.sync(), this);
        this.sync();
    }

    get windows() {
        return windowsOf(this.app, this._host.settings.get_boolean('isolate-workspaces'), this._bar.windowMonitor);
    }

    sync() {
        const windows = this.windows;
        const focus = global.display.focus_window;
        const active = windows.some(w => w === focus || w === focus?._win11Owner || w.appears_focused);
        const urgent = !active && (windows.some(w => w.urgent || w.demands_attention) ||
            this._host.launchers.get(this.app.get_id()).urgent);
        this._toggleClass('running', windows.length > 0);
        this._toggleClass('active', active);
        this._toggleClass('urgent', urgent);
        this._second.visible = windows.length > 1;

        const {count, progress} = this._host.launchers.get(this.app.get_id());
        this._badge.visible = count > 0;
        this._badge.text = count > 99 ? '99+' : `${count}`;
        this._progress.visible = progress !== null;
        if (progress !== null)
            this._progress.width = Math.round(progress * 40 * scaleFactor());
        if (hasName(this.app))
            this._name = this.app.get_name();
        this.accessible_name = windows.length
            ? `${this._name} - ${windows.length} running window${windows.length > 1 ? 's' : ''}`
            : this._name;
    }

    _toggleClass(name, on) {
        if (on)
            this.add_style_class_name(name);
        else
            this.remove_style_class_name(name);
    }

    // Minimize and restore animations head for the button.
    updateIconGeometry() {
        if (!this.mapped)
            return;
        const [x, y] = this.get_transformed_position();
        const [width, height] = this.get_transformed_size();
        const rect = new Mtk.Rectangle({x: Math.round(x), y: Math.round(y),
            width: Math.round(width), height: Math.round(height)});
        this.windows.forEach(w => w.set_icon_geometry(rect));
    }

    // -- clicking -------------------------------------------------------------

    _onClicked(button) {
        if (!hasName(this.app))     // just closed; the button is about to go
            return;
        const [, , mods] = global.get_pointer();
        if (button === Clutter.BUTTON_SECONDARY) {
            this._bar.preview.hide();
            showAppMenu(this._host, this.app, this, {fromTaskbar: true});
        } else if (button === Clutter.BUTTON_MIDDLE || (mods & Clutter.ModifierType.SHIFT_MASK)) {
            this._bar.preview.hide();
            this.launch(true);
        } else {
            this.activate(!!(mods & Clutter.ModifierType.CONTROL_MASK));
        }
    }

    activate(cycle = false) {
        const windows = this.windows;
        const inOverview = Main.overview.visible;
        if (windows.length === 0) {
            this._bar.preview.hide();
            this.launch(false);
        } else if (windows.length === 1) {
            this._bar.preview.hide();
            this._toggleWindow(windows[0], inOverview);
        } else if (cycle) {
            // The least recently used one, so repeated clicks go round.
            Main.activateWindow(windows.at(-1));
        } else if (this._bar.preview.isPinnedTo(this)) {
            this._bar.preview.hide();
        } else {
            this._cancelTimers();
            this._bar.preview.show(this, {pinned: true});
        }
    }

    _toggleWindow(window, inOverview) {
        if (window.has_focus() && !window.minimized && !inOverview && window.can_minimize()) {
            this.updateIconGeometry();
            window.minimize();
        } else {
            Main.activateWindow(window);
        }
    }

    launch(newWindow) {
        this._iconBin.ease({
            scale_x: 0.75, scale_y: 0.75, duration: 120, mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            onComplete: () => this._iconBin.ease({scale_x: 1, scale_y: 1, duration: 260,
                mode: Clutter.AnimationMode.EASE_OUT_BACK}),
        });
        if (newWindow && this.app.state === Shell.AppState.RUNNING && this.app.can_open_new_window())
            this.app.open_new_window(-1);
        else
            this.app.activate();
        Main.overview.hide();
    }

    // -- previews -------------------------------------------------------------

    _onHover() {
        this._cancelTimers();
        const {preview} = this._bar;
        if (!this.hover) {
            preview.queueHide();
            return;
        }
        if (Main.modalCount > 0 && !Main.overview.visible)
            return;
        if (this.windows.length === 0) {
            preview.queueHide(60);
            return;
        }
        if (preview.owner === this) {
            preview.keep();
            return;
        }
        this._hoverId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, preview.visible ? 90 : HOVER_DELAY, () => {
            this._hoverId = 0;
            if (this.hover && this.mapped && this.windows.length)
                preview.show(this);
            return GLib.SOURCE_REMOVE;
        });
    }

    _cancelTimers() {
        if (this._hoverId)
            GLib.source_remove(this._hoverId);
        if (this._dragId)
            GLib.source_remove(this._dragId);
        this._hoverId = this._dragId = 0;
    }

    // -- dragging ---------------------------------------------------------------

    getDragActor() {
        return hasName(this.app) ? this.app.create_icon_texture(32)
            : new St.Icon({icon_name: 'application-x-executable', icon_size: 32});
    }

    getDragActorSource() {
        return this._iconBin;
    }

    // Holding a dragged file over a running app brings its window up.
    handleDragOver(source, actor, x, y, time) {
        if (source !== Main.xdndHandler)
            return this._bar.apps.handleDragOver(source, actor, x + this.x, y, time);
        if (!this._dragId) {
            this._dragId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, FILE_DRAG_DELAY, () => {
                this._dragId = 0;
                const [px, py] = global.get_pointer();
                const under = global.stage.get_actor_at_pos(Clutter.PickMode.REACTIVE, px, py);
                const windows = this.windows;
                if (this.contains(under) && windows.length)
                    Main.activateWindow(windows[0]);
                return GLib.SOURCE_REMOVE;
            });
        }
        return DND.DragMotionResult.CONTINUE;
    }

    acceptDrop(source, actor, x, y, time) {
        return this._bar.apps.acceptDrop(source, actor, x + this.x, y, time);
    }
});

export const AppRow = GObject.registerClass(
class Win11AppRow extends St.BoxLayout {
    _init(bar) {
        super._init({style_class: 'win11-apps', y_expand: true});
        this._bar = bar;
        this._host = bar.host;
        this._buttons = new Map();
        this._runningOrder = [];
        this._updateId = 0;
        this._delegate = this;
        this._marker = new St.Widget({style_class: 'win11-drop-marker', visible: false});
        Main.uiGroup.add_child(this._marker);
        dropRows.add(this);

        const queue = () => this._queueUpdate();
        AppFavorites.getAppFavorites().connectObject('changed', queue, this);
        Shell.AppSystem.get_default().connectObject(
            'app-state-changed', queue, 'installed-changed', () => this._refresh(), this);
        global.display.connectObject(
            'notify::focus-window', () => this._syncAll(),
            'window-demands-attention', () => this._syncAll(),
            'window-marked-urgent', () => this._syncAll(),
            'window-entered-monitor', queue,
            'window-left-monitor', queue, this);
        global.workspace_manager.connectObject('active-workspace-changed', queue, this);
        this._host.settings.connectObject('changed::isolate-workspaces', queue, this);
        this._host.launchers.connectObject('changed', () => this._syncAll(), this);
        St.TextureCache.get_default().connectObject('icon-theme-changed', () => this._refresh(), this);
        this.connect('notify::allocation', () => this._queueGeometry());
        this.connect('destroy', () => {
            dropRows.delete(this);
            this._marker.destroy();
            if (this._updateId)
                GLib.source_remove(this._updateId);
            if (this._geometryId)
                GLib.source_remove(this._geometryId);
            this._updateId = this._geometryId = 0;
        });
        this._update();
    }

    _queueUpdate() {
        if (this._updateId)
            return;
        this._updateId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 40, () => {
            this._updateId = 0;
            this._update();
            return GLib.SOURCE_REMOVE;
        });
    }

    _queueGeometry() {
        if (this._geometryId)
            return;
        this._geometryId = GLib.timeout_add(GLib.PRIORITY_LOW, 300, () => {
            this._geometryId = 0;
            this._buttons.forEach(b => b.updateIconGeometry());
            return GLib.SOURCE_REMOVE;
        });
    }

    _syncAll() {
        this._buttons.forEach(b => b.sync());
    }

    // New icons in the same buttons, so that a click on one is never lost.
    _refresh() {
        this._buttons.forEach(b => hasName(b.app) && b.setIcon(b.app.create_icon_texture(24)));
        this._queueUpdate();
    }

    // Pinned apps in their own order, then the others in the order they opened.
    _apps() {
        const pinned = AppFavorites.getAppFavorites().getFavorites();
        const isolate = this._host.settings.get_boolean('isolate-workspaces');
        const running = runningApps()
            .filter(app => !pinned.includes(app) && windowsOf(app, isolate, this._bar.windowMonitor).length);
        this._runningOrder = [
            ...this._runningOrder.filter(a => running.includes(a)),
            ...running.filter(a => !this._runningOrder.includes(a)),
        ];
        return [...pinned, ...this._runningOrder];
    }

    _update() {
        const first = this._buttons.size === 0;
        const apps = this._apps();
        for (const [app, button] of this._buttons) {
            if (!apps.includes(app)) {
                this._buttons.delete(app);
                if (this._bar.preview?.owner === button)
                    this._bar.preview.hide();
                button.destroy();
            }
        }
        apps.forEach((app, i) => {
            let button = this._buttons.get(app);
            if (!button) {
                button = new AppButton(this._bar, app);
                this._buttons.set(app, button);
                this.insert_child_at_index(button, i);
                if (!first) {
                    button.opacity = 0;
                    button.ease({opacity: 255, duration: 200, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
                }
            } else if (this.get_child_at_index(i) !== button) {
                this.set_child_at_index(button, i);
            }
            button.sync();
        });
        this._queueGeometry();
    }

    get buttons() {
        return this.get_children().filter(c => c instanceof AppButton);
    }

    // -- dropping apps to pin or move them ----------------------------------------

    _appOf(source) {
        if (source instanceof AppButton)
            return source.app;
        return source?.app instanceof Shell.App ? source.app : null;
    }

    _slot(x) {
        const pinned = AppFavorites.getAppFavorites().getFavorites().length;
        const {buttons} = this;
        let slot = buttons.findIndex(b => x < b.x + b.width / 2);
        if (slot < 0)
            slot = buttons.length;
        return Math.min(slot, pinned);
    }

    handleDragOver(source, _actor, x) {
        const app = this._appOf(source);
        if (!app || app.is_window_backed()) {
            this._endDrag();
            return DND.DragMotionResult.CONTINUE;
        }
        const slot = this._slot(x);
        const {buttons} = this;
        const next = buttons[slot], last = buttons.at(-1);
        const s = scaleFactor();
        const [bx, by] = this.get_transformed_position();
        const at = next ? next.x : last ? last.x + last.width : 0;
        this._marker.set_position(Math.round(bx + at - s), Math.round(by + 10 * s));
        this._marker.set_size(2 * s, 28 * s);
        this._marker.show();
        Main.uiGroup.set_child_above_sibling(this._marker, null);
        if (!this._monitor) {
            this._monitor = {
                dragMotion: event => {
                    if (!this.contains(event.targetActor))
                        this._endDrag();
                    return DND.DragMotionResult.CONTINUE;
                },
                dragDrop: () => {
                    this._endDrag();
                    return DND.DragDropResult.CONTINUE;
                },
            };
            DND.addDragMonitor(this._monitor);
        }
        return AppFavorites.getAppFavorites().isFavorite(app.get_id())
            ? DND.DragMotionResult.MOVE_DROP : DND.DragMotionResult.COPY_DROP;
    }

    _endDrag() {
        this._marker.hide();
        if (this._monitor)
            DND.removeDragMonitor(this._monitor);
        this._monitor = null;
    }

    acceptDrop(source, _actor, x) {
        const app = this._appOf(source);
        this._endDrag();
        if (!app || app.is_window_backed())
            return false;
        const favorites = AppFavorites.getAppFavorites();
        const id = app.get_id();
        const slot = this._slot(x);
        const from = favorites.getFavorites().findIndex(a => a.get_id() === id);
        GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
            if (from < 0)
                pin(id, slot);
            else if (slot !== from && slot !== from + 1)
                favorites.moveFavoriteToPos(id, slot > from ? slot - 1 : slot);
            return GLib.SOURCE_REMOVE;
        });
        return true;
    }
});

// -- window previews ---------------------------------------------------------------

const THUMB_HEIGHT = 120;
const THUMB_MAX_WIDTH = 214;
const THUMB_MIN_WIDTH = 148;

export class Preview {
    constructor(bar) {
        this._bar = bar;
        this._host = bar.host;
        this.owner = null;
        this.cards = [];
        this._pinned = false;
        this._hideId = 0;
        // What the pointer meets is a still area down to the taskbar. The picture in it moves while
        // it opens, and GNOME would take note of where that was then: its upper edge let clicks through.
        this.area = new St.Widget({reactive: true, track_hover: true, visible: false});
        this.actor = new St.BoxLayout({style_class: 'win11-flyout win11-preview'});
        this.area.add_child(this.actor);
        this._host.theme.track(this.actor);
        this._host.acrylic?.behind(this.actor);
        Main.layoutManager.addTopChrome(this.area);
        this.area.connect('notify::hover', () => this.area.hover ? this.keep() : this.queueHide());
        // Only presses beside the cards: since 48 a press that is stopped here is no click for a card any more.
        this.area.connect('button-press-event', (area, event) => global.stage.get_event_actor(event) === area);
    }

    get visible() {
        return this.area.visible;
    }

    isPinnedTo(button) {
        return this.visible && this.owner === button && this._pinned;
    }

    show(button, {pinned = false} = {}) {
        this._cancelHide();
        const fresh = !this.visible;
        this._disconnect();
        this.owner = button;
        this._pinned = pinned;
        this._fill();
        if (!this.owner)
            return;
        button.app.connectObject('windows-changed', () => this._fill(), this);
        this.area.show();
        this._place();      // now with its styles
        Main.uiGroup.set_child_above_sibling(this.area, null);
        if (fresh) {
            const s = scaleFactor();
            this.actor.opacity = 0;
            this.actor.translation_y = 16 * s;
            this.actor.ease({opacity: 255, translation_y: 0, duration: 180,
                mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
        }
    }

    _fill() {
        const windows = this.owner?.windows ?? [];
        if (windows.length === 0) {
            this.hide();
            return;
        }
        windows.sort((a, b) => a.get_stable_sequence() - b.get_stable_sequence());
        this.actor.destroy_all_children();
        const s = scaleFactor();
        const {monitor} = this._bar;
        const room = monitor.width - 48 * s;
        const asList = windows.length * (THUMB_MIN_WIDTH + 20) * s > room;
        const each = Math.min(THUMB_MAX_WIDTH, room / s / windows.length - 20);
        this.cards = windows.map(w => new WindowCard(this, w, asList ? 0 : each));
        let box = this.actor;
        if (asList) {
            box = new St.BoxLayout({style_class: 'win11-preview-list', ...VERTICAL, x_expand: true});
            this.actor.add_child(glide(new St.ScrollView({hscrollbar_policy: St.PolicyType.NEVER, overlay_scrollbars: true,
                child: box, style: `max-height: ${Math.floor((this._bar.y - monitor.y) / s) - 40}px;`})));
        }
        this.cards.forEach(c => box.add_child(c));
        // Without its style a new box does not count the gaps between its rows.
        this.actor.ensure_style();
        box.ensure_style();
        this._place();
    }

    _place() {
        const s = scaleFactor();
        const {monitor} = this._bar;
        const [, width] = this.actor.get_preferred_width(-1);
        const [, height] = this.actor.get_preferred_height(width);
        const [x] = this.owner.get_transformed_position();
        const left = Math.clamp(x + (this.owner.width - width) / 2,
            monitor.x + 12 * s, monitor.x + monitor.width - width - 12 * s);
        this.area.set_position(Math.round(left), Math.round(this._bar.y - height - 12 * s));
        this.area.set_size(width, height + 12 * s);
    }

    keep() {
        this._cancelHide();
    }

    queueHide(delay = 260) {
        if (!this.visible || this._hideId)
            return;
        this._hideId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, delay, () => {
            this._hideId = 0;
            if (!this.area.hover && !this.owner?.hover)
                this.hide();
            return GLib.SOURCE_REMOVE;
        });
    }

    hide() {
        this._cancelHide();
        this._disconnect();
        this.owner = null;
        this._pinned = false;
        this.actor.remove_all_transitions();
        this.actor.set({opacity: 255, translation_y: 0});
        this.area.hide();
        this.cards = [];
        this.actor.destroy_all_children();
    }

    _disconnect() {
        this.owner?.app.disconnectObject(this);
    }

    _cancelHide() {
        if (this._hideId)
            GLib.source_remove(this._hideId);
        this._hideId = 0;
    }

    destroy() {
        this.hide();
        this.area.destroy();
    }
}

const WindowCard = GObject.registerClass(
class Win11WindowCard extends St.Button {
    _init(preview, window, maxWidth) {
        super._init({style_class: 'win11-window-card', reactive: true, track_hover: true, can_focus: true,
            button_mask: St.ButtonMask.ONE | St.ButtonMask.TWO | St.ButtonMask.THREE,
            accessible_name: window.title ?? ''});
        this._preview = preview;
        this._window = window;
        const box = new St.BoxLayout({...VERTICAL, x_expand: true});
        this.child = box;

        const header = new St.BoxLayout({style_class: 'win11-window-header', x_expand: true});
        const app = Shell.WindowTracker.get_default().get_window_app(window);
        if (app)
            header.add_child(app.create_icon_texture(16));
        const title = new St.Label({text: window.title ?? '', x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        title.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        header.add_child(title);
        const close = new St.Button({style_class: 'win11-window-close', reactive: true, track_hover: true,
            accessible_name: 'Close', y_align: Clutter.ActorAlign.CENTER,
            child: new St.Icon({gicon: preview._host.icon('close-symbolic'), style_class: 'win11-small-icon'})});
        close.visible = window.can_close();
        close.connect('clicked', () => window.delete(global.get_current_time()));
        header.add_child(close);
        // Only while the pointer or the keyboard is there, as in Windows.
        const shown = () => (close.opacity = this.hover || this.has_key_focus() ? 255 : 0);
        this.connect('notify::hover', shown);
        this.connect('key-focus-in', shown);
        this.connect('key-focus-out', shown);
        shown();
        box.add_child(header);

        if (maxWidth) {
            const picture = thumbnail(window, maxWidth);
            box.add_child(picture);
            box.width = picture.width;      // a long title is cut, instead of making the card wider
        } else {
            this.add_style_class_name('list');
            title.width = 300 * scaleFactor();
        }

        window.connectObject('notify::title', () => (title.text = window.title ?? ''), this);
        this.connect('clicked', (_b, button) => {
            if (button === Clutter.BUTTON_MIDDLE) {
                window.delete(global.get_current_time());
            } else if (button === Clutter.BUTTON_SECONDARY) {
                const [x, y] = global.get_pointer();
                preview.hide();
                Main.wm._windowMenuManager.showWindowMenuForWindow(window, 0, {x, y, width: 0, height: 0});
            } else {
                preview.hide();
                Main.activateWindow(window);
            }
        });
    }
});

// A live picture of the window without its shadow, scaled to fit.
function thumbnail(window, maxWidth) {
    const s = scaleFactor();
    const frame = window.get_frame_rect();
    const buffer = window.get_buffer_rect();
    const scale = Math.min(THUMB_HEIGHT * s / frame.height, maxWidth * s / frame.width, 1);
    const width = Math.round(frame.width * scale), height = Math.round(frame.height * scale);
    const holder = new St.Bin({style_class: 'win11-thumbnail', x_expand: true,
        x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER});
    holder.set_size(Math.max(width, THUMB_MIN_WIDTH * s), THUMB_HEIGHT * s);
    const clip = new Clutter.Actor({clip_to_allocation: true, width, height,
        x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER, x_expand: true, y_expand: true});
    const source = window.get_compositor_private();
    if (source) {
        const clone = new Clutter.Clone({source,
            x: Math.round((buffer.x - frame.x) * scale), y: Math.round((buffer.y - frame.y) * scale),
            width: Math.round(buffer.width * scale), height: Math.round(buffer.height * scale)});
        clip.add_child(clone);
    }
    holder.child = clip;
    return holder;
}
