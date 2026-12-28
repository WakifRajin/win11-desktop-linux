// Snapping windows as Windows 11 does: by dragging to an edge or to the bar at
// the top, from the maximize button, with Super+Z, and with Super and the arrows.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Mtk from 'gi://Mtk';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {isNative} from './nativeWindows.js';
import {isPicker} from './pickers.js';
import {scaleFactor} from './flyout.js';
import {usableWindows} from './pictures.js';
import {accelerator} from './borrow.js';
import {SnapAssist} from './snapAssist.js';
import {beginGrab, maximize, maximizedIn, PointerWatch, unmaximize} from './versions.js';
import {BOTTOM, contains, HALVES, LayoutsPanel, LEFT, maximizeButton, overlap, QUARTERS, rectOf, RIGHT, same,
    STACKED, TOP} from './snapLayouts.js';

const HOVER_DELAY = 450;
const LEAVE_DELAY = 280;
const FRAME = 16;
const SMALLEST = 0.12;      // no part of a layout gets narrower than this by dragging a border
const MAXIMIZE = 'maximize';

const MOVES = [Meta.GrabOp.MOVING, Meta.GrabOp.MOVING_UNCONSTRAINED, Meta.GrabOp.KEYBOARD_MOVING];
// Which sides of a window each kind of resizing moves: [left, top, right, bottom]
const SIDES = new Map([
    [Meta.GrabOp.RESIZING_W, [1, 0, 0, 0]], [Meta.GrabOp.RESIZING_E, [0, 0, 1, 0]],
    [Meta.GrabOp.RESIZING_N, [0, 1, 0, 0]], [Meta.GrabOp.RESIZING_S, [0, 0, 0, 1]],
    [Meta.GrabOp.RESIZING_NW, [1, 1, 0, 0]], [Meta.GrabOp.RESIZING_NE, [0, 1, 1, 0]],
    [Meta.GrabOp.RESIZING_SW, [1, 0, 0, 1]], [Meta.GrabOp.RESIZING_SE, [0, 0, 1, 1]],
]);

const isMaximized = w => maximizedIn(w) === Meta.MaximizeFlags.BOTH;
// While a window is maximized, GNOME says that it has a fixed size.
export const hasSizes = w => isMaximized(w) ? w.can_maximize() : w.allows_resize();
const canSnap = w => w && w.get_window_type() === Meta.WindowType.NORMAL && w.allows_move() && hasSizes(w) &&
    !w.is_fullscreen() && !w.skip_taskbar && !isPicker(w) && !w.is_attached_dialog() && !(isNative(w) && w.get_transient_for());

// GNOME's own shortcuts for what the snap keys do. They would be left out while Start or a menu is open.
const GNOME_KEYS = {
    'org.gnome.mutter.keybindings': ['toggle-tiled-left', 'toggle-tiled-right'],
    'org.gnome.desktop.wm.keybindings': ['maximize', 'unmaximize'],
};
export const BORROWS = ['org.gnome.mutter edge-tiling',
    ...Object.entries(GNOME_KEYS).flatMap(([schema, names]) => names.map(name => `${schema} ${name}`))];

export class Snap {
    constructor(host) {
        this._host = host;
        this._settings = host.settings;
        this._states = new Map();       // window: {zone, group, monitor, before}
        this.groups = [];               // {layout, monitor, windows}
        this._timers = new Set();
        this._wm = new Gio.Settings({schema_id: 'org.gnome.desktop.wm.preferences'});

        // Otherwise two things would answer to the edges of the screen.
        host.borrowed.set('org.gnome.mutter', 'edge-tiling', new GLib.Variant('b', false));
        this._bindKeys();
        global.display.connectObject(
            'grab-op-begin', (_d, window, op) => this._onGrab(window, op),
            'grab-op-end', () => this._onRelease(),
            // On X11 the panel itself takes the focus when it is opened with the keys.
            'notify::focus-window', () => this._modalPanel || this._opening || this._closePanel(), this);
        Main.layoutManager.connectObject('monitors-changed', () => this._refit(true), this);
        global.display.connectObject('workareas-changed', () => this._refit(), this);
        this._watch = new PointerWatch(60, (x, y) => this._onPointer(x, y));
    }

