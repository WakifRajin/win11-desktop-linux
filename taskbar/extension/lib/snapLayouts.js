// The snap layouts, and the little panel to pick a place from.
import Clutter from 'gi://Clutter';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {scaleFactor} from './flyout.js';

const third = 1 / 3;
// Places are [x, y, width, height] as parts of the screen.
export const LEFT = [0, 0, 0.5, 1], RIGHT = [0.5, 0, 0.5, 1];
export const TOP = [0, 0, 1, 0.5], BOTTOM = [0, 0.5, 1, 0.5];
export const HALVES = [LEFT, RIGHT];
export const STACKED = [TOP, BOTTOM];
export const QUARTERS = [[0, 0, 0.5, 0.5], [0.5, 0, 0.5, 0.5], [0, 0.5, 0.5, 0.5], [0.5, 0.5, 0.5, 0.5]];

const WIDE = [
    HALVES,
    [[0, 0, 2 * third, 1], [2 * third, 0, third, 1]],
    [[0, 0, third, 1], [third, 0, third, 1], [2 * third, 0, third, 1]],
    [LEFT, [0.5, 0, 0.5, 0.5], [0.5, 0.5, 0.5, 0.5]],
    QUARTERS,
    [[0, 0, 0.25, 1], [0.25, 0, 0.5, 1], [0.75, 0, 0.25, 1]],
];
// Three columns are too narrow to use here, so Windows leaves them out too.
const USUAL = [WIDE[0], WIDE[1], WIDE[3], WIDE[4]];
const TALL = [
    STACKED,
    [[0, 0, 1, 2 * third], [0, 2 * third, 1, third]],
    [[0, 0, 1, third], [0, third, 1, third], [0, 2 * third, 1, third]],
    [TOP, [0, 0.5, 0.5, 0.5], [0.5, 0.5, 0.5, 0.5]],
];

export function layoutsFor(area) {
    if (area.height > area.width)
        return TALL;
    return area.width / scaleFactor() >= 1920 ? WIDE : USUAL;
}

export function rectOf(zone, area) {
    const [x, y, w, h] = zone;
    const x1 = Math.round(area.x + area.width * x), x2 = Math.round(area.x + area.width * (x + w));
    const y1 = Math.round(area.y + area.height * y), y2 = Math.round(area.y + area.height * (y + h));
    return {x: x1, y: y1, width: x2 - x1, height: y2 - y1};
}

const EPSILON = 0.01;
export const same = (a, b) => a.every((v, i) => Math.abs(v - b[i]) < EPSILON);
export const overlap = (a, b) =>
    a[0] + EPSILON < b[0] + b[2] && b[0] + EPSILON < a[0] + a[2] &&
    a[1] + EPSILON < b[1] + b[3] && b[1] + EPSILON < a[1] + a[3];

export const contains = (r, x, y, by = 0) =>
    x >= r.x - by && y >= r.y - by && x < r.x + r.width + by && y < r.y + r.height + by;

export function boxOf(actor) {
    const [x, y] = actor.get_transformed_position();
    const [width, height] = actor.get_transformed_size();
    return {x, y, width, height};
}

const MINI = 92;
const GAP = 3;

export class LayoutsPanel {
    // onPick(zone, layout)
    constructor(host, area, {inOneRow = false, numbers = false, current = null, onPick}) {
        const s = scaleFactor();
        const layouts = layoutsFor(area);
        this._onPick = onPick;
        this.zones = [];        // {button, zone, layout, number}
        this._lit = null;
        this._typed = -1;
        this.actor = new St.Widget({style_class: 'win11-flyout win11-snap-panel', reactive: true, track_hover: true,
            layout_manager: new Clutter.GridLayout({
                column_spacing: 12 * s, row_spacing: 12 * s}), accessible_name: 'Snap layouts'});
        host.theme.track(this.actor);
        host.acrylic?.behind(this.actor);
        const columns = inOneRow ? layouts.length : layouts.length > 4 ? 3 : 2;
        const portrait = area.height > area.width;
        const width = (portrait ? 58 : MINI) * s, height = (portrait ? 92 : 62) * s;
        this.tiles = layouts.map((layout, n) => {
            const tile = new St.Widget({style_class: 'win11-snap-layout', width, height});
            for (const [k, zone] of layout.entries()) {
                const r = rectOf(zone, {x: 0, y: 0, width: width + GAP * s, height: height + GAP * s});
                const ends = [zone[0] < EPSILON, zone[1] < EPSILON, zone[0] + zone[2] > 1 - EPSILON, zone[1] + zone[3] > 1 - EPSILON];
                const round = (a, b) => ends[a] && ends[b] ? 6 : 2;
                const button = new St.Button({style_class: 'win11-snap-zone', reactive: true, track_hover: true, can_focus: true,
                    accessible_name: `Layout ${n + 1}, place ${k + 1}`,
                    style: `border-radius: ${round(0, 1)}px ${round(2, 1)}px ${round(2, 3)}px ${round(0, 3)}px;`,
                    x: r.x, y: r.y, width: r.width - GAP * s, height: r.height - GAP * s,
                    child: new St.Label({text: numbers ? `${k + 1}` : '', opacity: 0,
                        x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER})});
                if (current && current.layout === layout && same(current.zone, zone))
                    button.add_style_class_name('current');
                button.connect('clicked', () => this._onPick(zone, layout));
                tile.add_child(button);
                this.zones.push({button, zone, layout, tile: n});
            }
            if (numbers) {
                const badge = new St.Label({style_class: 'win11-snap-number', text: `${n + 1}`});
                tile.add_child(badge);
                tile.badge = badge;
            }
            this.actor.layout_manager.attach(tile, n % columns, Math.floor(n / columns), 1, 1);
            return tile;
        });
    }

