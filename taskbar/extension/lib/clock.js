// The two-line clock and the notification bell, shown inside the top bar's own
// date button so that its calendar and notification list come along.
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {setVertical, VERTICAL} from './versions.js';

// To another place, as visible as it was: Clutter shows whatever gets a parent.
function move(actor, parent) {
    const {visible} = actor;
    actor.get_parent().remove_child(actor);
    parent.insert_child_at_index(actor, 0);
    actor.visible = visible;
}

export class Clock {
    constructor(host, dateMenu) {
        this._host = host;
        this._dateMenu = dateMenu;
        this._original = dateMenu._clockDisplay.get_parent();
        this._original.hide();

        this.actor = new St.BoxLayout({style_class: 'win11-clock'});
        const lines = new St.BoxLayout({...VERTICAL, y_align: Clutter.ActorAlign.CENTER, y_expand: true});
        this._time = line();
        this._date = line();
        lines.add_child(this._time);
        lines.add_child(this._date);
        this.actor.add_child(lines);
        this._bell = new St.Icon({style_class: 'win11-bell', y_align: Clutter.ActorAlign.CENTER});
        this.actor.add_child(this._bell);
        dateMenu.insert_child_at_index(this.actor, 0);

        const {interfaceSettings} = host.theme;
        dateMenu._clock.connectObject('notify::clock', () => this._update(), this);
        interfaceSettings.connectObject('changed::clock-format', () => this._update(), this);
        dateMenu._indicator.connectObject(
            'notify::visible', () => this._updateBell(),
            'notify::icon-name', () => this._updateBell(), this);
        this._unread = dateMenu._indicator.visible;
        const tray = Main.messageTray;
        const watch = source => source.connectObject(
            'notification-added', (_s, notification) => this._setUnread(!notification.isTransient || this._unread),
            'notify::count', () => this._setUnread(this._unread && tray.getSources().some(s => s.count > 0)), this);
        tray.getSources().forEach(watch);
        tray.connectObject('source-added', (_t, source) => watch(source), this);
        dateMenu.menu.connectObject('open-state-changed', () => {
            this._setUnread(false);
            // GNOME can leave "No Notifications" above the notifications that came in at login.
            dateMenu._messageList?._sync?.();
        }, this);
        host.tooltips.attach(dateMenu, () => {
            if (dateMenu.menu.isOpen)
                return '';
            return tipText(interfaceSettings);
        });

        this._rearrange();
        this._update();
        this._updateBell();
    }

    _update() {
        const now = GLib.DateTime.new_now_local();
        this._time.text = timeText(this._host.theme.interfaceSettings, now);
        this._date.text = now.format('%x');
    }

    // Filled from when a notification comes in until the list is opened.
    _setUnread(unread) {
        this._unread = unread && !this._dateMenu.menu.isOpen;
        this._updateBell();
    }

    _updateBell() {
        const {visible, icon_name: name} = this._dateMenu._indicator;
        const quiet = visible && name === 'notifications-disabled-symbolic';
        const unread = this._unread && !quiet;
        if (quiet)
            this._bell.icon_name = name;
        else
            this._bell.gicon = this._host.icon(unread ? 'bell-filled-symbolic' : 'bell-symbolic');
        if (unread)
            this._bell.add_style_class_name('unread');
        else
            this._bell.remove_style_class_name('unread');
    }

    // Windows stacks notifications above the calendar; GNOME puts them side by side.
    _rearrange() {
        const messages = this._dateMenu._messageList;
        this._area = messages?.get_parent();
        if (!(this._area instanceof St.BoxLayout)) {
            this._area = null;
            return;
        }
        setVertical(this._area, true);
        messages.y_expand = true;

        // "No Notifications" lies behind the Do Not Disturb row, which only
        // works in a tall list. Here it gets a row of its own above that.
        const placeholder = messages._placeholder, column = messages._scrollView?.get_parent();
        if (placeholder?.get_parent() === messages && column) {
            move(placeholder, column);
            this._placeholder = {placeholder, column, messages, align: placeholder.x_align};
            placeholder.x_align = Clutter.ActorAlign.CENTER;
        }
    }

