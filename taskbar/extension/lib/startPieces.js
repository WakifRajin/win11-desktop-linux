// Small pieces that Start is made of.
import Clutter from 'gi://Clutter';
import Pango from 'gi://Pango';
import St from 'gi://St';

import {VERTICAL} from './versions.js';

export function boxed(child) {
    const box = new St.BoxLayout({...VERTICAL, x_expand: true});
    box.add_child(child);
    return box;
}

export function sectionHeader(text, button = null) {
    const header = new St.BoxLayout({style_class: 'win11-section', x_expand: true});
    header.add_child(new St.Label({text, x_expand: true, y_align: Clutter.ActorAlign.CENTER}));
    if (button)
        header.add_child(button);
    return header;
}

export function pillButton(text, gicon, iconFirst = false) {
    const box = new St.BoxLayout();
    const label = new St.Label({text, y_align: Clutter.ActorAlign.CENTER});
    const icon = new St.Icon({gicon, style_class: 'win11-pill-icon', y_align: Clutter.ActorAlign.CENTER});
    (iconFirst ? [icon, label] : [label, icon]).forEach(c => box.add_child(c));
    return new St.Button({style_class: 'win11-pill-button', can_focus: true, track_hover: true,
        accessible_name: text, label_actor: label, y_align: Clutter.ActorAlign.CENTER, child: box});
}

export function rowButton(icon, title, subtitle = '') {
    const box = new St.BoxLayout({x_expand: true});
    if (icon) {
        icon.y_align = Clutter.ActorAlign.CENTER;
        box.add_child(icon);
    }
    const lines = new St.BoxLayout({...VERTICAL, x_expand: true, y_align: Clutter.ActorAlign.CENTER});
    for (const [text, style] of [[title, 'win11-row-title'], [subtitle, 'win11-row-subtitle']]) {
        if (!text)
            continue;
        const label = new St.Label({text, style_class: style});
        label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        lines.add_child(label);
    }
    box.add_child(lines);
    return new St.Button({style_class: 'win11-row', can_focus: true, track_hover: true, x_expand: true,
        accessible_name: title, child: box});
}

export function gridLayout(styleClass) {
    const grid = new St.Widget({style_class: styleClass, x_expand: true,
        layout_manager: new Clutter.GridLayout({orientation: Clutter.Orientation.VERTICAL})});
    grid.boxed = () => boxed(grid);
    return grid;
}

export function appTile(app) {
    const tile = new St.Button({style_class: 'win11-tile', can_focus: true, track_hover: true,
        x_align: Clutter.ActorAlign.CENTER, x_expand: true,
        button_mask: St.ButtonMask.ONE | St.ButtonMask.TWO | St.ButtonMask.THREE, accessible_name: app.get_name()});
    const box = new St.BoxLayout({...VERTICAL, x_expand: true, y_align: Clutter.ActorAlign.CENTER});
    const icon = app.create_icon_texture(32);
    icon.x_align = Clutter.ActorAlign.CENTER;
    box.add_child(icon);
    const label = new St.Label({text: app.get_name(), style_class: 'win11-tile-label', x_align: Clutter.ActorAlign.CENTER});
    label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
    box.add_child(label);
    tile.child = box;
    return tile;
}
