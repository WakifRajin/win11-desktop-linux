// The events of the chosen day under the month, and a form to add, change or delete one. GNOME's own source of events tells
// what there is; a small program (tools/calendarevent.py) writes to the calendars, so that the desktop never waits for it.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import {VERTICAL} from './versions.js';

const DAY = 24 * 60, STEP = 30;         // minutes
const {CENTER} = Clutter.ActorAlign;

const TROUBLE = {
    missing: () => 'Adding events needs Evolution Data Server, which is not installed.',
    hidden: ({calendar}) => `Your default calendar, “${calendar}”, is turned off in your calendar app.`,
    readonly: ({calendar}) => `Your default calendar, “${calendar}”, cannot be changed.`,
    failed: () => 'The event could not be saved.',
};
// The same for an event that is there already.
const STUCK = {
    missing: () => 'Changing events needs Evolution Data Server, which is not installed.',
    readonly: ({calendar}) => `The calendar “${calendar}” cannot be changed.`,
    meeting: () => 'Other people are invited. Change it in a calendar app.',
    series: () => 'This event repeats. Change it in a calendar app.',
    gone: () => 'The event could not be read.',
    failed: () => 'The event could not be changed.',
};

// "9", "9:30", "930", "9.30 pm", "21:15": minutes since midnight, or null.
export function parseTime(text) {
    const [, h, m = '0', half] = /^\s*(\d{1,2})(?:[:.h]?(\d{2}))?\s*(?:([ap])\.?\s*m?\.?)?\s*$/i.exec(text) ?? [];
    let hours = Number(h);
    const minutes = Number(m);
    if (!h || minutes > 59 || (half ? hours < 1 || hours > 12 : hours > 23))
        return null;
    if (half)
        hours = hours % 12 + (half.toLowerCase() === 'p' ? 12 : 0);
    return hours * 60 + minutes;
}

