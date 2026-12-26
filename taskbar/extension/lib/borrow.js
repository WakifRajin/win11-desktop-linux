// GNOME settings that have to be different while the taskbar is on. What they
// were is written down first, in the extension's own settings, so that they
// can be put back even after a crash; win11-taskbar and leftovers.py do that too.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

export class Borrowed {
    constructor(settings) {
        this._settings = settings;
        this._schemas = new Map();
    }

    _schema(id) {
        if (!this._schemas.has(id))
            this._schemas.set(id, new Gio.Settings({schema_id: id}));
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

    giveBack(only = () => true) {
        const notes = this._notes();
        for (const [name, was] of Object.entries(notes)) {
            if (!only(name))
                continue;
            const [schema, key] = name.split(' ');
            const settings = this._schema(schema);
            if (was)
                settings.set_value(key, GLib.Variant.parse(null, was, null, null));
            else
                settings.reset(key);
            delete notes[name];
        }
        this._write(notes);
        Gio.Settings.sync();
    }
}
