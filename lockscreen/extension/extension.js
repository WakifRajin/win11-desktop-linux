// Windows 11 Lock Screen. It changes how GNOME's own lock screen looks and moves, and nothing about who gets in: asking for
// the password and checking it stays with GNOME. Whatever goes wrong in here, GNOME's own look comes back.
// SPDX-License-Identifier: GPL-3.0-or-later
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GDesktopEnums from 'gi://GDesktopEnums';
import GObject from 'gi://GObject';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Background from 'resource:///org/gnome/shell/ui/background.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const BRIGHTNESS = 0.72, BLUR = 50;     // of the picture behind the password
const RISE = 90, COME = 36;             // pixels that the clock and the password move
const NEEDED = ['_adjustment', '_backgroundGroup', '_clock', '_promptBox', '_stack', '_notificationsBox', '_setTransitionProgress', '_ensureAuthPrompt'];

const attempt = step => {
    try {
        step();
    } catch (e) {
        logError(e, 'win11-lockscreen');
    }
};
const scaleFactor = () => St.ThemeContext.get_for_stage(global.stage).scale_factor;
const part = (v, from, to) => Math.min(1, Math.max(0, (v - from) / (to - from)));

// The clock at the top, the password in the middle, notifications further down, other users at the bottom left.
const Places = GObject.registerClass(class Win11LockPlaces extends Clutter.LayoutManager {
    _init(stack, notifications, buttons) {
        super._init();
        Object.assign(this, {stack, notifications, buttons});
    }

    vfunc_get_preferred_width(_container, height) {
        return this.stack.get_preferred_width(height);
    }

    vfunc_get_preferred_height(_container, width) {
        return this.stack.get_preferred_height(width);
    }

    vfunc_allocate(_container, box) {
        const [width, height] = box.get_size(), s = scaleFactor(), at = (x, y, w, h) => {
            const place = new Clutter.ActorBox();
            place.set_origin(Math.round(x), Math.round(y));
            place.set_size(Math.round(w), Math.round(h));
            return place;
        };
        this.stack.allocate(at(0, 0, width, height));
        const wide = Math.min(width - 32 * s, 380 * s), [, high] = this.notifications.get_preferred_height(wide);
        const most = Math.min(high, height * 0.42), low = height - 84 * s;
        this.notifications.allocate(at((width - wide) / 2, low - most, wide, most));
        if (this.buttons) {
            const [, , w, h] = this.buttons.get_preferred_size();
            this.buttons.allocate(at(24 * s, height - h - 24 * s, w, h));
        }
    }
});

export default class Win11LockScreen extends Extension {
    enable() {
        const dialog = Main.screenShield?._dialog;
        // Something else than what is known here: GNOME's own stays as it is.
        if (!dialog || !NEEDED.every(name => dialog[name]) || !dialog._clock._time || !dialog._clock._date || !dialog._stack.get_parent())
            return;
        this.settings = this.getSettings();
        // Locked again while it was still sliding away: GNOME takes the same one back, and it is dressed already.
        if (this._dialog === dialog) {
            this._lowerPanel();
            return;
        }
        if (this._dialog)
            this._leave();
        this._dialog = dialog;
        this._undo = [];
        this._pictures = [];
        this._gone = dialog.connect('destroy', () => this._leave());
        try {
            // Always the same object, as the theme knows it by that.
            this._sheet ??= this.dir.get_child('lock.css');
            St.ThemeContext.get_for_stage(global.stage).get_theme().load_stylesheet(this._sheet);
            this._place();
            this._dressClock();
            this._layPictures();
            this._move();
            this._dressPrompt();
            this._lowerPanel();
        } catch (e) {
            logError(e, 'win11-lockscreen');
            this._restore();
        }
    }

    // This also runs as the lock screen goes: it slides away as it is, and takes all of this along.
    disable() {
        if (this._panel)
            attempt(() => this._panel());
        this._panel = null;
        if (this._dialog && Main.sessionMode.currentMode === 'unlock-dialog')
            this._restore();
        this.settings = null;
    }

    _leave() {
        if (this._displays)
            Main.layoutManager.disconnect(this._displays);
        this._displays = 0;
        this._pictures?.forEach(p => attempt(() => p.destroy()));
        attempt(() => St.ThemeContext.get_for_stage(global.stage).get_theme().unload_stylesheet(this._sheet));
        this._dialog = this._undo = this._pictures = this._soft = null;
    }

