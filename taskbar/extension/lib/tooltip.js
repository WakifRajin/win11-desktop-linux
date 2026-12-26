// Small text labels above buttons.
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {scaleFactor} from './flyout.js';

export class Tooltips {
    constructor(theme) {
        this._label = new St.Label({style_class: 'win11-tooltip', visible: false, reactive: false});
        theme.track(this._label);
        Main.uiGroup.add_child(this._label);
        this._timeout = 0;
        this._owner = null;
    }

    // text: string or function; an empty result shows nothing
    attach(actor, text) {
        actor.connectObject(
            'notify::hover', () => {
                // A menu closing over a resting pointer is no reason for a tip: only a move is.
                const rest = this._rest;
                this._rest = this._pointer();
                if (!actor.hover)
                    this.hide(actor);
                else if (rest !== this._rest)
                    this._queue(actor, text);
            },
            'button-press-event', () => {
                this._rest = this._pointer();
                this.hide(actor);
                return Clutter.EVENT_PROPAGATE;
            },
            'destroy', () => this.hide(actor),
            this);
    }

    _pointer() {
        return global.get_pointer().slice(0, 2).map(Math.round).join();
    }

    detach(actor) {
        actor.disconnectObject(this);
        this.hide(actor);
    }

    _queue(actor, text) {
        this._cancel();
        this._owner = actor;
        this._timeout = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 550, () => {
            this._timeout = 0;
            const value = typeof text === 'function' ? text() : text;
            if (value && actor.mapped)
                this._show(actor, value);
            return GLib.SOURCE_REMOVE;
        });
    }

    // At once, above the point this far along the actor, for a slider.
    showValue(actor, text, along) {
        this._cancel();
        const seen = this._label.visible;
        this._show(actor, text, along);
        if (seen) {
            this._label.remove_all_transitions();
            this._label.opacity = 255;
        }
    }

    _show(actor, text, along = 0.5) {
        const label = this._label;
        label.text = text;
        label.opacity = 0;
        label.show();
        Main.uiGroup.set_child_above_sibling(label, null);
        const [, width] = label.get_preferred_width(-1);
        const [, height] = label.get_preferred_height(width);
        const [x, y] = actor.get_transformed_position();
        const [w] = actor.get_transformed_size();
        const monitor = Main.layoutManager.findMonitorForActor(actor) ?? Main.layoutManager.primaryMonitor;
        const margin = 8 * scaleFactor();
        const left = Math.clamp(x + w * along - width / 2, monitor.x + margin, monitor.x + monitor.width - width - margin);
        label.set_position(Math.round(left), Math.round(y - height - 10 * scaleFactor()));
        label.ease({opacity: 255, duration: 120, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
    }

    hide(actor) {
        if (actor && actor !== this._owner)
            return;
        this._cancel();
        this._label.remove_all_transitions();
        this._label.hide();
    }

    _cancel() {
        if (this._timeout)
            GLib.source_remove(this._timeout);
        this._timeout = 0;
        this._owner = null;
    }

    destroy() {
        this._cancel();
        this._label.destroy();
    }
}
