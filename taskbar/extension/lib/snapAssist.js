// After a window was snapped: the other windows, in the places that are still
// free, to fill those with a click.
import Clutter from 'gi://Clutter';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {scaleFactor} from './flyout.js';
import {HEADER, neighbour, PADDING, rows, WindowCard} from './pictures.js';

export class SnapAssist {
    // onPick(window) or onPick(null) when it was dismissed
    constructor(host, rect, windows, onPick) {
        const s = scaleFactor();
        this._host = host;
        this._onPick = onPick;
        this._selected = -1;
        const margin = 8 * s, inside = 20 * s;
        this.actor = new St.Widget({style_class: 'win11-flyout win11-snap-assist', reactive: true, can_focus: true,
            accessible_name: 'Choose a window for this place',
            x: rect.x + margin, y: rect.y + margin, width: rect.width - 2 * margin, height: rect.height - 2 * margin});
        host.theme.track(this.actor);
        host.acrylic?.behind(this.actor);
        Main.uiGroup.add_child(this.actor);

        const width = this.actor.width - 2 * inside, height = this.actor.height - 2 * inside;
        const frame = [2 * PADDING * s, (HEADER + PADDING) * s];
        const {places, total} = rows(windows.map(w => w.get_frame_rect()), width, height,
            {gap: 12 * s, tallest: Math.min(210 * s, height * 0.4), frame});
        this._places = places;
        // Those that do not fit are the ones used longest ago.
        const fits = windows.filter((_w, i) => places[i].y + places[i].height + frame[1] <= height + 1);
        this.cards = fits.map((window, i) => {
            const p = places[i];
            const card = new WindowCard(host, window, p.width, p.height);
            card.set_position(Math.round(inside + (width - total.width) / 2 + p.x),
                Math.round(inside + Math.max(0, (height - total.height) / 2) + p.y));
            card.connect('clicked', (_c, button) => button === Clutter.BUTTON_MIDDLE
                ? this._close(window) : this.finish(window));
            card.connect('close-window', () => this._close(window));
            this.actor.add_child(card);
            return card;
        });
        this._places = this._places.slice(0, this.cards.length);

        windows.forEach(w => w.connectObject('unmanaged', () => this.finish(null), this));
        this._windows = windows;
        this._grab = Main.pushModal(this.actor, {actionMode: 0});
        this.actor.connect('captured-event', (_a, event) => this._onEvent(event));
        this.actor.grab_key_focus();
        this.actor.set_pivot_point(0.5, 0.5);
        this.actor.opacity = 0;
        this.actor.scale_x = this.actor.scale_y = 0.96;
        this.actor.ease({opacity: 255, scale_x: 1, scale_y: 1, duration: 200, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
    }

    _close(window) {
        window.delete(global.get_current_time());
        this.finish(null);
    }

    _select(i) {
        this.cards[this._selected]?.remove_style_class_name('selected');
        this._selected = i;
        this.cards[i]?.add_style_class_name('selected');
    }

    _onEvent(event) {
        const type = event.type();
        if (type === Clutter.EventType.BUTTON_PRESS || type === Clutter.EventType.TOUCH_BEGIN) {
            const under = global.stage.get_event_actor(event);
            // Next to a card, or outside: enough, thanks.
            if (under === this.actor || !this.actor.contains(under)) {
                this.finish(null, this.actor.contains(under) ? null : event);
                return Clutter.EVENT_STOP;
            }
        } else if (type === Clutter.EventType.KEY_PRESS) {
            const key = event.get_key_symbol();
            if (key === Clutter.KEY_Escape)
                this.finish(null);
            else if ([Clutter.KEY_Left, Clutter.KEY_Right, Clutter.KEY_Up, Clutter.KEY_Down].includes(key))
                this._select(this._selected < 0 ? 0 : neighbour(this._places, this._selected, key));
            else if (key === Clutter.KEY_Tab)
                this._select((this._selected + 1) % this.cards.length);
            else if ([Clutter.KEY_Return, Clutter.KEY_KP_Enter, Clutter.KEY_space].includes(key) && this._selected >= 0)
                this.finish(this.cards[this._selected].window);
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    }

    finish(window, event = null) {
        if (!this._grab)
            return;
        Main.popModal(this._grab);
        this._grab = null;
        this._windows.forEach(w => w.disconnectObject(this));
        const {actor} = this;
        actor.reactive = false;
        actor.ease({opacity: 0, duration: 120, mode: Clutter.AnimationMode.EASE_OUT_QUAD, onStopped: () => actor.destroy()});
        if (event)
            this._host.forwardPress(null, event);
        this._onPick(window);
    }

    destroy() {
        this._onPick = () => {};
        this.finish(null);
    }
}
