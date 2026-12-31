// What has been copied: texts and pictures, the last ones first, and those that were pinned for good.
// It stays in the memory of this computer. Only what is pinned is written down, readable for the user alone.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import St from 'gi://St';

const MOST = 25;                                        // as in Windows, without those that are pinned
const LONGEST = 1 << 20, LARGEST = 8 << 20, ALL = 32 << 20;     // bytes: of a text, of a picture, of all pictures
const SETTLE = 50;                                      // ms: some programs copy one thing in several steps
const SECRET = ['x-kde-passwordManagerHint', 'application/x-nautilus-secret', 'org.nspasteboard.ConcealedType'];
const TEXTS = ['text/plain;charset=utf-8', 'UTF8_STRING', 'text/plain'];
const CLIPBOARD = Meta.SelectionType.SELECTION_CLIPBOARD;

// Survives the lock screen, which switches extensions off, but not logging out.
let items = null;
let count = 0;

const path = () => GLib.build_filenamev([GLib.get_user_data_dir(), 'win11-taskbar', 'clipboard.json']);

export class Clipboard {
    constructor(settings) {
        this._settings = settings;
        this._selection = global.display.get_selection();
        this._changed = null;
        items ??= this._load();
        settings.connectObject('changed::clipboard-history', () => this._sync(), 'changed::clipboard-cleared', () => this.clear(), this);
        this._sync();
    }

    get on() {
        return this._settings.get_boolean('clipboard-history');
    }

    get items() {
        return [...items.filter(i => i.pinned), ...items.filter(i => !i.pinned)];
    }

    // fn is called after every change.
    connectChanged(fn) {
        this._changed = fn;
    }

    _sync() {
        this._selection.disconnectObject(this);
        this._stop();
        if (this.on)
            this._selection.connectObject('owner-changed', (_s, type, source) => type === CLIPBOARD && source && !this._own && this._later(), this);
        else
            this.clear();
        this._changed?.();
    }

    // What is being read already is finished: two copies in quick succession are both remembered.
    _later() {
        if (this._id)
            GLib.source_remove(this._id);
        this._id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, SETTLE, () => {
            this._id = 0;
            this._take();
            return GLib.SOURCE_REMOVE;
        });
    }

    _take() {
        const kinds = this._selection.get_mimetypes(CLIPBOARD);
        // Neither passwords nor files, as in Windows.
        if (kinds.some(k => SECRET.includes(k) || k.startsWith('x-special/')))
            return;
        const text = TEXTS.find(k => kinds.includes(k));
        if (text) {
            this._read(text, LONGEST, bytes => {
                const words = new TextDecoder().decode(bytes.toArray()).replace(/\0+$/, '');
                if (words.trim())
                    this._add({text: words});
            });
        } else if (kinds.includes('image/png')) {
            this._read('image/png', LARGEST, bytes => this._add({bytes}));
        }
    }

    _read(kind, most, done) {
        const cancellable = this._cancellable ??= new Gio.Cancellable(), stream = Gio.MemoryOutputStream.new_resizable();
        const turn = this._turn = (this._turn ?? 0) + 1;
        this._selection.transfer_async(CLIPBOARD, kind, most + 1, stream, cancellable, (s, result) => {
            try {
                s.transfer_finish(result);
                stream.close(null);
                const bytes = stream.steal_as_bytes();
                // A slow one that is overtaken by the next does not come out on top of it.
                if (!cancellable.is_cancelled() && turn > (this._done ?? 0) && bytes.get_size() > 0 && bytes.get_size() <= most) {
                    this._done = turn;
                    done(bytes);
                }
            } catch {
                // Its program is gone.
            }
        });
    }

    _add(item) {
        const same = items.find(i => (item.text !== undefined ? i.text === item.text : i.bytes?.equal(item.bytes)));
        if (same)
            items.splice(items.indexOf(same), 1);
        items.unshift(same ?? {...item, id: ++count, pinned: false});
        let room = ALL, n = 0;
        items = items.filter(i => i.pinned || (++n <= MOST && (room -= i.bytes?.get_size() ?? 0) >= 0));
        this._changed?.();
    }

    remove(item) {
        items = items.filter(i => i !== item);
        if (item.pinned)
            this._save();
        this._changed?.();
    }

    pin(item, on) {
        item.pinned = on;
        this._save();
        this._changed?.();
    }

    // All but what is pinned.
    clear() {
        items = items.filter(i => i.pinned);
        this._changed?.();
    }

    // Makes it what is pasted next.
    put(item) {
        const clipboard = St.Clipboard.get_default();
        this._own = true;
        try {
            if (item.text !== undefined)
                clipboard.set_text(St.ClipboardType.CLIPBOARD, item.text);
            else
                clipboard.set_content(St.ClipboardType.CLIPBOARD, 'image/png', item.bytes);
        } finally {
            this._own = false;
        }
    }

    // Puts a text there for one moment only. Returns a function that puts back what was there, as far as it is known.
    lend(text) {
        const last = items.find(i => !i.pinned) ?? null;
        this.put({text});
        return () => last && this.put(last);
    }

    _load() {
        try {
            const [, data] = GLib.file_get_contents(path());
            return JSON.parse(new TextDecoder().decode(data)).map(({text, image}) => ({id: ++count, pinned: true,
                ...image ? {bytes: GLib.Bytes.new(GLib.base64_decode(image))} : {text: `${text}`}}));
        } catch {
            return [];
        }
    }

    _save() {
        const pinned = items.filter(i => i.pinned).map(i => (i.bytes ? {image: GLib.base64_encode(i.bytes.toArray())} : {text: i.text}));
        try {
            if (pinned.length) {
                GLib.mkdir_with_parents(GLib.path_get_dirname(path()), 0o700);
                GLib.file_set_contents_full(path(), new TextEncoder().encode(JSON.stringify(pinned)), GLib.FileSetContentsFlags.CONSISTENT, 0o600);
            } else {
                GLib.unlink(path());
            }
        } catch (e) {
            logError(e, 'win11-taskbar: clipboard');
        }
    }

    // forGood: not only while the screen is locked.
    _stop() {
        if (this._id)
            GLib.source_remove(this._id);
        this._id = 0;
        this._cancellable?.cancel();
        this._cancellable = null;
    }

    destroy(forGood) {
        this._stop();
        this._changed = null;
        this._selection.disconnectObject(this);
        this._settings.disconnectObject(this);
        if (forGood)
            items = null;
    }
}
