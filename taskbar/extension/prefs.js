// Windows 11 Taskbar - the settings window.
// SPDX-License-Identifier: GPL-3.0-or-later
import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import Gtk from 'gi://Gtk';

import {ExtensionPreferences} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

const PLACES = ['Behind the arrow', 'On the taskbar', 'Far left'];

export default class Win11TaskbarPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const settings = this.getSettings();
        window._settings = settings;
        window.set_default_size(620, 720);
        const page = new Adw.PreferencesPage({title: 'Taskbar', icon_name: 'emblem-system-symbolic'});
        window.add(page);

        const look = this._group(page, 'Taskbar');
        const alignment = new Adw.ComboRow({title: 'Alignment', subtitle: 'Where Start and the app icons sit',
            model: Gtk.StringList.new(['Center', 'Left'])});
        alignment.selected = settings.get_string('alignment') === 'left' ? 1 : 0;
        alignment.connect('notify::selected', () => settings.set_string('alignment', alignment.selected ? 'left' : 'center'));
        look.add(alignment);
        this._switch(look, settings, 'show-search', 'Search button');
        this._switch(look, settings, 'show-task-view', 'Task view button');
        this._switch(look, settings, 'all-displays', 'Show on every display');
        this._switch(look, settings, 'isolate-workspaces', 'Only windows of the current desktop',
            'Otherwise windows on all virtual desktops are shown');

        const behaviour = this._group(page, 'Behavior');
        this._switch(behaviour, settings, 'super-opens-start', 'Super key opens Start', 'Otherwise it opens the GNOME overview');
        this._switch(behaviour, settings, 'banners-bottom-right', 'Notifications above the clock', 'Otherwise at the top of the screen');

        this._switch(behaviour, settings, 'hide-replaced-apps', 'Hide GNOME\u2019s Settings and Files in Start', 'While the Windows 11 style ones are installed and in use');

        this._switch(behaviour, settings, 'transparency', 'Transparency effects', 'The taskbar and menus let blurred colors of what is behind them through');
        this._switch(behaviour, settings, 'windows-keys', 'Windows keyboard shortcuts', 'Super with A, N, S, Q, X, R, M, Home and Shift+S, in place of GNOME\u2019s own');
        this._switch(behaviour, settings, 'shake-to-minimize', 'Title bar window shake', 'Shaking a window by its title bar minimizes all others');

        this._switch(behaviour, settings, 'calendar-clocks', 'Clocks for other places in the calendar', 'Cities are added in Settings, under Date & time');

        const snap = this._group(page, 'Snap windows');
        this._switch(snap, settings, 'snap-windows', 'Snap windows');
        for (const [key, title] of [
            ['snap-hover-maximize', 'Show snap layouts when I hover over a window\u2019s maximize button'],
            ['snap-drag-top', 'Show snap layouts when I drag a window to the top of my screen'],
            ['snap-suggest', 'When I snap a window, suggest what I can snap next to it'],
        ])
            settings.bind('snap-windows', this._switch(snap, settings, key, title), 'sensitive', Gio.SettingsBindFlags.GET);

        const switching = this._group(page, 'Alt+Tab and desktops');
        this._switch(switching, settings, 'alt-tab', 'Windows 11 style Alt+Tab');
        this._switch(switching, settings, 'alt-tab-all-desktops', 'Show windows from all desktops in Alt+Tab');
        this._switch(switching, settings, 'task-view', 'Windows 11 style Task view', 'Desktops stay until you close them');

        const start = this._group(page, 'Start');
        const pins = new Adw.ActionRow({title: 'Pinned apps', subtitle: 'Right-click an app in Start to pin or unpin it'});
        const reset = new Gtk.Button({label: 'Reset', valign: Gtk.Align.CENTER});
        const sync = () => (reset.sensitive = settings.get_strv('start-pinned').length > 0);
        settings.connect('changed::start-pinned', sync);
        sync();
        reset.connect('clicked', () => settings.reset('start-pinned'));
        pins.add_suffix(reset);
        start.add(pins);

        this._trayIcons(page, settings);
        this._parked(page, settings);
    }

    _group(page, title, description = '') {
        const group = new Adw.PreferencesGroup({title, description});
        page.add(group);
        return group;
    }

    _switch(group, settings, key, title, subtitle = '') {
        const row = new Adw.SwitchRow({title, subtitle});
        settings.bind(key, row, 'active', Gio.SettingsBindFlags.DEFAULT);
        group.add(row);
        return row;
    }

    _trayIcons(page, settings) {
        const group = this._group(page, 'Other icons', 'Icons of apps and other extensions');
        const known = Object.entries(settings.get_value('tray-known').deepUnpack())
            .sort(([, a], [, b]) => a.localeCompare(b));
        if (known.length === 0)
            group.add(new Adw.ActionRow({title: 'None seen so far'}));
        for (const [key, name] of known) {
            const row = new Adw.ComboRow({title: name, use_markup: false, model: Gtk.StringList.new(PLACES)});
            const lists = ['', 'tray-visible', 'tray-left'];
            row.selected = Math.max(0, lists.findIndex(l => l && settings.get_strv(l).includes(key)));
            row.connect('notify::selected', () => {
                lists.forEach((list, i) => {
                    if (!list)
                        return;
                    const rest = settings.get_strv(list).filter(k => k !== key);
                    settings.set_strv(list, i === row.selected ? [...rest, key] : rest);
                });
            });
            group.add(row);
        }
    }

    _parked(page, settings) {
        const parked = settings.get_strv('parked');
        const group = this._group(page, 'Your previous dock and top bar',
            'These extensions are paused while the taskbar is on. Turning it off, here or with “win11-taskbar off”, brings them back as they were.');
        const names = parked.length ? parked.map(uuid => uuid.split('@')[0]).join(', ') : 'None';
        group.add(new Adw.ActionRow({title: 'Paused', subtitle: names, use_markup: false}));
        const off = new Adw.ActionRow({title: 'Go back to the old dock and top bar'});
        const button = new Gtk.Button({label: 'Turn off', valign: Gtk.Align.CENTER});
        button.connect('clicked', () => {
            const shell = new Gio.Settings({schema_id: 'org.gnome.shell'});
            shell.set_strv('enabled-extensions', shell.get_strv('enabled-extensions').filter(u => u !== this.uuid));
        });
        off.add_suffix(button);
        group.add(off);
    }
}