    _restorePlaceholder() {
        if (!this._placeholder)
            return;
        const {placeholder, column, messages, align} = this._placeholder;
        this._placeholder = null;
        placeholder.x_align = align;
        if (placeholder.get_parent() !== column)
            return;
        move(placeholder, messages);
    }

    destroy() {
        const {interfaceSettings} = this._host.theme;
        this._host.tooltips.detach(this._dateMenu);
        this._dateMenu._clock.disconnectObject(this);
        this._dateMenu._indicator.disconnectObject(this);
        this._dateMenu.menu.disconnectObject(this);
        Main.messageTray.disconnectObject(this);
        Main.messageTray.getSources().forEach(source => source.disconnectObject(this));
        interfaceSettings.disconnectObject(this);
        this._restorePlaceholder();
        if (this._area)
            setVertical(this._area, false);
        this.actor.destroy();
        this._original.show();
    }
}

// The clock on the other displays' bars. The calendar opens above the one that was clicked.
export const SideClock = GObject.registerClass(
class Win11SideClock extends St.Button {
    _init(host) {
        super._init({style_class: 'win11-side-clock', reactive: true, can_focus: true, track_hover: true,
            accessible_name: 'Clock', y_expand: true});
        const {interfaceSettings} = host.theme, {dateMenu} = Main.panel.statusArea;
        const lines = new St.BoxLayout({...VERTICAL, y_align: Clutter.ActorAlign.CENTER});
        const time = line(), date = line();
        lines.add_child(time);
        lines.add_child(date);
        this.child = lines;
        const update = () => {
            const now = GLib.DateTime.new_now_local();
            time.text = timeText(interfaceSettings, now);
            date.text = now.format('%x');
        };
        dateMenu._clock.connectObject('notify::clock', update, this);
        interfaceSettings.connectObject('changed::clock-format', update, this);
        update();

        const {menu} = dateMenu;
        this.pressFromFlyout = () => {
            if (menu.isOpen) {
                menu.close();
                return;
            }
            giveBack();
            menu.sourceActor = this;
            menu.open();
        };
        const giveBack = () => {
            if (this._backId)
                GLib.source_remove(this._backId);
            this._backId = 0;
            if (menu.sourceActor === this)
                menu.sourceActor = dateMenu;
        };
        this.connect('clicked', this.pressFromFlyout);
        menu.connectObject('open-state-changed', (_m, open) => {
            if (open && menu.sourceActor === this) {
                this.add_style_pseudo_class('checked');
                dateMenu.remove_style_pseudo_class('active');
                return;
            }
            this.remove_style_pseudo_class('checked');
            // The click that closed it still has to see whose calendar it was.
            if (menu.sourceActor === this && !this._backId) {
                this._backId = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
                    this._backId = 0;
                    giveBack();
                    return GLib.SOURCE_REMOVE;
                });
            }
        }, this);
        host.tooltips.attach(this, () => menu.isOpen ? '' : tipText(interfaceSettings));
        this.connect('destroy', () => {
            if (menu.isOpen && menu.sourceActor === this)
                menu.close();
            giveBack();
        });
    }
});

function timeText(settings, now) {
    const seconds = settings.get_boolean('clock-show-seconds') ? ':%S' : '';
    return now.format(settings.get_string('clock-format') === '12h'
        ? `%-l:%M${seconds} %p` : `%H:%M${seconds}`).trim();
}

function tipText(settings) {
    const now = GLib.DateTime.new_now_local();
    return `${now.format('%A, %B %-d, %Y')}\n${timeText(settings, now)}`;
}

function line() {
    const label = new St.Label({x_align: Clutter.ActorAlign.END});
    label.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;
    return label;
}
