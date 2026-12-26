// Finds the pages of our Settings app, and what is on them. The app is asked once for the list.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';

import {lookup, openSettings, SETTINGS_APP, settingsCommand} from './menus.js';

export class SettingsSearch {
    title = 'Settings';

    _load() {
        this._entries ??= new Promise(resolve => {
            const [, args] = GLib.shell_parse_argv(`${settingsCommand()} --search-entries`);
            const process = Gio.Subprocess.new(args, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE);
            process.communicate_utf8_async(null, null, (_p, result) => {
                try {
                    resolve(JSON.parse(process.communicate_utf8_finish(result)[1]));
                } catch {
                    this._entries = null;   // asked again next time
                    resolve([]);
                }
            });
        });
        return this._entries;
    }

    // The same order as in the app: names that start with the text, then names, then other words.
    async find(terms, most) {
        const words = terms.map(t => t.toLocaleLowerCase()).filter(t => t), text = words.join(' ');
        const found = [];
        for (const [page, title, more, where] of await this._load()) {
            const name = title.toLocaleLowerCase(), named = name.split(/\s+/), all = `${name} ${more}`.toLocaleLowerCase().split(/\s+/);
            if (!words.length || !words.every(w => all.some(x => x.startsWith(w))))
                continue;
            const rank = name.startsWith(text) ? 0 : words.every(w => named.some(x => x.startsWith(w))) ? 1 : 2;
            found.push({page, title, where, rank});
        }
        const app = lookup(SETTINGS_APP);
        return found.sort((a, b) => a.rank - b.rank || a.title.length - b.title.length).slice(0, most).map(({page, title, where}) => ({
            title, subtitle: where, kind: 'Settings',
            icon: size => new St.Icon({gicon: app.get_icon(), icon_size: size}),
            activate: () => openSettings(page),
        }));
    }
}
