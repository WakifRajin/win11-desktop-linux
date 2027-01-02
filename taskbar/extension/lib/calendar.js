// GNOME's calendar and notification list in the dress of Windows 11: two panels one above the other, the date in one
// line with an arrow that folds the calendar, the month on the left with arrows up and down, the events of the day below it
// (agenda.js), clocks of other places above it (worldClocks.js), and Focus at the bottom.
// Each step notes how it is undone, and what another version of GNOME does not have is left out.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Agenda} from './agenda.js';
import {attempt, scaleFactor} from './flyout.js';
import {setVertical} from './versions.js';
import {WorldClocks} from './worldClocks.js';

// To another place, as visible as it was: Clutter shows whatever gets a parent.
function move(actor, parent, index = 0) {
    const {visible} = actor;
    actor.get_parent().remove_child(actor);
    parent.insert_child_at_index(actor, index);
    actor.visible = visible;
}

const children = actor => actor.get_children();
const placeIn = actor => [actor.get_parent(), children(actor.get_parent()).indexOf(actor)];

// Windows names the month first in the US only. Other languages keep the order GNOME has for them.
function longDate(date) {
    const [language] = GLib.get_language_names();
    if (/^C(\.|$)/.test(language) || language.startsWith('en_US') || language === 'en')
        return date.format('%A, %B %-d');
    return language.startsWith('en') ? date.format('%A, %-d %B') : null;
}

// The number of a day with a dot under it. Setting its label again takes that away.
function markDay(button) {
    const face = new St.Widget({layout_manager: new Clutter.BinLayout(), x_expand: true, y_expand: true});
    face.add_child(new St.Label({text: button.label, x_expand: true, y_expand: true, x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER}));
    face.add_child(new St.Widget({style_class: 'win11-day-dot', x_expand: true, y_expand: true, x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.END}));
    button.child = face;
    button.accessible_name = `${GLib.DateTime.new_from_unix_local(button._date.getTime() / 1000).format('%A, %x')}, has events`;
}

export class CalendarDress {
    constructor(host, dateMenu) {
        this._host = host;
        this._menu = dateMenu;
        this._undo = [];
        for (const step of ['_days', '_hideTheirs', '_panels', '_notifications', '_dateRow', '_events', '_clocks', '_focus', '_size', '_keys'])
            attempt(() => this[step]());
    }

    _later(step) {
        this._undo.push(step);
    }

    // Days without a leading zero, the year always beside the month, two letters for each weekday, a dot under days with events.
    _days() {
        const calendar = this._menu._calendar;
        if (!calendar?._update || !calendar._monthLabel)
            return;
        const before = calendar._update, dress = this;
        const write = () => {
            const date = GLib.DateTime.new_from_unix_local(calendar._selectedDate.getTime() / 1000);
            calendar._monthLabel.text = date.format('%OB %Y');
            calendar._buttons?.forEach(b => {
                b.label = String(b._date.getDate());
                // Said for each, or the ones with a dot would make their column wider, back and forth with every click.
                b.x_expand = true;
                b.x_align = Clutter.ActorAlign.CENTER;
                b.y_expand = false;
                if (b.has_style_class_name('calendar-day-with-events'))
                    markDay(b);
            });
            // GNOME makes them starting with today's weekday, so each says itself which one it is.
            children(calendar).filter(x => x.has_style_class_name?.('calendar-day-heading'))
                .forEach(heading => (heading.text = [...heading.accessible_name].slice(0, 2).join('')));
            // The header is made anew now and then.
            const {_topBox: top, _monthLabel: label, _backButton: back, _forwardButton: forward} = calendar;
            if (back && forward && top?.get_first_child() !== label) {
                top.set_child_at_index(label, 0);
                label.x_align = Clutter.ActorAlign.START;
                back.child = new St.Icon({gicon: this._host.icon('chevron-up-symbolic')});
                forward.child = new St.Icon({gicon: this._host.icon('chevron-down-symbolic')});
            }
        };
        calendar._update = function () {
            before.call(this);
            write();
            // It comes by here for every day that is chosen and every event that changes.
            dress._agenda?.refresh();
        };
        write();
        this._later(() => {
            delete calendar._update;
            // The header takes the days with it, so they are made again too.
            if (calendar._buildHeader && calendar._rebuildCalendar) {
                calendar._buildHeader();
                calendar._rebuildCalendar();
                calendar._update();
            }
        });
    }

