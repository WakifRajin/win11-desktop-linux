// Badges, progress bars and attention requests that apps send for their
// launcher icon (the Unity launcher protocol the Ubuntu dock also uses), and
// the number of notifications waiting for each app.
import Gio from 'gi://Gio';
import {EventEmitter} from 'resource:///org/gnome/shell/misc/signals.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

export class LauncherEntries extends EventEmitter {
    constructor() {
        super();
        this._entries = new Map();
        this._ownName = Gio.DBus.session.own_name('com.canonical.Unity',
            Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT, null, null);
        this._update = Gio.DBus.session.signal_subscribe(null, 'com.canonical.Unity.LauncherEntry', 'Update',
            null, null, Gio.DBusSignalFlags.NONE, (_c, sender, _p, _i, _s, params) => {
                const [uri, props] = params.recursiveUnpack();
                const id = uri.replace(/^application:\/\//, '');
                this._entries.set(id, {...this._entries.get(id), ...props, sender});
                this.emit('changed', id);
            });
        this._gone = Gio.DBus.session.signal_subscribe('org.freedesktop.DBus', 'org.freedesktop.DBus',
            'NameOwnerChanged', '/org/freedesktop/DBus', null, Gio.DBusSignalFlags.NONE,
            (_c, _se, _p, _i, _s, params) => {
                const [name, , owner] = params.deepUnpack();
                if (owner)
                    return;
                for (const [id, entry] of this._entries) {
                    if (entry.sender === name) {
                        this._entries.delete(id);
                        this.emit('changed', id);
                    }
                }
            });

        Main.messageTray.connectObject(
            'source-added', (_t, source) => this._watch(source),
            'source-removed', () => this.emit('changed', null), this);
        Main.messageTray.getSources().forEach(s => this._watch(s));
    }

    _watch(source) {
        source.connectObject('notify::count', () => this.emit('changed', null), this);
        this.emit('changed', null);
    }

    _notifications(id) {
        const bare = id.replace(/\.desktop$/, '');
        return Main.messageTray.getSources()
            .filter(s => (s.app?.get_id() ?? s._appId) === id || s._appId === bare)
            .reduce((n, s) => n + s.unseenCount, 0);
    }

    get(id) {
        const e = this._entries.get(id) ?? {};
        const count = e['count-visible'] ? Number(e.count ?? 0) : 0;
        return {
            count: Math.max(count, this._notifications(id)),
            progress: e['progress-visible'] ? Math.clamp(e.progress ?? 0, 0, 1) : null,
            urgent: !!e.urgent,
        };
    }

    destroy() {
        Gio.DBus.session.signal_unsubscribe(this._update);
        Gio.DBus.session.signal_unsubscribe(this._gone);
        Gio.DBus.session.unown_name(this._ownName);
        Main.messageTray.disconnectObject(this);
        Main.messageTray.getSources().forEach(s => s.disconnectObject(this));
        this.disconnectAll();
    }
}