    // -- places -----------------------------------------------------------------

    _area(monitor) {
        return global.workspace_manager.get_active_workspace().get_work_area_for_monitor(monitor);
    }

    stateOf(window) {
        return this._states.get(window) ?? null;
    }

    // The windows snapped side by side with this one, when there are any.
    groupOf(window) {
        const group = this._states.get(window)?.group;
        return group && group.windows.length > 1 ? group : null;
    }

    snap(window, zone, layout = null, {monitor = window.get_monitor(), assist = true, group = null} = {}) {
        if (!canSnap(window))
            return;
        const from = window.get_frame_rect();
        const old = this._states.get(window);
        const before = old?.before ?? null;
        this._forget(window);
        const slide = this._picture(window, from);
        if (window.minimized) {
            Main.wm.skipNextEffect(window.get_compositor_private());
            window.unminimize();
        }
        if (maximizedIn(window)) {
            Main.wm.skipNextEffect(window.get_compositor_private());
            unmaximize(window);
        }
        const free = window.get_frame_rect();
        const rect = rectOf(zone, this._area(monitor));
        this._place(window, rect, monitor);
        slide(rect);

        group ??= this._joinable(window, zone, monitor) ?? {layout: layout ?? [zone], monitor, windows: []};
        if (layout)
            group.layout = layout;
        // Whoever was there is now underneath, and out of the group.
        group.windows.filter(w => overlap(this._states.get(w).zone, zone)).forEach(w => this._leave(w));
        group.windows.push(window);
        if (!this.groups.includes(group))
            this.groups.push(group);
        this._states.set(window, {zone, group, monitor, rect,
            before: before ?? {x: free.x, y: free.y, width: free.width, height: free.height}});
        window.connectObject(
            'unmanaging', () => this._forget(window),
            'workspace-changed', () => this._leave(window),
            'notify::minimized', () => window.minimized && this._leave(window), this);
        if (assist && this._settings.get_boolean('snap-suggest'))
            this._assistSoon(window, group);
    }

    _place(window, rect, monitor) {
        if (window.get_monitor() !== monitor)
            window.move_to_monitor(monitor);
        // Some terminals only do one of the two at a time.
        window.move_frame(true, rect.x, rect.y);
        window.move_resize_frame(true, rect.x, rect.y, rect.width, rect.height);
    }

    // The group lying right under this window, if it has room for this place.
    _joinable(window, zone, monitor) {
        const stack = global.display.sort_windows_by_stacking(
            global.workspace_manager.get_active_workspace().list_windows()
                .filter(w => w !== window && !w.minimized && !w.skip_taskbar && !isPicker(w) && w.get_monitor() === monitor));
        const group = this._states.get(stack.at(-1))?.group;
        return group?.windows.some(w => !overlap(this._states.get(w).zone, zone)) ? group : null;
    }

    // Out of the group but still in its place, so that it can go back to its size.
    _leave(window) {
        const state = this._states.get(window);
        if (!state?.group)
            return;
        const {group} = state;
        group.windows = group.windows.filter(w => w !== window);
        if (group.windows.length === 0)
            this.groups = this.groups.filter(g => g !== group);
        state.group = {layout: group.layout, monitor: group.monitor, windows: [window]};
    }

    _forget(window) {
        const state = this._states.get(window);
        if (!state)
            return;
        this._leave(window);
        this._states.delete(window);
        window.disconnectObject(this);
    }

    // Back to the size and place from before.
    restore(window, {animate = true} = {}) {
        const state = this._states.get(window);
        if (!state)
            return;
        const slide = animate ? this._picture(window, window.get_frame_rect()) : () => {};
        this._forget(window);
        const before = this._here(state.before, state.monitor);
        window.move_resize_frame(true, before.x, before.y, before.width, before.height);
        slide(before);
    }

