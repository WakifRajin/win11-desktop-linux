// The small window for volume, brightness and the like, as in Windows 11: an icon, a thin bar and the number, right
// above the taskbar. It stays GNOME's own, which knows when to show what; this changes only how it looks and moves.
import Clutter from 'gi://Clutter';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {attempt, scaleFactor} from './flyout.js';
import {Redraw} from './redraw.js';

const RISE = 24, IN = 200, OUT = 100;

export class Osd {
    constructor(host) {
        this._host = host;
        this._redraw = new Redraw(host);
        this._dressed = new Map();      // GNOME's window: what puts it back
        this._sync();
        // GNOME has made or removed its own by then, as it was there first.
        Main.layoutManager.connectObject('monitors-changed', () => this._sync(), this);
    }

    _sync() {
        for (const osd of Main.osdWindowManager._osdWindows ?? []) {
            if (osd && !this._dressed.has(osd))
                attempt(() => this._dress(osd));
        }
    }

    _dress(osd) {
        const {_hbox: box, _icon: icon, _label: label, _level: level} = osd;
        if (!box || !icon || !label || !level)
            return;
        const {theme, acrylic} = this._host;
        const number = new St.Label({style_class: 'win11-osd-number', y_align: Clutter.ActorAlign.CENTER, visible: false});
        const places = osd.get_constraints().filter(c => 'work_area' in c).map(c => [c, c.work_area]);
        this._dressed.set(osd, () => {
            for (const name of ['setLevel', 'show', '_hide'])
                delete osd[name];
            places.forEach(([c, before]) => (c.work_area = before));
            box.remove_transition('translation_y');
            box.translation_y = 0;
            number.destroy();
            theme.untrack(box);
            box.remove_style_class_name('win11-flyout');
            box.remove_style_class_name('win11-osd');
        });
        osd.connectObject('destroy', () => this._dressed.delete(osd), this);

        box.add_child(number);
        box.add_style_class_name('win11-flyout');
        box.add_style_class_name('win11-osd');
        theme.track(box);
        places.forEach(([c]) => (c.work_area = true));      // above the taskbar
        this._redraw.watch(icon);
        acrylic?.behind(box, {within: osd, away: () => box.translation_y});

        const {setLevel, show, _hide: hide} = osd;
        osd.setLevel = value => {
            setLevel.call(osd, value);
            number.visible = value !== null && value !== undefined;
            if (number.visible) {
                number.text = `${Math.round(value * 100)}`;
                label.hide();       // the name of the speaker, which Windows does not show here
            }
        };
        osd.show = () => {
            const comes = !osd.visible;
            show.call(osd);
            if (!osd.visible)
                return;
            if (comes)
                box.translation_y = RISE * scaleFactor();
            else if (osd.get_transition('opacity')?.get_interval().peek_final_value() === 0)
                osd.ease({opacity: 255, duration: OUT, mode: Clutter.AnimationMode.EASE_OUT_QUAD});     // GNOME would let it go on leaving
            box.ease({translation_y: 0, duration: IN, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
        };
        osd._hide = () => {
            box.ease({translation_y: RISE / 2 * scaleFactor(), duration: OUT, mode: Clutter.AnimationMode.EASE_IN_QUAD});
            return hide.call(osd);
        };
    }

    destroy() {
        Main.layoutManager.disconnectObject(this);
        for (const [osd, undress] of this._dressed) {
            osd.disconnectObject(this);
            attempt(undress);
        }
        this._dressed.clear();
        this._redraw.destroy();
    }
}