    // GNOME's own lists of events and clocks make room for those below. They go on working out of sight.
    _hideTheirs() {
        for (const item of [this._menu._clocksItem, this._menu._eventsItem]) {
            if (!item?._sync)
                continue;
            const id = item.connect('notify::visible', () => item.visible && item.hide());
            item.hide();
            this._later(() => {
                item.disconnect(id);
                item._sync();
            });
        }
    }

    // Windows stacks notifications above the calendar; GNOME puts them side by side.
    _panels() {
        const {menu, _messageList: messages, _calendar: calendar} = this._menu;
        const area = messages?.get_parent(), column = calendar?.get_parent();
        if (!(area instanceof St.BoxLayout) || column?.get_parent() !== area)
            return;
        setVertical(area, true);
        messages.y_expand = true;
        menu.box.add_style_class_name('win11-panels');
        this._column = column;
        const both = [messages, column];
        both.forEach(panel => {
            panel.add_style_class_name('win11-panel');
            this._host.acrylic?.behind(panel, {within: menu.box});
        });
        this._later(() => {
            setVertical(area, false);
            menu.box.remove_style_class_name('win11-panels');
            both.forEach(panel => {
                this._host.acrylic?.release(panel);
                panel.remove_style_class_name('win11-panel');
            });
        });
    }