    // The size and place from before, at the same spot of the display the window is on by now.
    _here(before, monitor) {
        const at = global.display.get_monitor_index_for_rect(new Mtk.Rectangle(before));
        if (at === monitor || at < 0 || monitor >= global.display.get_n_monitors())
            return before;
        const from = this._area(at), to = this._area(monitor);
        const width = Math.min(before.width, to.width), height = Math.min(before.height, to.height);
        return {width, height,
            x: Math.clamp(to.x + before.x - from.x, to.x, to.x + to.width - width),
            y: Math.clamp(to.y + before.y - from.y, to.y, to.y + to.height - height)};
    }

    // The screen or its work area changed.
    _refit(displays = false) {
        this._renumbered ||= displays;
        this._closePanel();
        this._assist?.destroy();
        this._later('refit', 400, () => {
            const count = global.display.get_n_monitors();
            if (this._renumbered) {     // they are known by number, and GNOME has put the windows where they belong
                for (const [window, state] of this._states)
                    state.monitor = state.group.monitor = window.get_monitor();
            }
            this._renumbered = false;
            for (const [window, state] of this._states) {
                if (state.monitor < 0 || state.monitor >= count || isMaximized(window)) {
                    this._leave(window);
                    continue;
                }
                const rect = rectOf(state.zone, this._area(state.monitor));
                if (Object.keys(rect).some(k => rect[k] !== state.rect[k])) {
                    state.rect = rect;
                    this._place(window, rect, state.monitor);
                }
            }
        });
    }

    // A picture of the window as it was melts into the window as it will be.
    _picture(window, from) {
        const actor = window.get_compositor_private();
        if (!actor?.visible || window.minimized || !St.Settings.get().enable_animations || from.width <= 0)
            return () => {};
        let picture = null;
        try {
            picture = new St.Widget({content: actor.paint_to_content(from),
                x: from.x, y: from.y, width: from.width, height: from.height});
        } catch {
            return () => {};
        }
        global.window_group.add_child(picture);
        return to => {
            const settle = {duration: 220, mode: Clutter.AnimationMode.EASE_OUT_CUBIC};
            const done = () => {
                actor.set({scale_x: 1, scale_y: 1, translation_x: 0, translation_y: 0});
            };
            actor.set_pivot_point(0, 0);
            actor.remove_all_transitions();
            // The window has its new place already, so it starts squeezed into the old one.
            actor.set({
                translation_x: from.x - to.x, translation_y: from.y - to.y,
                scale_x: from.width / to.width, scale_y: from.height / to.height,
            });
            actor.ease({scale_x: 1, scale_y: 1, translation_x: 0, translation_y: 0, ...settle, onStopped: done});
            picture.ease({x: to.x, y: to.y, width: to.width, height: to.height, ...settle});
            picture.ease_property('opacity', 0, {duration: 180, delay: 40, mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                onStopped: () => picture.destroy()});
        };
    }

    // -- timers -------------------------------------------------------------------

