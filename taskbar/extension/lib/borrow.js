// GNOME settings that have to be different while the taskbar is on. What they
// were is written down first, in the extension's own settings, so that they
// can be put back even after a crash; win11-taskbar and leftovers.py do that too.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

// The same keys, however they are written.
export const accelerator = text => (text.toLowerCase().match(/<[^>]+>|[^<>]+/g) ?? []).sort().join('');

const MEDIA_KEYS = 'org.gnome.settings-daemon.plugins.media-keys';

// GNOME's service for the media keys looks at the "-static" shortcuts only when the ones without it change, so those are
// changed and put back.
export function readVolumeKeysAgain() {
    const schema = Gio.SettingsSchemaSource.get_default().lookup(MEDIA_KEYS, true);
    if (!schema)
        return;
    const settings = new Gio.Settings({schema_id: MEDIA_KEYS});
    for (const key of ['up', 'down', 'mute'].flatMap(w => [`volume-${w}-quiet`, `volume-${w}`])) {
        if (!schema.has_key(key))
            continue;
        const own = settings.get_user_value(key);
        settings.set_strv(key, [...settings.get_strv(key), '']);
        Gio.Settings.sync();
        if (own)
            settings.set_value(key, own);
        else
            settings.reset(key);
    }
    Gio.Settings.sync();
}

export class Borrowed {
    constructor(settings) {
        this._settings = settings;
        this._schemas = new Map();
    }

    _schema(id) {
        // Asking for one that is not installed would end the shell.
        if (!this._schemas.has(id))
            this._schemas.set(id, Gio.SettingsSchemaSource.get_default().lookup(id, true) ? new Gio.Settings({schema_id: id}) : null);
        return this._schemas.get(id);
    }

    _notes() {
        return this._settings.get_value('borrowed').deepUnpack();
    }

    _write(notes) {
        this._settings.set_value('borrowed', new GLib.Variant('a{ss}', notes));
    }

    set(schema, key, value) {
        const settings = this._schema(schema), name = `${schema} ${key}`, notes = this._notes();
        if (!(name in notes)) {
            // Empty: it had never been changed.
            notes[name] = settings.get_user_value(key)?.print(true) ?? '';
            this._write(notes);
            Gio.Settings.sync();
        }
        if (!settings.get_value(key).equal(value))
            settings.set_value(key, value);
    }

    // Takes those keys that are among `own` away from a shortcut of GNOME's; its others stay.
    takeKeys(schema, key, own) {
        const settings = this._schema(schema);
        if (!settings?.settings_schema.has_key(key))
            return;
        const was = settings.get_strv(key), left = was.filter(k => !own.has(accelerator(k)));
        if (left.length < was.length)
            this.set(schema, key, new GLib.Variant('as', left));
    }

    giveBack(only = () => true) {
        const notes = this._notes();
        let volume = false;
        for (const [name, was] of Object.entries(notes)) {
            if (!only(name))
                continue;
            const [schema, key] = name.split(' ');
            const settings = this._schema(schema);
            delete notes[name];
            if (!settings)
                continue;
            if (was)
                settings.set_value(key, GLib.Variant.parse(null, was, null, null));
            else
                settings.reset(key);
            volume ||= name.startsWith(`${MEDIA_KEYS} volume-`);
        }
        this._write(notes);
        Gio.Settings.sync();
        if (volume)
            readVolumeKeysAgain();
    }
}