    _restore() {
        const dialog = this._dialog;
        dialog.disconnect(this._gone);
        this._undo.reverse().forEach(attempt);
        this._leave();
        if (this._panel)
            attempt(() => this._panel());
        this._panel = null;
        attempt(() => dialog._setTransitionProgress(dialog._adjustment.value));
    }

    // Puts another function in the place of one of an object, for as long as this is on.
    _replace(object, name, make) {
        const original = object[name].bind(object);
        object[name] = make(original);
        this._undo?.push(() => delete object[name]);
    }

    _place() {
        const {_dialog: dialog} = this, main = dialog._stack.get_parent(), before = main.layout_manager;
        const buttons = dialog._menuButtons ?? dialog._otherUserButton ?? null;
        main.layout_manager = new Places(dialog._stack, dialog._notificationsBox, buttons);
        dialog.add_style_class_name('win11-lock');
        const [across, down] = [dialog._promptBox.y_align, dialog._clock.y_align];
        dialog._promptBox.y_align = Clutter.ActorAlign.CENTER;
        dialog._clock.y_align = Clutter.ActorAlign.START;
        this._undo.push(() => {
            main.layout_manager = before;
            dialog.remove_style_class_name('win11-lock');
            dialog._promptBox.y_align = across;
            dialog._clock.y_align = down;
        });
    }

    _dressClock() {
        const {_time: time, _date: date, _hint: hint} = this._dialog._clock;
        // Without AM and PM, and the day as it is written in the user's language.
        const short = () => {
            const text = time.text.replace(/\s*[\p{L}.]{2,6}\s*$/u, '').replace(/^\s*[\p{L}.]{2,6}\s+/u, '');
            if (text && text !== time.text)
                time.text = text;
        };
        const day = () => {
            const text = new Date().toLocaleDateString(undefined, {weekday: 'long', month: 'long', day: 'numeric'});
            if (text !== date.text)
                date.text = text;
        };
        const ids = [[time, time.connect('notify::text', short)], [date, date.connect('notify::text', day)]];
        short();
        day();
        date.translation_y = -20 * scaleFactor();
        hint?.hide();
        this._undo.push(() => {
            ids.forEach(([label, id]) => label.disconnect(id));
            date.translation_y = 0;
            hint?.show();
            this._dialog._clock._updateClock?.();
        });
    }

    // The picture, sharp, and over it the same one blurred, which only appears with the password. GNOME's own blurred one is
    // hidden: other extensions put theirs in its place.
    _layPictures() {
        const {_dialog: dialog, settings} = this, own = settings.get_string('picture'), theirs = dialog._backgroundGroup;
        const file = own && Gio.File.new_for_path(own).query_exists(null) ? Gio.File.new_for_path(own) : null;
        const sharp = new Clutter.Actor(), soft = this._soft = new Clutter.Actor({visible: false, opacity: 0});
        dialog.insert_child_above(sharp, theirs);
        dialog.insert_child_above(soft, sharp);
        theirs.hide();
        let background = null;
        if (file) {
            background = new Meta.Background({meta_display: global.display});
            background.set_file(file, GDesktopEnums.BackgroundStyle.ZOOM);
        }
        const picture = (group, index, params) => {
            const {x, y, width, height} = Main.layoutManager.monitors[index];
            const widget = new St.Widget({x, y, width, height, clip_to_allocation: true, style_class: 'win11-lock-picture', ...params});
            group.add_child(widget);
            if (background) {
                const actor = new Meta.BackgroundActor({meta_display: global.display, monitor: index});
                (actor.content ?? actor).background = background;
                widget.add_child(actor);
            } else {
                this._pictures.push(new Background.BackgroundManager({container: widget, monitorIndex: index, controlPosition: false}));
            }
        };
        const plain = !settings.get_boolean('picture-on-sign-in');
        const clear = () => {
            this._pictures.forEach(p => p.destroy());
            this._pictures = [];
            sharp.destroy_all_children();
            soft.destroy_all_children();
        };
        const lay = () => {
            clear();
            Main.layoutManager.monitors.forEach(({x, y, width, height}, index) => {
                picture(sharp, index);
                if (plain)
                    soft.add_child(new St.Widget({x, y, width, height, style_class: 'win11-lock-plain'}));
                else
                    picture(soft, index, {effect: new Shell.BlurEffect({name: 'blur', brightness: BRIGHTNESS, radius: BLUR * scaleFactor()})});
            });
        };
        lay();
        this._displays = Main.layoutManager.connect('monitors-changed', () => attempt(lay));
        this._undo.push(() => {
            clear();
            sharp.destroy();
            soft.destroy();
            theirs.show();
        });
    }

