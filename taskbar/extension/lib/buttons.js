// The square buttons on the bar: a rounded highlight behind a centred icon.
import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import Graphene from 'gi://Graphene';
import St from 'gi://St';

import {scaleFactor} from './flyout.js';

export const BarButton = GObject.registerClass(
class Win11BarButton extends St.Button {
    _init(name, params = {}) {
        super._init({
            style_class: 'win11-bar-button',
            reactive: true, can_focus: true, track_hover: true,
            button_mask: St.ButtonMask.ONE | St.ButtonMask.TWO | St.ButtonMask.THREE,
            accessible_name: name,
            y_expand: true,
            ...params,
        });
        this.narrowest = 26;
        this.usual = 44;
        this._stack = new St.Widget({
            style_class: 'win11-bar-highlight',
            layout_manager: new Clutter.BinLayout(),
            x_expand: true, y_expand: true,
            x_align: Clutter.ActorAlign.FILL, y_align: Clutter.ActorAlign.CENTER,
        });
        this.child = this._stack;
        this._iconBin = new St.Bin({
            x_expand: true, y_expand: true,
            x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER,
            pivot_point: new Graphene.Point({x: 0.5, y: 0.5}),
        });
        this._stack.add_child(this._iconBin);
        this.connect('notify::pressed', () => this._iconBin.ease({
            scale_x: this.pressed ? 0.82 : 1, scale_y: this.pressed ? 0.82 : 1,
            duration: this.pressed ? 80 : 180,
            mode: this.pressed ? Clutter.AnimationMode.EASE_OUT_QUAD : Clutter.AnimationMode.EASE_OUT_BACK,
        }));
    }

    setIcon(actor) {
        this._iconBin.child?.destroy();
        this._iconBin.child = actor;
    }

    // Icons move closer together before any would be cut off.
    vfunc_get_preferred_width(_forHeight) {
        const s = scaleFactor();
        return [this.narrowest * s, this.usual * s];
    }

    // How a press reaches this button when an open flyout swallowed it.
    pressFromFlyout(button) {
        this.emit('clicked', button);
    }
});

// In the corner of the screen it reaches the edge, so that a click in the
// corner itself opens Start. The highlight stays where it was.
const CORNER = 4;
export const StartButton = GObject.registerClass(
class Win11StartButton extends BarButton {
    setCorner(on) {
        this._corner = on;
        this.queue_relayout();
    }

    vfunc_get_preferred_width(forHeight) {
        const extra = this._corner ? CORNER * scaleFactor() : 0;
        return super.vfunc_get_preferred_width(forHeight).map(w => w + extra);
    }

    vfunc_allocate(box) {
        this.set_allocation(box);
        const extra = this._corner ? CORNER * scaleFactor() : 0;
        const rtl = this.get_text_direction() === Clutter.TextDirection.RTL;
        const inner = new Clutter.ActorBox();
        inner.set_origin(rtl ? 0 : extra, 0);
        inner.set_size(box.get_width() - extra, box.get_height());
        this.child.allocate_align_fill(inner, 0.5, 0.5, true, false);
    }
});