    _later(name, ms, fn) {
        this._cancel(name);
        this[`_${name}Id`] = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            if (fn() === true)
                return GLib.SOURCE_CONTINUE;
            this[`_${name}Id`] = 0;
            return GLib.SOURCE_REMOVE;
        });
        this._timers.add(name);
    }

    _cancel(name) {
        if (this[`_${name}Id`])
            GLib.source_remove(this[`_${name}Id`]);
        this[`_${name}Id`] = 0;
    }

    // -- suggestions for the rest ----------------------------------------------------

    _assistSoon(window, group) {
        let left = 100;
        // Not while Super is still down: more arrows may follow.
        this._later('assist', 60, () => {
            const mods = global.get_pointer()[2];
            if (mods & (Clutter.ModifierType.MOD4_MASK | Clutter.ModifierType.SUPER_MASK) && --left > 0)
                return true;
            if (left === 99)        // released already: let the window arrive first
                this._later('assist', 180, () => this._suggest(window, group));
            else
                this._suggest(window, group);
            return false;
        });
    }

    _suggest(window, group) {
        if (Main.modalCount > 0 || !this._states.has(window) || !group.windows.includes(window))
            return;
        const taken = group.windows.map(w => this._states.get(w).zone);
        const free = group.layout.find(z => !taken.some(t => overlap(t, z)));
        const others = usableWindows(global.workspace_manager.get_active_workspace())
            .filter(w => !group.windows.includes(w) && canSnap(w));
        if (!free || others.length === 0)
            return;
        this._assist = new SnapAssist(this._host, rectOf(free, this._area(group.monitor)), others, picked => {
            this._assist = null;
            if (!picked)
                return;
            this.snap(picked, free, null, {monitor: group.monitor, group});
            Main.activateWindow(picked);
        });
    }

    // -- keyboard -----------------------------------------------------------------------

    _bindKeys() {
        const mode = Shell.ActionMode.NORMAL;
        const own = {
            'snap-left': () => this.step(-1, 0), 'snap-right': () => this.step(1, 0),
            'snap-up': () => this.step(0, -1), 'snap-down': () => this.step(0, 1),
            'snap-top-half': () => this._half(TOP), 'snap-bottom-half': () => this._half(BOTTOM),
            'snap-layouts': () => this._openWithKeys(),
        };
        this._keys = Object.keys(own);
        for (const [name, fn] of Object.entries(own))
            Main.wm.addKeybinding(name, this._settings, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT, mode, fn);
        // GNOME may answer to the same keys first; then it does the same as ours.
        this._taken = {
            'toggle-tiled-left': own['snap-left'], 'toggle-tiled-right': own['snap-right'],
            'maximize': own['snap-up'], 'unmaximize': own['snap-down'],
        };
        for (const [name, fn] of Object.entries(this._taken))
            Main.wm.setCustomKeybindingHandler(name, mode, fn);
        const {borrowed} = this._host, mine = new Set(this._keys.flatMap(name => this._settings.get_strv(name)).map(accelerator));
        this._gnomeKeys = Object.entries(GNOME_KEYS).map(([schema, names]) => {
            const keys = new Gio.Settings({schema_id: schema});
            for (const name of names) {
                borrowed.takeKeys(schema, name, mine);
                // A tiling extension that steps aside puts them back a moment later.
                const id = keys.connect(`changed::${name}`, () => {
                    if (!keys.get_strv(name).some(k => mine.has(accelerator(k))))
                        return;
                    keys.disconnect(id);
                    borrowed.takeKeys(schema, name, mine);
                });
            }
            return keys;
        });
    }

    _half(zone) {
        const window = global.display.focus_window;
        if (window)
            this.snap(window, zone, STACKED);
    }

    // One press of Super and an arrow.
    step(dx, dy) {
        const window = global.display.focus_window;
        if (!window || window.is_fullscreen())
            return;
        this._closePanel();
        this._cancel('assist');
        const state = isMaximized(window) ? null : this._states.get(window);
        if (dy && !state) {
            if (dy < 0 && !isMaximized(window) && window.can_maximize())
                maximize(window);
            else if (dy > 0 && isMaximized(window))
                unmaximize(window);
            else if (dy > 0 && window.can_minimize())
                window.minimize();
            return;
        }
        if (!canSnap(window))
            return;
        const [x, y, w, h] = state?.zone ?? [0, 0, 1, 1];
        const column = w > 0.99 ? 0 : x + w / 2 < 0.5 ? -1 : 1;
        const row = h > 0.99 ? 0 : y + h / 2 < 0.5 ? -1 : 1;
        if (dx) {
            if (state && column === dx) {
                // On to the next display, or round to the other side.
                const next = this._neighbour(window.get_monitor(), dx);
                this._to(window, -dx, row, next ?? window.get_monitor());
            } else if (state && column === -dx && row === 0) {
                this.restore(window);
            } else {
                this._to(window, dx, row);
            }
        } else if (column === 0) {
            if (row === dy)
                dy < 0 ? this._maximize(window) : window.minimize();
            else
                this.restore(window);
        } else if (row === dy) {
            dy < 0 ? this._maximize(window) : window.minimize();
        } else {
            this._to(window, column, row === 0 ? dy : 0);
        }
    }

    _to(window, column, row, monitor = window.get_monitor()) {
        if (row === 0)
            this.snap(window, column < 0 ? LEFT : RIGHT, HALVES, {monitor});
        else
            this.snap(window, QUARTERS[(row < 0 ? 0 : 2) + (column < 0 ? 0 : 1)], QUARTERS, {monitor});
    }

    _neighbour(monitor, dx) {
        const index = global.display.get_monitor_neighbor_index(monitor,
            dx < 0 ? Meta.DisplayDirection.LEFT : Meta.DisplayDirection.RIGHT);
        return index >= 0 ? index : null;
    }

    _maximize(window) {
        // Its size from before snapping is the one to come back to.
        const state = this._states.get(window);
        this._forget(window);
        if (state) {
            const before = this._here(state.before, state.monitor);
            Main.wm.skipNextEffect(window.get_compositor_private());
            window.move_resize_frame(true, before.x, before.y, before.width, before.height);
        }
        maximize(window);
    }

    // -- the panel at the maximize button ----------------------------------------------------

    _onPointer(x, y) {
        if (this._drag || this._modalPanel || !this._settings.get_boolean('snap-hover-maximize'))
            return;
        if (this._panel) {
            const near = contains(this._anchor, x, y, 6 * scaleFactor()) ||
                contains(this._panel.box, x, y, 14 * scaleFactor());
            if (near)
                this._cancel('leave');
            else if (!this._leaveId)
                this._later('leave', LEAVE_DELAY, () => this._closePanel());
            return;
        }
        if (Main.modalCount > 0 || Main.overview.visible) {
            this._cancel('hover');
            return;
        }
        const window = global.display.focus_window;
        const spot = canSnap(window) && window.can_maximize() && window.get_compositor_private() &&
            contains(window.get_frame_rect(), x, y) ? maximizeButton(window, this._wm.get_string('button-layout')) : null;
        if (!spot || !contains(spot, x, y)) {
            this._cancel('hover');
            this._clicked = false;
            return;
        }
        if (this._hoverId || this._clicked)
            return;
        this._later('hover', HOVER_DELAY, () => {
            const [px, py, mods] = global.get_pointer();
            if (mods & Clutter.ModifierType.BUTTON1_MASK) {
                this._clicked = true;       // pressing the button is not asking for the panel
                return;
            }
            const now = window === global.display.focus_window &&
                maximizeButton(window, this._wm.get_string('button-layout'));
            if (now && contains(now, px, py) && Main.modalCount === 0)
                this._openPanel(window, now);
        });
    }

    _openPanel(window, spot, {numbers = false} = {}) {
        this._closePanel();
        const monitor = Main.layoutManager.monitors[window.get_monitor()];
        const state = this._states.get(window);
        this._anchor = spot;
        this._panel = new LayoutsPanel(this._host, this._area(monitor.index), {numbers,
            current: state && {zone: state.zone, layout: state.group.layout},
            onPick: (zone, layout) => {
                this._closePanel();
                this.snap(window, zone, layout);
            }});
        Main.layoutManager.addTopChrome(this._panel.actor);
        this._panel.show(spot.x + spot.width / 2, spot.y + spot.height + 2 * scaleFactor(), monitor);
        this._size = window.connect('size-changed', () => this._closePanel());
        this._panelWindow = window;
    }

    _openWithKeys() {
        const window = global.display.focus_window;
        if (this._panel) {
            this._closePanel();
            return;
        }
        if (!canSnap(window) || Main.modalCount > 0)
            return;
        const frame = window.get_frame_rect(), s = scaleFactor();
        const spot = maximizeButton(window, this._wm.get_string('button-layout')) ??
            {x: frame.x + frame.width / 2, y: frame.y, width: 0, height: 40 * s};
        this._openPanel(window, spot, {numbers: true});
        const {actor} = this._panel;
        this._opening = true;
        this._modalPanel = Main.pushModal(actor);
        this._opening = false;
        actor.connect('captured-event', (_a, event) => {
            const type = event.type();
            if (type === Clutter.EventType.BUTTON_PRESS && !actor.contains(global.stage.get_event_actor(event))) {
                this._closePanel();
                return Clutter.EVENT_STOP;
            }
            if (type !== Clutter.EventType.KEY_PRESS)
                return Clutter.EVENT_PROPAGATE;
            const key = event.get_key_symbol();
            if (event.get_flags() & Clutter.EventFlags.FLAG_REPEATED)
                return Clutter.EVENT_STOP;
            if (!this._panel.onKey(key) && (key === Clutter.KEY_Escape || key === Clutter.KEY_z))
                this._closePanel();
            return Clutter.EVENT_STOP;
        });
    }

    _closePanel() {
        this._cancel('leave');
        this._cancel('hover');
        if (this._modalPanel)
            Main.popModal(this._modalPanel);
        this._modalPanel = null;
        if (this._size)
            this._panelWindow.disconnect(this._size);
        this._size = 0;
        this._panelWindow = null;
        const panel = this._panel;
        this._panel = null;
        panel?.destroy();
    }

    // -- dragging -------------------------------------------------------------------------------

    _onGrab(window, op) {
        op &= ~Meta.GrabOp.WINDOW_FLAG_UNCONSTRAINED;
        this._closePanel();
        this._assist?.destroy();
        this._cancel('assist');
        if (!window || this._drag)
            return;
        if (MOVES.includes(op)) {
            const [x, y] = global.get_pointer();
            this._drag = {window, op, x, y, frame: window.get_frame_rect(), target: null};
            this._later('drag', FRAME, () => this._onDrag());
        } else if (SIDES.has(op)) {
            this._startResize(window, SIDES.get(op));
        }
    }

    _onDrag() {
        const drag = this._drag;
        if (!drag || !drag.window.get_compositor_private())
            return false;
        const s = scaleFactor();
        const [x, y] = global.get_pointer();
        if (!drag.moved) {
            if (Math.hypot(x - drag.x, y - drag.y) < 8 * s)
                return true;
            drag.moved = true;
            this._pullLoose(drag, x, y);
        }
        if (drag.op === Meta.GrabOp.KEYBOARD_MOVING || !canSnap(drag.window))
            return true;
        const monitor = global.display.get_current_monitor();
        const area = this._area(monitor);
        const screen = Main.layoutManager.monitors[monitor];
        if (!screen)
            return true;
        const target = this._topBar(drag, x, y, monitor, area, screen) ?? this._edge(x, y, area, screen, monitor);
        if (target?.key !== drag.target?.key) {
            drag.target = target;
            this._preview(target?.rect, drag.window);
        }
        return true;
    }

    // Dragging a snapped window away gives it its own size back, under the pointer.
    _pullLoose(drag, x, y) {
        const state = this._states.get(drag.window);
        if (!state || isMaximized(drag.window))
            return;
        const {before} = state, {frame, window} = drag;
        this._forget(window);
        const along = Math.clamp((drag.x - frame.x) / frame.width, 0, 1);
        const left = Math.round(x - before.width * along), top = Math.round(y - (drag.y - frame.y));
        this._regrab(drag, () => window.move_resize_frame(true, left, top, before.width, before.height));
    }

    // Mutter remembers where the drag began and with which size, so it has to begin again.
    _regrab(drag, change) {
        const {window, op} = drag;
        change();
        this._again = true;
        beginGrab(window, op);
        this._again = false;
    }

    _edge(x, y, area, screen, monitor) {
        const near = 3 * scaleFactor(), corner = Math.round(screen.height * 0.13);
        const left = x <= screen.x + near, right = x >= screen.x + screen.width - 1 - near;
        const make = (zone, layout) => ({zone, layout, monitor, rect: zone === MAXIMIZE ? area : rectOf(zone, area), key: `${monitor} ${zone}`});
        if (left || right) {
            const column = right ? 1 : 0;
            if (y < screen.y + corner)
                return make(QUARTERS[column], QUARTERS);
            if (y > screen.y + screen.height - corner)
                return make(QUARTERS[2 + column], QUARTERS);
            return make(right ? RIGHT : LEFT, HALVES);
        }
        return y <= screen.y + near ? make(MAXIMIZE, null) : null;
    }

    // A handle peeks in from the top of the screen; on it are all the layouts.
    _topBar(drag, x, y, monitor, area, screen) {
        if (!this._settings.get_boolean('snap-drag-top'))
            return null;
        const s = scaleFactor(), middle = screen.x + screen.width / 2;
        const close = y < screen.y + screen.height * 0.22 && Math.abs(x - middle) < screen.width * 0.3;
        const bar = this._bar;
        if (bar && bar.monitor !== monitor)
            this._dropBar();
        if (!this._bar && close) {
            const handle = new St.Widget({style_class: 'win11-snap-handle', width: 132 * s, height: 14 * s,
                x: Math.round(middle - 66 * s), y: screen.y});
            handle.add_child(new St.Widget({style_class: 'win11-snap-handle-line', width: 44 * s, height: 4 * s, x: 44 * s, y: 5 * s}));
            this._host.theme.track(handle);
            Main.uiGroup.add_child(handle);
            handle.translation_y = -16 * s;
            handle.ease({translation_y: 0, duration: 167, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
            this._bar = {monitor, handle, panel: null};
        } else if (this._bar && !close && !this._bar.panel) {
            this._dropBar();
        }
        if (!this._bar)
            return null;
        if (!this._bar.panel) {
            if (y > screen.y + 44 * s || Math.abs(x - middle) > 110 * s)
                return null;
            const panel = this._bar.panel = new LayoutsPanel(this._host, area, {inOneRow: true, onPick: () => {}});
            Main.uiGroup.add_child(panel.actor);
            panel.show(middle, screen.y + 8 * s, screen, -24);
            this._bar.handle.hide();
        }
        const {panel} = this._bar;
        if (!contains(panel.box, x, y, 36 * s)) {
            this._dropBar();
            return null;
        }
        const entry = panel.zoneAt(x, y);
        panel.light(entry);
        if (!entry) {
            // Over the panel, the edge above it does not count.
            return contains(panel.box, x, y) ? {zone: null, key: 'panel'} : null;
        }
        return {...entry, monitor, rect: rectOf(entry.zone, area), key: `bar ${monitor} ${entry.tile} ${entry.zone}`};
    }

    _dropBar() {
        this._bar?.panel?.destroy();
        const handle = this._bar?.handle;
        this._bar = null;
        handle?.ease({translation_y: -16 * scaleFactor(), duration: 120, mode: Clutter.AnimationMode.EASE_IN_QUAD,
            onStopped: () => handle.destroy()});
    }

    // Glass where the window will go, growing out of the window.
    _preview(rect, window) {
        const s = scaleFactor();
        if (!rect) {
            const glass = this._glass;
            this._glass = null;
            glass?.ease({opacity: 0, duration: 120, mode: Clutter.AnimationMode.EASE_OUT_QUAD, onStopped: () => glass.destroy()});
            return;
        }
        const inside = {x: rect.x + 6 * s, y: rect.y + 6 * s, width: rect.width - 12 * s, height: rect.height - 12 * s};
        if (!this._glass) {
            this._glass = new St.Widget({style_class: 'win11-snap-preview', opacity: 0});
            const from = window.get_frame_rect();
            this._glass.set({x: from.x, y: from.y, width: from.width, height: from.height});
            this._host.theme.track(this._glass);
            global.window_group.add_child(this._glass);
        }
        const actor = window.get_compositor_private();
        if (actor?.get_parent() === global.window_group)
            global.window_group.set_child_below_sibling(this._glass, actor);
        this._glass.ease({...inside, opacity: 255, duration: 180, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
    }

    _onRelease() {
        if (this._again)
            return;
        if (this._resize) {
            this._endResize();
            return;
        }
        const drag = this._drag;
        if (!drag)
            return;
        this._cancel('drag');
        this._drag = null;
        this._dropBar();
        this._preview(null);
        // Escape ends a drag with the button still down.
        const cancelled = global.get_pointer()[2] & Clutter.ModifierType.BUTTON1_MASK && drag.op !== Meta.GrabOp.KEYBOARD_MOVING;
        const {target, window} = drag;
        if (!target?.zone || cancelled || !window.get_compositor_private())
            return;
        // Mutter still has to finish the drag itself.
        this._later('drop', 0, () => {
            if (!window.get_compositor_private())
                return;
            // Where it was picked up is where it goes back to.
            const {x, y, width, height} = window.get_frame_rect();
            const before = {x, y: Math.max(y, this._area(target.monitor).y), width, height};
            if (target.zone === MAXIMIZE) {
                if (window.get_monitor() !== target.monitor)
                    window.move_to_monitor(target.monitor);
                maximize(window);
            } else {
                this.snap(window, target.zone, target.layout, {monitor: target.monitor});
                const state = this._states.get(window);
                if (state)
                    state.before = before;
            }
        });
    }

    // -- one border for the windows on both sides of it ----------------------------------------------

    _startResize(window, sides) {
        const group = this.groupOf(window);
        const state = this._states.get(window);
        if (!state)
            return;
        if (!group) {
            this._leave(window);
            this._resize = {window, alone: true};
            return;
        }
        const area = this._area(group.monitor), [x, y, w, h] = state.zone;
        this._resize = {window, group, area, zone: state.zone,
            sides, edges: [x, y, x + w, y + h],
            others: group.windows.filter(o => o !== window).map(o => {
                const [ox, oy, ow, oh] = this._states.get(o).zone;
                return {window: o, edges: [ox, oy, ox + ow, oy + oh]};
            })};
        this._later('resize', 2 * FRAME, () => {
            this._shareBorder();
            return true;
        });
    }

    _shareBorder() {
        const {window, area, sides, edges, others} = this._resize;
        const f = window.get_frame_rect();
        const now = [(f.x - area.x) / area.width, (f.y - area.y) / area.height,
            (f.x + f.width - area.x) / area.width, (f.y + f.height - area.y) / area.height];
        const moved = [0, 1, 2, 3].filter(i => sides[i] && Math.abs(now[i] - edges[i]) > 0.001);
        if (moved.length === 0 && !this._resize.dirty)
            return;
        this._resize.dirty = true;
        for (const other of others) {
            const next = [...other.edges];
            for (const i of [0, 1, 2, 3].filter(k => sides[k])) {
                const axis = i % 2;
                for (const k of [axis, axis + 2]) {
                    if (Math.abs(other.edges[k] - edges[i]) < 0.01)
                        next[k] = now[i];
                }
            }
            if (next[2] - next[0] < SMALLEST || next[3] - next[1] < SMALLEST)
                continue;
            const zone = [next[0], next[1], next[2] - next[0], next[3] - next[1]];
            const state = this._states.get(other.window);
            if (!state || same(zone, state.zone) && zone.every((v, i) => Math.abs(v - state.zone[i]) < 0.0004))
                continue;
            state.zone = zone;
            state.rect = rectOf(zone, area);
            this._place(other.window, state.rect, state.monitor);
        }
        const mine = this._states.get(window);
        if (mine) {
            mine.zone = [now[0], now[1], now[2] - now[0], now[3] - now[1]];
            mine.rect = {x: f.x, y: f.y, width: f.width, height: f.height};
        }
    }

    _endResize() {
        this._cancel('resize');
        const resize = this._resize;
        if (!resize.alone && resize.window.get_compositor_private()) {
            this._shareBorder();
            const {group} = resize;
            // The next window for a free place gets what is left of it.
            group.layout = group.windows.map(w => this._states.get(w).zone).concat(
                group.layout.filter(z => !group.windows.some(w => overlap(this._states.get(w).zone, z))));
        }
        this._resize = null;
    }

    // Brings a group back with every window where it was.
    raiseGroup(group) {
        const time = global.get_current_time();
        const stack = global.display.sort_windows_by_stacking(group.windows);
        stack.forEach(w => {
            if (w.minimized)
                w.unminimize();
            w.raise();
        });
        stack.at(-1)?.activate(time);
    }

    destroy() {
        this._closePanel();
        this._assist?.destroy();
        this._dropBar();
        this._preview(null);
        this._timers.forEach(name => this._cancel(name));
        this._watch.remove();
        this._gnomeKeys.forEach(keys => keys.run_dispose());
        this._gnomeKeys = [];
        this._keys.forEach(name => Main.wm.removeKeybinding(name));
        Object.keys(this._taken).forEach(name => Meta.keybindings_set_custom_handler(name, null));
        global.display.disconnectObject(this);
        Main.layoutManager.disconnectObject(this);
        [...this._states.keys()].forEach(w => w.disconnectObject(this));
        this._states.clear();
        this.groups = [];
        this._drag = this._resize = null;
    }
}