const isoDay = date => `${String(date.getFullYear()).padStart(4, '0')}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
const isoTime = minutes => `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`;
const midnight = date => new Date(date.getFullYear(), date.getMonth(), date.getDate());
const daysBetween = (from, to) => Math.round((midnight(to) - midnight(from)) / 864e5);      // also over a change of the clocks
const dayAfter = (date, days = 1) => new Date(date.getFullYear(), date.getMonth(), date.getDate() + days);

export class Agenda {
    // title: names a day that is not today
    constructor(host, dateMenu, title) {
        this._host = host;
        this._menu = dateMenu;
        this._title = title;
        this._cancellable = new Gio.Cancellable();
        this._start = 9 * 60;
        this._end = 10 * 60;

        this.actor = new St.BoxLayout({...VERTICAL, style_class: 'win11-agenda', x_expand: true});
        const head = new St.BoxLayout({style_class: 'win11-agenda-head', x_expand: true});
        this._day = new St.Label({style_class: 'win11-agenda-day', x_expand: true, y_align: CENTER});
        this._day.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        this._undo = this._button('Undo', () => this._takeBack());
        this._undo.hide();
        this._sign = new St.Icon({icon_size: 14});
        this._add = new St.Button({style_class: 'win11-agenda-add', child: this._sign, can_focus: true, track_hover: true, y_align: CENTER});
        this._add.connect('clicked', () => (this.adding ? this.leave() : this._enter()));
        host.tooltips.attach(this._add, () => this._add.accessible_name);
        [this._day, this._undo, this._add].forEach(c => head.add_child(c));
        this.actor.add_child(head);

        // Both of one size, so that nothing moves when one takes the place of the other.
        const pages = new St.Widget({layout_manager: new Clutter.BinLayout(), style_class: 'win11-agenda-pages', x_expand: true});
        this._rows = new St.BoxLayout({...VERTICAL, style_class: 'win11-agenda-rows', x_expand: true});
        this._list = new St.ScrollView({hscrollbar_policy: St.PolicyType.NEVER, overlay_scrollbars: true, x_expand: true, y_expand: true, child: this._rows});
        this._none = new St.Label({text: 'No events', style_class: 'win11-agenda-none', x_expand: true, y_expand: true, x_align: CENTER, y_align: CENTER});
        this._form = this._buildForm();
        [this._list, this._none, this._form].forEach(c => pages.add_child(c));
        this.actor.add_child(pages);
        this._show(false);

        const {menu} = dateMenu;
        menu.connectObject('open-state-changed', (_m, open) => {
            if (open) {
                this.refresh();
                return;
            }
            this._undo.hide();
            this.leave();
        }, this);
        // The shell closes the calendar on Escape before we see the key; here it first ends adding.
        const agenda = this;
        menu.close = function (...args) {
            const event = Clutter.get_current_event();
            if (agenda.adding && event?.type() === Clutter.EventType.KEY_PRESS && event.get_key_symbol() === Clutter.KEY_Escape)
                agenda.leave();
            else
                return Object.getPrototypeOf(this).close.apply(this, args);
            return false;
        };
        host.theme.interfaceSettings.connectObject('changed::clock-format', () => this._writeTimes(), this);
    }

    _button(label, callback, style = '') {
        const button = new St.Button({style_class: `win11-agenda-button ${style}`, label, can_focus: true, track_hover: true, y_align: CENTER});
        button.connect('clicked', callback);
        return button;
    }

    // -- the events ---------------------------------------------------------------

    get _date() {
        const date = this._menu._calendar._selectedDate;
        return new Date(date.getFullYear(), date.getMonth(), date.getDate());
    }

    // GNOME tells of every change, and of every day that is chosen.
    refresh() {
        if (!this._menu.menu.isOpen)
            return;
        const date = this._date, {_calendar: calendar, _eventsItem: theirs} = this._menu;
        if (this._shown !== date.getTime()) {
            this._shown = date.getTime();
            this._undo.hide();
            this._list.vadjustment.value = 0;
        }
        this._day.text = isoDay(date) === isoDay(new Date()) ? 'Today' : this._title(date);
        const events = calendar._eventSource?.getEvents(date, dayAfter(date)) ?? [];
        // The times as GNOME writes them, for the day that its own list was told.
        const texts = events.map(event => {
            const time = theirs?._formatEventTime?.(event) ?? '';
            // It leaves room for a second digit of the hour.
            return [event.summary || '(No title)', time === 'All Day' ? 'All day' : time.replace(/(^|\s|\u200e)\s+/g, '$1')];
        });
        // Where an event is from: its calendar, its name there, and the day if it repeats.
        const places = events.map(event => `${event.id}`.split('\n'));
        const app = !!theirs?._calendarApp, now = JSON.stringify([texts, places, app]);
        if (this._last !== now) {
            this._last = now;
            const at = this._rows.get_children().indexOf(global.stage.key_focus);
            this._rows.destroy_all_children();
            texts.forEach(([title, time], i) => this._rows.add_child(this._row(title, time, app, events[i], places[i])));
            if (at >= 0)        // without a focus the keyboard would be lost
                (this._rows.get_child_at_index(Math.min(at, texts.length - 1)) ?? this._add).grab_key_focus();
        }
        this._show(this.adding);
    }

    _row(title, time, app, event, [source, uid, rid]) {
        const face = new St.BoxLayout({style_class: 'win11-agenda-face', x_expand: true});
        const words = new St.BoxLayout({...VERTICAL, x_expand: true, y_align: CENTER});
        const name = new St.Label({text: title, style_class: 'win11-agenda-name'});
        name.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        words.add_child(name);
        words.add_child(new St.Label({text: time, style_class: 'win11-agenda-time'}));
        face.add_child(new St.Widget({style_class: 'win11-agenda-mark', y_expand: true}));
        face.add_child(words);
        const known = source && uid !== undefined && rid !== undefined;
        const row = new St.Button({style_class: `win11-agenda-row${known || app ? ' opens' : ''}`, child: face, can_focus: true, track_hover: true, x_expand: true, y_expand: false, accessible_name: `${title}, ${time}`});
        if (known) {
            row.connect('clicked', () => this._edit({source, uid, rid}, event));
            row.connect('key-press-event', (_r, key) => {
                if (key.get_key_symbol() !== Clutter.KEY_Delete)
                    return Clutter.EVENT_PROPAGATE;
                this._edit({source, uid, rid}, event);      // asks first when it cannot be taken back
                this._delete();
                return Clutter.EVENT_STOP;
            });
        } else if (app) {        // GNOME's own list, out of sight, knows how to open the calendar app
            row.connect('clicked', () => this._menu._eventsItem.emit('clicked', 1));
        }
        row.connect('key-focus-in', () => {
            const {vadjustment: bar} = this._list, {y1, y2} = row.get_allocation_box();
            bar.value = Math.min(y1, Math.max(bar.value, y2 - bar.page_size));
        });
        this._host.tooltips.attach(row, () => name.clutter_text.get_layout().is_ellipsized() ? title : '');
        return row;
    }

    _show(adding) {
        this.adding = adding;
        const some = this._rows.get_n_children() > 0;
        this._form.visible = adding;
        this._list.visible = !adding && some;
        this._none.visible = !adding && !some;
        this._sign.gicon = this._host.icon(adding ? 'close-symbolic' : 'add-symbolic');
        this._add.accessible_name = adding ? 'Cancel' : 'Add an event';
    }

    // -- adding one -----------------------------------------------------------------

    _buildForm() {
        const form = new St.BoxLayout({...VERTICAL, style_class: 'win11-agenda-form', x_expand: true});
        this._event = null;     // the one being changed
        this._name = new St.Entry({style_class: 'win11-agenda-entry', hint_text: 'Add an event', accessible_name: 'Title', can_focus: true, track_hover: true, x_expand: true});
        this._name.clutter_text.max_length = 500;
        this._name.clutter_text.connect('activate', () => this._save());
        this._name.clutter_text.connect('text-changed', () => this._sync());
        form.add_child(this._name);
        const line = new St.BoxLayout({style_class: 'win11-agenda-line', x_expand: true});
        this._whole = this._button('All day', () => this._sync(), 'win11-agenda-whole');
        this._whole.toggle_mode = true;
        this._from = this._time('Starts at', value => {
            // The event stays as long as it was.
            this._end = (value + this._end - this._start + DAY) % DAY;
            this._start = value;
        }, () => this._start);
        this._to = this._time('Ends at', value => (this._end = value), () => this._end);
        const dash = new St.Label({text: '–', y_align: CENTER});
        this._saves = this._button('Save', () => this._save(), 'win11-agenda-save');
        [this._whole, this._from, dash, this._to, new St.Widget({x_expand: true}), this._saves].forEach(c => line.add_child(c));
        form.add_child(line);
        const foot = new St.BoxLayout({style_class: 'win11-agenda-line', x_expand: true});
        this._note = new St.Label({style_class: 'win11-agenda-note', x_expand: true, y_align: CENTER});
        this._note.clutter_text.set({line_wrap: true, ellipsize: Pango.EllipsizeMode.NONE});
        this._opens = this._button('Open calendar', () => this._menu._eventsItem.emit('clicked', 1));
        this._deletes = this._button('Delete', () => this._delete(), 'win11-agenda-delete');
        foot.add_child(this._note);
        foot.add_child(this._opens);
        foot.add_child(this._deletes);
        form.add_child(foot);
        this._writeTimes();
        return form;
    }

    // A time to type, or to change by half an hour with the arrow keys or the wheel.
    _time(accessible_name, set, get) {
        const entry = new St.Entry({style_class: 'win11-agenda-entry win11-agenda-clock', accessible_name, can_focus: true, track_hover: true, y_align: CENTER});
        const text = entry.clutter_text;
        entry.read = () => {
            const value = text.text === this._clockText(get()) ? null : parseTime(text.text);
            if (value !== null)
                set(value);
            this._writeTimes();
        };
        const step = by => {
            entry.read();
            set(((by > 0 ? Math.floor(get() / STEP) : Math.ceil(get() / STEP)) * STEP + by * STEP + DAY) % DAY);
            this._writeTimes();
            return Clutter.EVENT_STOP;
        };
        text.connect('key-focus-in', () => text.set_selection(0, -1));
        text.connect('key-focus-out', () => entry.read());
        text.connect('activate', () => this._save());
        text.connect('key-press-event', (_t, event) => {
            const key = event.get_key_symbol();
            return key === Clutter.KEY_Up ? step(1) : key === Clutter.KEY_Down ? step(-1) : Clutter.EVENT_PROPAGATE;
        });
        entry.connect('scroll-event', (_e, event) => {
            const way = event.get_scroll_direction();
            return way === Clutter.ScrollDirection.UP ? step(1) : way === Clutter.ScrollDirection.DOWN ? step(-1) : Clutter.EVENT_STOP;
        });
        this._host.tooltips.attach(entry, `${accessible_name}: type a time, or scroll`);
        return entry;
    }

    _clockText(minutes) {
        const time = GLib.DateTime.new_local(2000, 1, 3, Math.floor(minutes / 60), minutes % 60, 0);
        return time.format(this._host.theme.interfaceSettings.get_string('clock-format') === '12h' ? '%-l:%M %p' : '%H:%M').trim();
    }

    _writeTimes() {
        [[this._from, this._start], [this._to, this._end]].forEach(([entry, minutes]) => {
            const text = this._clockText(minutes);
            if (entry.text !== text)
                entry.text = text;
        });
        this._sync();
    }

    // What can be used, and the line below.
    _sync() {
        if (!this._opens)
            return;
        const whole = this._whole.checked, wrong = this._trouble, old = this._event, fixed = !!old && !old.read;
        for (const entry of [this._from, this._to]) {
            entry.reactive = entry.can_focus = entry.clutter_text.editable = entry.clutter_text.reactive = !whole && !fixed;
            entry[whole || fixed ? 'add_style_class_name' : 'remove_style_class_name']('off');
        }
        this._whole.reactive = this._whole.can_focus = this._name.clutter_text.editable = !fixed;
        const ready = !this._busy && !this._blocked && !fixed;
        this._saves.reactive = this._saves.can_focus = ready && !!this._name.text.trim();
        const words = old ? STUCK : TROUBLE, {days} = old ?? {};
        this._note.text = this._busy ? 'Saving…' : wrong ? words[wrong.error]?.(wrong) ?? words.failed()
            : this._sure ? 'Delete only this day? This cannot be undone.'
                : days > 1 || days && whole ? `Lasts ${days + 1} days`
                    : !whole && this._over ? 'Ends the next day'
                        : old ? fixed ? '' : old.rid ? 'Changes only this day' : 'Pick a day above to move it'
                            : this._calendar ? `Calendar: ${this._calendar}` : '';
        this._note[wrong && !this._busy ? 'add_style_class_name' : 'remove_style_class_name']('wrong');
        const app = !!this._menu._eventsItem?._calendarApp;
        this._opens.visible = app && !this._busy && (!!wrong || !!old && !this._sure);
        this._opens.label = old && !wrong ? 'Open' : 'Open calendar';
        this._opens.accessible_name = 'Open calendar';
        this._deletes.visible = !!old && (!wrong || ready);
        this._deletes.reactive = this._deletes.can_focus = ready;
        this._deletes[this._sure ? 'add_style_class_name' : 'remove_style_class_name']('sure');
    }

    // Whether what is in the fields goes on into the next day.
    get _over() {
        return this._end < this._start || this._end === this._start && !this._event?.instant || this._event?.days === 1;
    }

    _enter() {
        const now = new Date(), today = isoDay(this._date) === isoDay(now);
        this._start = today ? Math.min(23, now.getHours() + 1) * 60 : 9 * 60;
        this._end = (this._start + 60) % DAY;
        this._name.text = '';
        this._whole.checked = false;
        this._trouble = this._event = null;
        this._blocked = this._sure = false;
        this._undo.hide();
        this._writeTimes();
        this._show(true);
        this._name.grab_key_focus();
        // Said before anything is typed, not after.
        if (!this._calendar) {
            this._ask({do: 'look'}).then(said => {
                if (this._event)
                    return;
                this._calendar = said.calendar && !said.error ? said.calendar : null;
                this._trouble = said.error ? said : null;
                // What failed for another reason may work when it is tried.
                this._blocked = !!said.error && said.error !== 'failed';
                if (said.error === 'failed')
                    this._trouble = null;
                this._sync();
            }).catch(() => {});
        }
    }

    // -- changing one ---------------------------------------------------------------

    // What GNOME knows of it shows at once; it can be changed as soon as its calendar has told the rest.
    _edit(place, {summary, date, end}) {
        if (this._busy)
            return;
        const event = this._event = {...place, shown: this._date};
        this._trouble = null;
        this._blocked = this._sure = false;
        this._undo.hide();
        this._fill(summary ?? '', date, end, date.getTime() === midnight(date).getTime() && end.getTime() === midnight(end).getTime() && end > date);
        this._show(true);
        this._add.grab_key_focus();     // the row with the keyboard in it is out of sight now
        event.asked = this._ask({do: 'read', ...place}).then(said => {
            if (this._event !== event)
                return;
            if (said.error) {
                this._trouble = {...said, error: said.error === 'failed' ? 'gone' : said.error};
                this._blocked = true;
                this._sync();
                return;
            }
            event.read = said;
            this._fill(said.title, new Date(said.start), new Date(said.end), said.all_day);
            const focus = global.stage.key_focus;
            if (this.adding && this._menu.menu.isOpen && (!focus || focus === this._add)) {
                this._name.grab_key_focus();
                this._name.clutter_text.set_selection(-1, -1);
            }
        });
        event.asked.catch(() => {});
    }

    _fill(title, from, to, whole) {
        const event = this._event;
        event.from = midnight(from);
        // How many days later it ends; the day after the last one is not one of them.
        event.days = daysBetween(from, to) - (whole ? 1 : 0);
        event.instant = from.getTime() === to.getTime();
        this._start = whole ? 9 * 60 : from.getHours() * 60 + from.getMinutes();
        this._end = whole ? 10 * 60 : to.getHours() * 60 + to.getMinutes();
        // Less than a day is told by the two times alone, as when adding.
        if (!whole && event.days === 1 && this._end <= this._start)
            event.days = 0;
        this._name.text = title;
        this._whole.checked = whole;
        event.was = [this._start, this._end, whole].join();
        this._writeTimes();
    }

    async _delete() {
        const event = this._event;
        if (!event || this._busy)
            return;
        await event.asked?.catch(() => {});
        if (this._event !== event || !event.read || !this.adding)
            return;
        if (event.rid && !this._sure) {
            this._sure = true;
            this._sync();
            this._deletes.grab_key_focus();
            return;
        }
        const {source, uid, rid} = event;
        await this._send({do: 'remove', source, uid, rid}, said => said.event && {do: 'restore', source, event: said.event}, 'Bring the deleted event back');
    }

    leave() {
        if (!this.adding)
            return;
        this._event = null;
        const focus = global.stage.key_focus, had = focus && (this._form.contains(focus) || focus === this._add);
        this._show(false);
        if (had && this._menu.menu.isOpen)
            this._add.grab_key_focus();
    }

    async _save() {
        [this._from, this._to].forEach(entry => entry.read());
        const title = this._name.text.trim(), all_day = this._whole.checked, event = this._event;
        if (!title || this._busy || this._blocked || event && !event.read)
            return;
        // Moved by as many days as were clicked through since the form opened.
        const moved = event ? daysBetween(event.shown, this._date) : 0;
        const date = event ? dayAfter(event.from, moved) : this._date;
        const last = dayAfter(date, all_day ? (event?.days ?? 0) + 1 : event?.days || (this._over ? 1 : 0));
        const times = {
            all_day,
            start: `${isoDay(date)}T${all_day ? '00:00' : isoTime(this._start)}`,
            end: `${isoDay(last)}T${all_day ? '00:00' : isoTime(this._end)}`,
        };
        if (!event) {
            await this._send({do: 'add', title, ...times}, ({source, uid}) => ({do: 'remove', source, uid}), 'Remove the event just added');
            return;
        }
        const {source, uid, rid} = event, same = !moved && event.was === [this._start, this._end, all_day].join();
        if (same && title === event.read.title.trim()) {
            this.leave();
            return;
        }
        // Times that are the same are not sent, and stay in the time zone they were made in.
        await this._send({do: 'change', source, uid, rid, title, ...same ? {} : times}, said => said.event && {do: 'restore', source, event: said.event}, 'Take the change back');
    }

    // Writes what is in the form. back(answer): the request that undoes it, if there is one.
    async _send(request, back, name) {
        const day = isoDay(this._date), event = this._event;
        this._busy = true;
        this._trouble = null;
        this._sync();
        try {
            const said = await this._ask(request);
            this._busy = false;
            this._sure = false;
            if (this._event === event) {
                this._trouble = said.error ? said : null;
                if (!event)
                    this._calendar = said.error ? null : said.calendar;
            }
            const undo = said.error ? null : back(said);
            if (!said.error && this.adding && this._event === event && isoDay(this._date) === day) {
                this.leave();
                this._back = undo;
                this._undo.accessible_name = name;
                this._undo.visible = !!undo;
            }
            this._sync();
        } catch {
            // Switched off meanwhile.
        }
    }

    _takeBack() {
        this._undo.hide();
        this._add.grab_key_focus();
        this._ask(this._back).then(said => {
            // It can be tried again.
            if (said.error && this._menu.menu.isOpen && !this.adding)
                this._undo.show();
        }).catch(() => {});
    }

    // One request for the program. Rejects only when this is gone by the time of the answer.
    _ask(request) {
        return new Promise((resolve, reject) => {
            const file = this._host.dir.get_child('tools').get_child('calendarevent.py').get_path();
            // The system's own Python has the libraries; another one earlier in PATH may not.
            const python = ['/usr/bin/python3', GLib.find_program_in_path('python3')].find(p => p && GLib.file_test(p, GLib.FileTest.IS_EXECUTABLE));
            if (!python) {
                resolve({error: 'missing'});
                return;
            }
            try {
                const process = Gio.Subprocess.new([python, file],
                    Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE);
                process.communicate_utf8_async(JSON.stringify(request), this._cancellable, (_p, result) => {
                    let said = {error: 'failed'};
                    try {
                        said = JSON.parse(process.communicate_utf8_finish(result)[1]);
                    } catch {
                        // It gave up, or was stopped.
                    }
                    if (this._cancellable.is_cancelled())
                        reject(new Error('gone'));
                    else
                        resolve(said);
                });
            } catch (e) {
                logError(e, 'win11-taskbar: calendar');
                resolve({error: 'failed'});
            }
        });
    }

    destroy() {
        this._cancellable.cancel();
        const {menu} = this._menu;
        menu.disconnectObject(this);
        delete menu.close;
        this._host.theme.interfaceSettings.disconnectObject(this);
        this.actor.destroy();
    }
}
