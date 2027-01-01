// The clocks of other places above the month, as the additional clocks of Windows. They are those that GNOME keeps for its
// own list, which shows them only where its Clocks app is installed.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GWeather from 'gi://GWeather';
import Pango from 'gi://Pango';
import St from 'gi://St';

import {openSettings} from './menus.js';
import {VERTICAL} from './versions.js';

const ACROSS = 3, DOWN = 2, HOUR = 3600;

// "Tomorrow, +9 hrs"
function away(there, here) {
    const day = time => Math.floor((time.to_unix() + time.get_utc_offset() / 1e6) / (24 * HOUR));
    const days = day(there) - day(here), hours = (there.get_utc_offset() - here.get_utc_offset()) / 1e6 / HOUR;
    const name = days > 0 ? 'Tomorrow' : days < 0 ? 'Yesterday' : 'Today';
    const length = Math.abs(hours), whole = Math.floor(length), minutes = Math.round((length - whole) * 60);
    return `${name}, ${hours < 0 ? '−' : '+'}${whole}${minutes ? `:${String(minutes).padStart(2, '0')}` : ''} ${length === 1 ? 'hr' : 'hrs'}`;
}

export class WorldClocks {
    constructor(host, dateMenu) {
        this._host = host;
        this._menu = dateMenu;
        this._places = new Gio.Settings({schema_id: 'org.gnome.shell.world-clocks'});
        this._clocks = [];
        this._box = new St.BoxLayout({...VERTICAL, style_class: 'win11-clocks-rows', x_expand: true});
        // The calendar shows and hides what is in its panel; this one decides only about what is in itself.
        this._inner = new St.ScrollView({style_class: 'win11-clocks', hscrollbar_policy: St.PolicyType.NEVER, overlay_scrollbars: true, x_expand: true, child: this._box});
        this.actor = new St.Bin({x_expand: true, child: this._inner});
        this._places.connectObject('changed::locations', () => this._fill(), this);
        host.settings.connectObject('changed::calendar-clocks', () => this._fill(), this);
        host.theme.interfaceSettings.connectObject('changed::clock-format', () => this._update(), this);
        dateMenu._clock.connectObject('notify::clock', () => dateMenu.menu.isOpen && this._update(), this);
        dateMenu.menu.connectObject('open-state-changed', (_m, open) => open && this._update(), this);
        this._fill();
    }

    get rows() {
        return this._inner.visible ? Math.min(DOWN, this._box.get_n_children()) : 0;
    }

    _fill() {
        this._box.destroy_all_children();
        this._clocks = [];
        this._inner.visible = this._host.settings.get_boolean('calendar-clocks');
        if (!this._inner.visible)
            return;
        const world = GWeather.Location.get_world(), saved = this._places.get_value('locations').deepUnpack();
        const places = saved.map(x => world?.deserialize(x)).filter(x => x?.get_timezone());
        // Without a scrollbar it also never gets less room than it needs.
        this._inner.vscrollbar_policy = places.length > ACROSS * DOWN ? St.PolicyType.AUTOMATIC : St.PolicyType.NEVER;
        this._box[places.length ? 'remove_style_class_name' : 'add_style_class_name']('empty');
        if (!places.length) {
            const add = new St.Button({style_class: 'win11-clocks-add', label: 'Add clocks for other places', can_focus: true, track_hover: true, x_align: Clutter.ActorAlign.START});
            add.connect('clicked', () => {
                this._menu.menu.close();
                if (!openSettings('time'))
                    this._host.openPreferences();
            });
            this._box.add_child(add);
            return;
        }
        let row = null;
        places.forEach((place, i) => {
            if (i % ACROSS === 0) {
                row = new St.BoxLayout({style_class: 'win11-clocks-row', x_expand: true});
                row.layout_manager.homogeneous = true;
                this._box.add_child(row);
            }
            const label = style_class => {
                const text = new St.Label({style_class, x_expand: true});
                text.clutter_text.ellipsize = Pango.EllipsizeMode.END;
                return text;
            };
            const face = new St.BoxLayout({...VERTICAL, x_expand: true, can_focus: true, style_class: 'win11-clock-place'});
            const city = label('win11-clock-city'), time = label('win11-clock-time'), note = label('win11-clock-note');
            city.text = place.get_city_name() || place.get_name();
            [city, time, note].forEach(c => face.add_child(c));
            row.add_child(face);
            this._clocks.push({zone: place.get_timezone(), name: city.text, face, time, note});
        });
        this._update();
    }

    _update() {
        const here = GLib.DateTime.new_now_local();
        const format = this._host.theme.interfaceSettings.get_string('clock-format') === '12h' ? '%-l:%M %p' : '%H:%M';
        for (const {zone, name, face, time, note} of this._clocks) {
            const there = here.to_timezone(zone);
            time.text = there.format(format).trim();
            note.text = away(there, here);
            face.accessible_name = `${name}: ${time.text}, ${note.text}`;
        }
    }

    destroy() {
        this._places.disconnectObject(this);
        this._host.settings.disconnectObject(this);
        this._host.theme.interfaceSettings.disconnectObject(this);
        this._menu._clock.disconnectObject(this);
        this._menu.menu.disconnectObject(this);
        this.actor.destroy();
    }
}