    _move() {
        const {_dialog: dialog} = this, {_clock: clock, _promptBox: prompt, _notificationsBox: notes} = dialog;
        const buttons = dialog._menuButtons ?? null;
        this._replace(dialog, '_setTransitionProgress', original => progress => {
            original(progress);         // also what can be clicked and when
            const s = scaleFactor(), away = part(progress, 0, 0.6), here = part(progress, 0.35, 1);
            clock.set({scale_x: 1, scale_y: 1, opacity: 255 * (1 - away), translation_y: -RISE * s * progress});
            prompt.set({scale_x: 1, scale_y: 1, opacity: 255 * here, translation_y: COME * s * (1 - progress)});
            notes.set({opacity: 255 * (1 - away), translation_y: -RISE * s * progress * 0.5});
            buttons?.set({scale_x: 1, scale_y: 1});
            // Nobody sees it at 0, and then it costs nothing.
            this._soft?.set({opacity: Math.round(255 * progress), visible: progress > 0});
        });
        this._undo.push(() => {
            notes.set({opacity: 255, translation_y: 0});
            [clock, prompt].forEach(a => a.set({translation_y: 0}));
        });
        dialog._setTransitionProgress(dialog._adjustment.value);
    }

    _dressPrompt() {
        const {_dialog: dialog} = this;
        const dress = () => {
            const prompt = dialog._authPrompt;
            if (!prompt || prompt._win11)
                return;
            prompt._win11 = true;
            // Since GNOME 51 the entry is in an area of its own, with an arrow of GNOME's in it.
            const beside = prompt._entryArea ?? prompt._entry, row = beside?.get_parent();
            if (row) {
                const send = new St.Button({style_class: 'win11-lock-send', accessible_name: 'Submit', track_hover: true, can_focus: true, y_align: Clutter.ActorAlign.CENTER,
                    child: new St.Icon({gicon: Gio.icon_new_for_string(this.dir.get_child('icons').get_child('arrow-right-symbolic.svg').get_path()), style_class: 'win11-lock-icon'})});
                send.connect('clicked', () => prompt._entry.clutter_text.activate());
                row.insert_child_above(send, beside);
                if (prompt._entryArea) {
                    beside.set({y_expand: false, y_align: Clutter.ActorAlign.CENTER});      // as high as the arrow
                    ['visible', 'opacity'].forEach(p => beside.bind_property(p, send, p, GObject.BindingFlags.SYNC_CREATE));
                    prompt._nextButton?.set({scale_x: 0, scale_y: 0, reactive: false});
                }
            }
        };
        this._replace(dialog, '_ensureAuthPrompt', original => () => {
            original();
            attempt(dress);
        });
        attempt(dress);
    }

    // Network, battery and the rest are at the bottom right.
    _lowerPanel() {
        const {panelBox} = Main.layoutManager;
        const lower = () => {
            const {primaryMonitor} = Main.layoutManager;
            if (primaryMonitor)
                panelBox.translation_y = primaryMonitor.height - panelBox.height - 14 * scaleFactor();
        };
        const id = Main.layoutManager.connect('monitors-changed', lower), size = panelBox.connect('notify::height', lower);
        Main.panel.add_style_class_name('win11-lock-panel');
        const popup = Main.panel.statusArea.quickSettings?.menu?.actor;
        popup?.add_style_class_name('win11-lock-popup');
        // The big clock is enough.
        const small = Main.panel.statusArea.dateMenu?.container, shown = small?.visible;
        small?.hide();
        lower();
        this._panel = () => {
            Main.layoutManager.disconnect(id);
            panelBox.disconnect(size);
            panelBox.translation_y = 0;
            popup?.remove_style_class_name('win11-lock-popup');
            if (shown)
                small.show();
            Main.panel.remove_style_class_name('win11-lock-panel');
        };
    }
}