    // "Notifications", the bell for do not disturb and Clear all on top, and the text for none below them.
    _notifications() {
        const list = this._menu._messageList, clear = list?._clearButton, dnd = list?._dndButton, placeholder = list?._placeholder;
        const row = clear?.get_parent(), column = list?._scrollView?.get_parent();
        if (placeholder && column && placeholder.get_parent() === list) {
            // It lies behind the list, which only works in a tall one. Here it gets a row of its own.
            const align = placeholder.x_align, {_label: label, _icon: icon} = placeholder, text = label?.text;
            move(placeholder, column);
            placeholder.x_align = Clutter.ActorAlign.CENTER;
            if (text === 'No Notifications')
                label.text = 'No new notifications';
            icon?.hide();
            this._later(() => {
                placeholder.x_align = align;
                if (label)
                    label.text = text;
                icon?.show();
                if (placeholder.get_parent() === column)
                    move(placeholder, list);
            });
        }
        if (clear?.label === 'Clear') {
            clear.label = 'Clear all';
            this._later(() => (clear.label = 'Clear'));
        }
        if (!row || !column || row.get_parent() !== column)
            return;
        const [, index] = placeIn(row), {x_expand: expand} = clear;
        column.set_child_at_index(row, 0);
        row.add_style_class_name('win11-panel-head');
        const title = new St.Label({text: 'Notifications', style_class: 'win11-panel-title', x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        row.insert_child_at_index(title, 0);
        clear.x_expand = false;
        this._later(() => {
            title.destroy();
            clear.x_expand = expand;
            row.remove_style_class_name('win11-panel-head');
            column.set_child_at_index(row, Math.min(index, column.get_n_children() - 1));
        });
        const words = dnd?.label_actor, face = dnd?.child;
        if (!dnd || !face)
            return;
        // The switch stays what it is, as it holds the setting; only the bell is shown for it.
        words?.hide();
        dnd.child = new St.Icon({gicon: this._host.icon('bell-off-symbolic'), icon_size: 16});
        dnd.add_style_class_name('win11-dnd');
        this._host.tooltips.attach(dnd, () => (dnd.checked ? 'Do not disturb is on' : 'Do not disturb is off'));
        this._later(() => {
            this._host.tooltips.detach(dnd);
            dnd.remove_style_class_name('win11-dnd');
            dnd.child = face;
            words?.show();
        });
    }

    // Friday, January 1, and the arrow that folds everything below it.
    _dateRow() {
        const today = this._menu._date, column = this._column, {_dayLabel: day, _dateLabel: date} = today ?? {};
        if (!column || !day || !date || today.get_parent() !== column)
            return;
        const write = when => {
            const now = GLib.DateTime.new_from_unix_local(when.getTime() / 1000);
            const text = longDate(now);
            if (text)
                day.text = text;
            date.visible = !text;
        };
        const before = today.setDate;
        today.setDate = function (when) {
            before.call(this, when);
            write(when);
        };
        write(new Date());
        const row = new St.BoxLayout({style_class: 'win11-date-row', x_expand: true});
        const arrow = new St.Icon({gicon: this._host.icon('chevron-down-symbolic'), icon_size: 12});
        const fold = new St.Button({style_class: 'win11-fold', child: arrow, can_focus: true, y_align: Clutter.ActorAlign.CENTER});
        column.insert_child_at_index(row, 0);
        move(today, row);
        row.add_child(fold);
        const {settings} = this._host, rest = () => children(column).filter(c => c !== row);
        const shown = new Map(rest().map(c => [c, c.visible]));
        const sync = () => {
            const folded = settings.get_boolean('calendar-folded');
            for (const actor of rest())
                actor.visible = !folded && (shown.get(actor) ?? true);
            arrow.gicon = this._host.icon(folded ? 'chevron-up-symbolic' : 'chevron-down-symbolic');
            fold.accessible_name = folded ? 'Show the calendar' : 'Hide the calendar';
            row[folded ? 'add_style_class_name' : 'remove_style_class_name']('folded');
        };
        fold.connect('clicked', () => settings.set_boolean('calendar-folded', !settings.get_boolean('calendar-folded')));
        const id = settings.connect('changed::calendar-folded', sync);
        this._sync = sync;
        sync();
        this._later(() => {
            settings.disconnect(id);
            rest().forEach(actor => (actor.visible = shown.get(actor) ?? true));
            move(today, column);
            row.destroy();
            delete today.setDate;
            date.show();
            today.setDate(new Date());
        });
    }

    // Under the month: the events of the day that is chosen, and adding one.
    _events() {
        const {_calendar: calendar} = this._menu, column = this._column;
        if (!column || !calendar?._selectedDate)
            return;
        const agenda = this._agenda = new Agenda(this._host, this._menu, date => {
            const day = GLib.DateTime.new_from_unix_local(date.getTime() / 1000);
            return longDate(day) ?? day.format('%A, %x');
        });
        column.add_child(agenda.actor);
        // GNOME keeps the size of everything while another day than today is chosen, so nothing could be folded then.
        const layout = column.get_parent().get_parent()?.layout_manager;
        const id = calendar.connect('selected-date-changed', () => {
            if (layout?.frozen)
                layout.frozen = false;
        });
        this._sync?.();
        this._later(() => {
            calendar.disconnect(id);
            this._agenda = null;
            agenda.destroy();
        });
    }

    _clocks() {
        const column = this._column, {_calendar: calendar} = this._menu;
        if (!column || calendar.get_parent() !== column)
            return;
        const clocks = this._world = new WorldClocks(this._host, this._menu);
        column.insert_child_below(clocks.actor, calendar);
        this._sync?.();
        this._later(() => {
            this._world = null;
            clocks.destroy();
        });
    }

    // On a low screen everything is closer together, as the notifications get what the calendar leaves them.
    _size() {
        const {menu} = this._menu, {box} = menu;
        const fit = () => {
            const source = menu.sourceActor ?? this._menu, at = Main.layoutManager.findIndexForActor(source);
            const high = Main.layoutManager.getWorkAreaForMonitor(at).height / scaleFactor() - (this._world?.rows ?? 0) * 60;
            for (const [name, below] of [['win11-short', 760], ['win11-tiny', 640]])
                box[high < below ? 'add_style_class_name' : 'remove_style_class_name'](name);
        };
        const owner = {};
        menu.connectObject('open-state-changed', (_m, open) => open && fit(), owner);
        this._host.settings.connectObject('changed::calendar-clocks', fit, owner);
        fit();
        this._later(() => {
            menu.disconnectObject(owner);
            this._host.settings.disconnectObject(owner);
            ['win11-short', 'win11-tiny'].forEach(name => box.remove_style_class_name(name));
        });
    }

    // Whether the keyboard or the mouse is being used, for the ring of the focus.
    _keys() {
        const {menu} = this._menu, {box} = menu, owner = {};
        const mouse = () => box.remove_style_class_name('win11-keys');
        menu.actor.connectObject('captured-event', (_a, event) => {
            const type = event.type();
            if (type === Clutter.EventType.KEY_PRESS)
                box.add_style_class_name('win11-keys');
            else if (type === Clutter.EventType.BUTTON_PRESS || type === Clutter.EventType.TOUCH_BEGIN)
                mouse();
            return Clutter.EVENT_PROPAGATE;
        }, owner);
        menu.connectObject('open-state-changed', (_m, open) => open || mouse(), owner);
        this._later(() => {
            menu.actor.disconnectObject(owner);
            menu.disconnectObject(owner);
            mouse();
        });
    }

    // Focus: a session without notifications, as on the Focus page of Settings, whose program does the work.
    _focus() {
        const program = focusProgram(), column = this._column;
        if (!program || !column)
            return;
        const icon = name => new St.Icon({gicon: this._host.icon(name), icon_size: 14});
        const button = (name, accessible_name) => new St.Button({style_class: 'win11-focus-step', child: icon(name), accessible_name, can_focus: true, y_align: Clutter.ActorAlign.CENTER});
        const row = new St.BoxLayout({style_class: 'win11-focus-row', x_expand: true});
        const less = button('subtract-symbolic', 'Less time'), more = button('add-symbolic', 'More time');
        const length = new St.Label({style_class: 'win11-focus-length', x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        const face = new St.BoxLayout({style_class: 'win11-focus-face'}), sign = icon('play-symbolic');
        const word = new St.Label({text: 'Focus', y_align: Clutter.ActorAlign.CENTER});
        face.add_child(sign);
        face.add_child(word);
        const go = new St.Button({style_class: 'win11-focus-go', child: face, can_focus: true, y_align: Clutter.ActorAlign.CENTER});
        [less, length, more, go].forEach(c => row.add_child(c));
        column.add_child(row);
        let minutes = 30, ends = 0;
        const draw = () => {
            const left = Math.ceil((ends - Date.now() / 1000) / 60), on = left > 0;
            less.visible = more.visible = !on;
            less.reactive = minutes > 5;
            more.reactive = minutes < 240;
            length.text = on ? `${left} min${left === 1 ? '' : 's'} left` : `${minutes} mins`;
            word.text = on ? 'End session' : 'Focus';
            sign.gicon = this._host.icon(on ? 'stop-symbolic' : 'play-symbolic');
        };
        const note = Gio.File.new_for_path(GLib.build_filenamev([GLib.get_user_state_dir(), 'win11-settings/focus.json']));
        const cancellable = new Gio.Cancellable();
        const look = () => note.load_contents_async(cancellable, (_f, result) => {
            let now = {};
            try {
                now = JSON.parse(new TextDecoder().decode(note.load_contents_finish(result)[1]));
            } catch {
                // None so far.
            }
            if (cancellable.is_cancelled())
                return;
            ends = now.token && Number(now.ends) || 0;
            minutes = Number(now.minutes) || 30;
            draw();
        });
        const step = by => {
            minutes = Math.min(240, Math.max(5, (by > 0 ? Math.floor(minutes / 5) : Math.ceil(minutes / 5)) * 5 + by));
            draw();
        };
        less.connect('clicked', () => step(-5));
        more.connect('clicked', () => step(5));
        go.connect('clicked', () => {
            const on = ends > Date.now() / 1000;
            try {
                Gio.Subprocess.new(['python3', program, ...on ? ['stop'] : ['start', `${minutes}`]], Gio.SubprocessFlags.NONE);
            } catch (e) {
                logError(e, 'win11-taskbar: focus');
            }
        });
        const monitor = note.monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, null);
        monitor.connect('changed', look);
        this._menu.menu.connectObject('open-state-changed', (_m, open) => open && look(), this);
        this._menu._clock.connectObject('notify::clock', () => this._menu.menu.isOpen && draw(), this);
        draw();
        look();
        this._sync?.();
        this._later(() => {
            cancellable.cancel();
            monitor.cancel();
            this._menu.menu.disconnectObject(this);
            this._menu._clock.disconnectObject(this);
            row.destroy();
        });
    }

    destroy() {
        // The last one first, so that everything is where the step before left it.
        this._undo.reverse().forEach(attempt);
        this._undo = [];
    }
}

// The program beside our Settings, when that is installed.
function focusProgram() {
    const command = [GLib.find_program_in_path('win11-settings'), `${GLib.get_home_dir()}/.local/bin/win11-settings`]
        .find(path => path && GLib.file_test(path, GLib.FileTest.EXISTS));
    if (!command)
        return null;
    const file = Gio.File.new_for_path(command);
    const target = file.query_info('standard::symlink-target', Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, null).get_symlink_target();
    const real = target ? file.get_parent().resolve_relative_path(target) : file;
    const program = real.get_parent().get_child('winsettings/focustimer.py').get_path();
    return GLib.file_test(program, GLib.FileTest.EXISTS) ? program : null;
}