    // While a window is dragged the pointer belongs to it, so the panel is told where it is.
    zoneAt(x, y) {
        return this.zones.find(z => contains(boxOf(z.button), x, y, 2 * scaleFactor())) ?? null;
    }

    light(entry) {
        if (entry === this._lit)
            return;
        this._lit?.button.remove_style_class_name('lit');
        entry?.button.add_style_class_name('lit');
        this._lit = entry;
    }

    // First the number of a layout, then of a place in it.
    onKey(key) {
        const digit = key >= Clutter.KEY_1 && key <= Clutter.KEY_9 ? key - Clutter.KEY_1
            : key >= Clutter.KEY_KP_1 && key <= Clutter.KEY_KP_9 ? key - Clutter.KEY_KP_1 : -1;
        if (digit >= 0) {
            if (this._typed < 0) {
                if (digit < this.tiles.length)
                    this._choose(digit);
            } else {
                const places = this.zones.filter(z => z.tile === this._typed);
                if (digit < places.length)
                    this._onPick(places[digit].zone, places[digit].layout);
            }
            return true;
        }
        const step = {[Clutter.KEY_Left]: [-1, 0], [Clutter.KEY_Right]: [1, 0], [Clutter.KEY_Up]: [0, -1], [Clutter.KEY_Down]: [0, 1]}[key];
        if (step || key === Clutter.KEY_Tab) {
            this._move(step ?? [1, 0]);
            return true;
        }
        if ([Clutter.KEY_Return, Clutter.KEY_KP_Enter, Clutter.KEY_space].includes(key) && this._lit) {
            this._onPick(this._lit.zone, this._lit.layout);
            return true;
        }
        return false;
    }

    _choose(tile) {
        this._typed = tile;
        this.tiles.forEach((t, i) => {
            t.badge.visible = false;
            t.ease({opacity: i === tile ? 255 : 90, duration: 120, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
        });
        this.zones.filter(z => z.tile === tile).forEach(z => (z.button.child.opacity = 255));
    }

    _move([dx, dy]) {
        const list = this._typed < 0 ? this.zones : this.zones.filter(z => z.tile === this._typed);
        if (!this._lit) {
            this.light(list[0]);
            return;
        }
        const middle = z => {
            const b = boxOf(z.button);
            return [b.x + b.width / 2, b.y + b.height / 2];
        };
        const [x, y] = middle(this._lit);
        let best = null, least = Infinity;
        for (const z of list) {
            const [zx, zy] = middle(z);
            const along = (zx - x) * dx + (zy - y) * dy;
            const across = Math.abs((zx - x) * dy) + Math.abs((zy - y) * dx);
            if (along > 1 && along + 2 * across < least) {
                least = along + 2 * across;
                best = z;
            }
        }
        if (best)
            this.light(best);
    }

    show(x, y, monitor, from = -8) {
        const s = scaleFactor(), {actor} = this;
        this.tiles.filter(t => t.badge).forEach(t =>
            t.badge.set_position(Math.round((t.width - t.badge.get_preferred_width(-1)[1]) / 2), -9 * s));
        const [, width] = actor.get_preferred_width(-1);
        const [, height] = actor.get_preferred_height(width);
        // Kept, because a new actor does not know its own place until it is drawn.
        this.box = {width, height,
            x: Math.round(Math.clamp(x - width / 2, monitor.x + 8 * s, monitor.x + monitor.width - width - 8 * s)),
            y: Math.round(Math.clamp(y, monitor.y, monitor.y + monitor.height - height - 8 * s))};
        actor.set_position(this.box.x, this.box.y);
        actor.opacity = 0;
        actor.translation_y = from * s;
        actor.ease({opacity: 255, translation_y: 0, duration: 167, mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
            // GNOME noted where clicks belong to it while it was still on its way.
            onStopped: () => Main.layoutManager._queueUpdateRegions?.()});
    }

    destroy() {
        const {actor} = this;
        actor.reactive = false;
        actor.ease({opacity: 0, duration: 83, mode: Clutter.AnimationMode.EASE_OUT_QUAD, onStopped: () => actor.destroy()});
    }
}

// Where the maximize button of this window is, or null. Programs draw their
// title bars themselves and tell nobody, so this goes by what they usually do.
const WIDE_BUTTONS = /^(win11-|code|vscodium|cursor|discord|slack|spotify|teams|obsidian|notion|jetbrains)/i;

export function maximizeButton(window, buttonLayout) {
    const [left, right = ''] = buttonLayout.split(':');
    const side = right.includes('maximize') ? right : left.includes('maximize') ? left : null;
    if (side === null)
        return null;
    const names = side.split(',').filter(n => ['minimize', 'maximize', 'close'].includes(n));
    const s = scaleFactor(), frame = window.get_frame_rect();
    const wide = WIDE_BUTTONS.test(window.get_wm_class() ?? '') || WIDE_BUTTONS.test(window.get_wm_class_instance() ?? '');
    const [step, margin, high] = wide ? [46, 0, 40] : [37, 4, 46];
    const onRight = side === right;
    const at = names.indexOf('maximize');
    const from = margin + step * (onRight ? names.length - 1 - at : at);
    return {
        x: onRight ? frame.x + frame.width - (from + step) * s : frame.x + from * s,
        y: frame.y, width: step * s, height: high * s,
    };
}
