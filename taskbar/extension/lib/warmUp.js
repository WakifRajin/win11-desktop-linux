// The first time the calendar is on the screen, the shell has to work out how everything in it looks, and stands still for a
// tenth of a second. So it is there once shortly after login, for a moment and fully transparent: that halves the wait.
// (Start and quick settings gain nothing from this.)
import GLib from 'gi://GLib';

import {attempt} from './flyout.js';

const REST = 2500, SHOWN = 60;          // ms after login, and how long it is there

export class WarmUp {
    // find: returns the actor of a closed menu, or nothing
    constructor(find) {
        this._id = GLib.timeout_add(GLib.PRIORITY_LOW, REST, () => {
            this._id = 0;
            attempt(() => this._show(find()));
            return GLib.SOURCE_REMOVE;
        });
    }

    _show(actor) {
        if (!actor || actor.visible) {
            this.done = true;
            return;
        }
        this._was = {actor, opacity: actor.opacity, reactive: actor.reactive};
        actor.opacity = 0;
        actor.reactive = false;
        actor.show();
        actor.get_allocation_box();                 // lays it out
        actor.add_style_pseudo_class('focus');      // how it looks with the keyboard; the keyboard itself stays where it is
        this._id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, SHOWN, () => {
            this._id = 0;
            this._over();
            return GLib.SOURCE_REMOVE;
        });
    }

    _over() {
        const {actor, opacity, reactive} = this._was;
        this._was = null;
        this.done = true;
        actor.reactive = reactive;
        if (!actor.has_key_focus())
            actor.remove_style_pseudo_class('focus');
        // It may have been opened in just that moment; then it stays.
        if (!actor._delegate?.isOpen) {
            actor.hide();
            actor.opacity = opacity;
        }
    }

    destroy() {
        if (this._id)
            GLib.source_remove(this._id);
        this._id = 0;
        if (this._was)
            attempt(() => this._over());
    }
}
