// GNOME's Settings and Files make way for ours: their entries go, and what opened them opens ours.
import Gio from 'gi://Gio';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

import {InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {openApp, openFileManager, pageOf, SETTINGS, SETTINGS_APP, lookup, openSettings} from './menus.js';

const FILES = ['org.gnome.Nautilus.desktop', 'nemo.desktop'], EXPLORER = 'win11-file-explorer.desktop';

const KEYS = {'open-settings': () => openApp(SETTINGS), 'open-file-explorer': () => openFileManager()};

export class OldApps {
    constructor(host) {
        this._settings = host.settings;
        const old = this;
        this._injections = new InjectionManager();
        // The shell's own menus open the pages of GNOME's Settings as apps.
        this._injections.overrideMethod(Shell.App.prototype, 'activate', original => function () {
            const id = this.get_id(), page = pageOf(id);
            const open = page && this.state === Shell.AppState.STOPPED && (id !== SETTINGS || old.replacement(id));
            if (!open || !openSettings(page))
                original.call(this);
        });
        for (const [name, fn] of Object.entries(KEYS))
            Main.wm.addKeybinding(name, this._settings, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT, Shell.ActionMode.NORMAL, fn);
    }

    // The app that stands in for this one, or null.
    replacement(id) {
        if (!this._settings.get_boolean('hide-replaced-apps'))
            return null;
        if (id === SETTINGS)
            return lookup(SETTINGS_APP);
        if (FILES.includes(id) && Gio.AppInfo.get_default_for_type('inode/directory', false)?.get_id() === EXPLORER)
            return lookup(EXPLORER);
        return null;
    }

    destroy() {
        Object.keys(KEYS).forEach(name => Main.wm.removeKeybinding(name));
        this._injections.clear();
    }
}
