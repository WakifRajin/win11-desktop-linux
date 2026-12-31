// The panel of Win+V and Win+.: what has been copied, emoji, kaomoji and symbols. What is chosen goes into the text that
// was being written. All of it is made only when it is first opened.
import Clutter from 'gi://Clutter';
import Cogl from 'gi://Cogl';
import GdkPixbuf from 'gi://GdkPixbuf';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {accelerator} from './borrow.js';
import {Clipboard} from './clipboard.js';
import {Flyout, monitorInUse, scaleFactor} from './flyout.js';
import {glide} from './glide.js';
import {pillButton} from './startPieces.js';
import {backend, VERTICAL} from './versions.js';

const COLUMNS = 8, CELL = 42, HEADER = 34, WIDE = COLUMNS * CELL;
const RECENT = 24;
const TONES = ['', '🏻', '🏼', '🏽', '🏾', '🏿'];
const FIRST = ['😀', '😂', '🥰', '😎', '😭', '👍', '🙏', '❤️', '🎉', '🔥', '✨', '🤔', '😅', '👀', '💯', '🥲'];
const TERMINAL = /term|konsole|kitty|alacritty|ghostty|kgx|console|ptyxis|tilix|foot|guake/i;
const PAGES = [['recent', 'Most recently used', 'recent-symbolic'], ['emoji', 'Emoji', 'emoji-symbolic'], ['kaomoji', 'Kaomoji', 'kaomoji-symbolic'],
    ['symbols', 'Symbols', 'symbols-symbolic'], ['clipboard', 'Clipboard history', 'clipboard-symbolic']];
// GNOME has Super+V for its notifications, and its input method Super+. for emoji.
export const BORROWS = ['org.gnome.shell.keybindings toggle-message-tray', 'org.freedesktop.ibus.panel.emoji hotkey'];
const wait = ms => new Promise(resolve => GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
    resolve();
    return GLib.SOURCE_REMOVE;
}));

export class Characters {
    constructor(host) {
        this._host = host;
        const {settings} = host;
        this.clipboard = new Clipboard(settings);
        this._takeKeys();
        settings.connectObject('changed::windows-keys', () => this._takeKeys(), this);      // that gives all of them back
        const {NORMAL, POPUP} = Shell.ActionMode;
        this._keys = {'open-clipboard': 'clipboard', 'open-emoji': 'recent'};
        for (const [name, page] of Object.entries(this._keys))
            Main.wm.addKeybinding(name, settings, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT, NORMAL | POPUP, () => this.toggle(page));
        // Where the text cursor is, as far as programs tell.
        Main.inputMethod.connectObject('cursor-location-changed', (_m, rect) => {
            this._caret = rect.get_width() || rect.get_height() ? [rect.get_x(), rect.get_y(), rect.get_width(), rect.get_height()] : null;
        }, this);
    }

    _takeKeys() {
        const {settings, borrowed} = this._host;
        const own = new Set(['open-clipboard', 'open-emoji'].flatMap(name => settings.get_strv(name)).map(accelerator));
        BORROWS.forEach(name => borrowed.takeKeys(...name.split(' '), own));
    }

    toggle(page) {
        if (this.panel?.isOpen) {
            const other = this.panel.page !== page && !(page === 'recent' && this.panel.page !== 'clipboard');
            if (other)
                this.panel.show(page);
            else
                this.panel.close();
            return;
        }
        this.panel ??= new Panel(this._host, this.clipboard);
        this.panel.popup(page, Main.inputMethod.currentFocus ? this._caret : null);
    }

    destroy(forGood) {
        Object.keys(this._keys).forEach(name => Main.wm.removeKeybinding(name));
        Main.inputMethod.disconnectObject(this);
        this._host.settings.disconnectObject(this);
        this.panel?.destroy();
        this.panel = null;
        this.clipboard.destroy(forGood);
    }
}

const iconButton = (host, icon, name, clicked, style = '') => {
    const button = new St.Button({style_class: `win11-char-button ${style}`, accessible_name: name, track_hover: true, y_align: Clutter.ActorAlign.CENTER,
        child: new St.Icon({gicon: host.icon(icon), style_class: 'win11-small-icon'})});
    button.connect('clicked', clicked);
    return button;
};

class Panel extends Flyout {
    constructor(host, clipboard) {
        super(host, Main.layoutManager.dummyCursor, {styleClass: 'win11-chars', side: St.Side.TOP, slide: 16});
        this._clipboard = clipboard;
        this._settings = host.settings;
        this._work = Promise.resolve();
        this._data = JSON.parse(new TextDecoder().decode(host.dir.get_child('data').get_child('characters.json').load_contents(null)[1]));

        const tabs = new St.BoxLayout({style_class: 'win11-char-tabs'});
        this._tabs = new Map(PAGES.map(([id, title, icon]) => {
            const mark = new St.Widget({style_class: 'win11-char-mark', x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.END, x_expand: true, y_expand: true});
            const face = new St.Widget({style_class: 'win11-char-face', layout_manager: new Clutter.BinLayout()});
            face.add_child(new St.Icon({gicon: host.icon(icon), style_class: 'popup-menu-icon', x_expand: true, y_expand: true,
                x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER}));
            face.add_child(mark);
            const button = new St.Button({style_class: 'win11-char-tab', accessible_name: title, track_hover: true, child: face});
            button.connect('clicked', () => this.show(id));
            tabs.add_child(button);
            return [id, button];
        }));
        tabs.add_child(new St.Widget({x_expand: true}));
        tabs.add_child(iconButton(host, 'close-symbolic', 'Close', () => this.close(), 'close'));
        this.box.add_child(tabs);

        this._entry = new St.Entry({style_class: 'win11-search-entry win11-char-search', hint_text: 'Search', can_focus: true, x_expand: true,
            primary_icon: new St.Icon({gicon: host.icon('search-symbolic'), style_class: 'win11-small-icon'})});
        this._entry.clutter_text.connect('text-changed', () => this._fill());
        this.box.add_child(this._entry);

        this._head = new St.BoxLayout({style_class: 'win11-char-head'});
        this._head.add_child(new St.Label({text: 'Clipboard', x_expand: true, y_align: Clutter.ActorAlign.CENTER}));
        this._clear = new St.Button({style_class: 'win11-pill-button', label: 'Clear all', track_hover: true});
        this._clear.connect('clicked', () => clipboard.clear());
        this._head.add_child(this._clear);
        this.box.add_child(this._head);

        this._list = new CharList(this);
        this.box.add_child(this._list.scroll);
        this._cards = new St.BoxLayout({...VERTICAL, style_class: 'win11-clips', x_expand: true});
        this._clips = glide(new St.ScrollView({style_class: 'win11-char-scroll', x_expand: true, y_expand: true, hscrollbar_policy: St.PolicyType.NEVER, child: this._cards}));
        this.box.add_child(this._clips);

        this._groups = new St.BoxLayout({style_class: 'win11-char-groups'});
        this.box.add_child(this._groups);

        this.actor.connect('captured-event', (_a, event) => (event.type() === Clutter.EventType.KEY_PRESS ? this._onKey(event) : Clutter.EVENT_PROPAGATE));
        clipboard.connectChanged(() => this.isOpen && this.page === 'clipboard' && this._fill());
    }

    // caret: where text is being written, if that is known.
    popup(page, caret) {
        const area = Main.layoutManager.getWorkAreaForMonitor(monitorInUse().index), s = scaleFactor();
        this._window = global.display.focus_window;
        this._writes = !!Main.inputMethod.currentFocus;
        const inside = caret && caret[0] >= area.x && caret[0] < area.x + area.width && caret[1] >= area.y && caret[1] < area.y + area.height;
        const [x, y, w, h] = inside ? caret : [area.x + area.width - 200 * s, area.y + area.height - 4 * s, 1, 1];
        Main.layoutManager.setDummyCursorGeometry(x, y, w, h + (inside ? 8 * s : 0));
        this.show(page);
        this.open();
        this._entry.clutter_text.grab_key_focus();
        if (page !== 'clipboard')
            this._warmUp();
    }

    // Every emoji takes a while the first time it is needed, which would hold up scrolling. So they are looked up a few at
    // a time while the panel is open and nothing else is going on.
    _warmUp() {
        this._cold ??= this._data.emoji.flatMap(([, , all]) => all.map(([text]) => text));
        if (this._warmId || !this._cold.length)
            return;
        const label = new St.Label({style_class: 'win11-char', opacity: 0});
        this._list.sheet.add_child(label);
        this._warmId = GLib.timeout_add(GLib.PRIORITY_LOW, 12, () => {
            const until = GLib.get_monotonic_time() + 1500;
            while (label.mapped && this._cold.length && GLib.get_monotonic_time() < until) {
                label.text = this._cold.shift();
                label.get_preferred_width(-1);
            }
            if (label.mapped && this._cold.length)
                return GLib.SOURCE_CONTINUE;
            this._warmId = 0;
            label.destroy();
            return GLib.SOURCE_REMOVE;
        });
    }

    show(page) {
        this.page = page;
        for (const [id, button] of this._tabs)
            button[id === page ? 'add_style_class_name' : 'remove_style_class_name']('on');
        const clips = page === 'clipboard';
        this._entry.visible = this._list.scroll.visible = !clips;
        this._clips.visible = clips;
        this._list.onSection = null;
        this._groups.destroy_all_children();
        this._groups.visible = page === 'emoji';
        if (this._entry.text)
            this._entry.text = '';      // fills it
        else
            this._fill();
        if (page === 'emoji')
            this._buildGroups();
        if (this.isOpen) {
            (clips ? this.actor : this._entry.clutter_text).grab_key_focus();
            if (!clips)
                this._warmUp();
        }
    }

    get tone() {
        return this._settings.get_int('emoji-tone');
    }

    _emoji([text, name, toned]) {
        return {text: this.tone && toned ? toned.replaceAll('*', TONES[this.tone]) : text, name};
    }

    _fill() {
        if (this.page === 'clipboard') {
            this._fillClips();
            return;
        }
        this._head.hide();
        const words = this._entry.text.toLowerCase().split(/\s+/).filter(Boolean), {emoji, kaomoji, symbols} = this._data;
        const sections = [];
        const faces = (title, all) => sections.push({title, wide: true, cells: all.map(text => ({text, name: text}))});
        if (words.length) {
            const rank = name => {
                const own = name.split(/[ :,-]+/);
                return words.every(w => own.some(o => o.startsWith(w))) ? own[0].startsWith(words[0]) ? 0 : 1 : -1;
            };
            const find = all => all.map(e => [rank(e[1]), e]).filter(([r]) => r >= 0).sort((a, b) => a[0] - b[0]).map(([, e]) => e);
            const found = find(emoji.flatMap(([, , all]) => all)), signs = find(symbols.flatMap(([, all]) => all));
            const lines = kaomoji.filter(([title]) => words.every(w => title.toLowerCase().includes(w)));
            if (found.length)
                sections.push({title: 'Emoji', cells: found.map(e => this._emoji(e))});
            lines.forEach(([title, all]) => faces(`Kaomoji: ${title}`, all));
            if (signs.length)
                sections.push({title: 'Symbols', cells: signs.map(([text, name]) => ({text, name}))});
        } else if (this.page === 'recent') {
            const used = this._settings.get_strv('emoji-recent'), long = t => /^[\x21-\x7e]{2,}$/.test(t) || [...t].length > 3 && !/\p{Extended_Pictographic}/u.test(t);
            const short = used.filter(t => !long(t)).slice(0, RECENT), wide = used.filter(long).slice(0, 9);
            if (short.length)
                sections.push({title: 'Most recently used', cells: short.map(text => ({text, name: text}))});
            if (wide.length)
                faces('Kaomoji', wide);
            sections.push({title: 'Emoji', more: 'emoji', cells: FIRST.map(text => ({text, name: text}))});
            if (!wide.length)
                sections.push({title: 'Kaomoji', more: 'kaomoji', wide: true, cells: kaomoji[1][1].slice(0, 6).map(text => ({text, name: text}))});
            sections.push({title: 'Symbols', more: 'symbols', cells: ['—', '…', '•', '©', '®', '™', '°', '±', '×', '÷', '≈', '≠', '→', '✓', '€', '£'].map(text => ({text, name: text}))});
        } else if (this.page === 'emoji') {
            emoji.forEach(([title, , all]) => sections.push({title, tones: title === 'People', cells: all.map(e => this._emoji(e))}));
        } else if (this.page === 'kaomoji') {
            kaomoji.forEach(([title, all]) => faces(title, all));
        } else {
            symbols.forEach(([title, all]) => sections.push({title, cells: all.map(([text, name]) => ({text, name}))}));
        }
        this._list.set(sections, words.length > 0);
    }

    _buildGroups() {
        const all = this._data.emoji.map(([title, icon], i) => {
            const button = new St.Button({style_class: 'win11-char-group', label: icon, accessible_name: title, track_hover: true, x_expand: true});
            button.connect('clicked', () => {
                if (this._entry.text)
                    this._entry.text = '';
                this._list.goTo(i);
            });
            this._groups.add_child(button);
            return button;
        });
        this._list.onSection = i => all.forEach((b, k) => b[k === i && !this._entry.text ? 'add_style_class_name' : 'remove_style_class_name']('on'));
        this._list.onSection(0);
    }

    changeTone() {
        this._settings.set_int('emoji-tone', (this.tone + 1) % TONES.length);
        const at = this._list.value;
        this._fill();
        this._list.value = at;
    }

    // -- what has been copied ------------------------------------------------------------

    _fillClips() {
        const {on, items} = this._clipboard, host = this.host;
        this._head.show();
        this._clear.visible = on && items.some(i => !i.pinned);
        const focus = this._card?.item;
        this._card = null;
        this._cards.destroy_all_children();
        if (!on || !items.length) {
            const page = new St.BoxLayout({...VERTICAL, style_class: 'win11-clips-empty', x_expand: true});
            page.add_child(new St.Icon({gicon: host.icon('clipboard-symbolic'), style_class: 'win11-clips-picture'}));
            for (const [text, style] of on ? [['Nothing here', 'title'], ['You’ll see your clipboard history here once you’ve copied something.', 'text']]
                : [['Let’s get started', 'title'], ['Turn on clipboard history to copy and view multiple items.', 'text']]) {
                const label = new St.Label({text, style_class: style, x_align: Clutter.ActorAlign.CENTER});
                label.clutter_text.set({line_wrap: true, line_alignment: Pango.Alignment.CENTER, ellipsize: Pango.EllipsizeMode.NONE});
                page.add_child(label);
            }
            if (!on) {
                const button = new St.Button({style_class: 'win11-accent-button', label: 'Turn on', x_align: Clutter.ActorAlign.CENTER, track_hover: true});
                button.connect('clicked', () => this._settings.set_boolean('clipboard-history', true));
                page.add_child(button);
            }
            this._cards.add_child(page);
            return;
        }
        items.forEach(item => this._cards.add_child(this._clip(item)));
        const same = this._cards.get_children().find(c => c.item === focus);
        if (same)
            this._select(same);
    }

    _clip(item) {
        const {host} = this, row = new St.BoxLayout({x_expand: true});
        const card = new St.Button({style_class: 'win11-clip', track_hover: true, x_expand: true, child: row, accessible_name: item.text?.slice(0, 200) ?? 'Picture'});
        card.item = item;
        if (item.text !== undefined) {
            // Only what fits in there, or the longest text takes longest.
            const label = new St.Label({text: item.text.trim().slice(0, 400).split('\n').slice(0, 5).join('\n'), x_expand: true, style_class: 'win11-clip-text'});
            label.clutter_text.set({line_wrap: true, line_wrap_mode: Pango.WrapMode.WORD_CHAR, ellipsize: Pango.EllipsizeMode.END});
            row.add_child(label);
        } else {
            const picture = new St.Widget({style_class: 'win11-clip-picture', x_align: Clutter.ActorAlign.START, y_align: Clutter.ActorAlign.CENTER});
            const at = new St.Bin({x_expand: true, x_align: Clutter.ActorAlign.START, child: picture});
            row.add_child(at);
            this._draw(item, picture);
        }
        const tools = new St.BoxLayout({...VERTICAL, style_class: 'win11-clip-tools', y_align: Clutter.ActorAlign.CENTER});
        tools.add_child(iconButton(host, 'delete-symbolic', 'Delete', () => this._clipboard.remove(item)));
        tools.add_child(iconButton(host, item.pinned ? 'unpin-symbolic' : 'pin-symbolic', item.pinned ? 'Unpin' : 'Pin', () => this._clipboard.pin(item, !item.pinned)));
        row.add_child(tools);
        card.connect('clicked', () => this.paste(item));
        return card;
    }

    _draw(item, picture) {
        const most = [250, 96].map(v => v * scaleFactor());
        const show = ({image, width, height}) => {
            const k = Math.min(1, most[0] / width, most[1] / height);
            picture.set_size(Math.round(width * k), Math.round(height * k));
            picture.set_content(image);
        };
        if (item.preview) {
            show(item.preview);
            return;
        }
        const alive = {yes: true};
        picture.set_size(...most.map(v => v / 2));
        picture.connect('destroy', () => (alive.yes = false));
        const stream = Gio.MemoryInputStream.new_from_bytes(item.bytes);
        GdkPixbuf.Pixbuf.new_from_stream_at_scale_async(stream, most[0] * 1.5, most[1] * 1.5, true, null, (_s, result) => {
            try {
                const p = GdkPixbuf.Pixbuf.new_from_stream_finish(result), image = imageOf(p);
                item.preview = {image, width: p.get_width() / 1.5, height: p.get_height() / 1.5};
                if (alive.yes)
                    show(item.preview);
            } catch {
                // Not a picture after all. The card stays empty, and pasting still gives what was copied.
            }
        });
    }

    _select(card) {
        this._card?.remove_style_class_name('selected');
        this._card = card;
        card.add_style_class_name('selected');
        reveal(this._clips, card);
    }

    // -- keys ----------------------------------------------------------------------------

    _onKey(event) {
        const symbol = event.get_key_symbol(), enter = [Clutter.KEY_Return, Clutter.KEY_KP_Enter, Clutter.KEY_ISO_Enter].includes(symbol);
        if (symbol === Clutter.KEY_Tab || symbol === Clutter.KEY_ISO_Left_Tab) {
            const ids = PAGES.map(([id]) => id), step = symbol === Clutter.KEY_Tab ? 1 : ids.length - 1;
            this.show(ids[(ids.indexOf(this.page) + step) % ids.length]);
            return Clutter.EVENT_STOP;
        }
        if (this.page === 'clipboard') {
            const cards = this._cards.get_children().filter(c => c.item), at = cards.indexOf(this._card);
            if (!cards.length)
                return Clutter.EVENT_PROPAGATE;
            if (symbol === Clutter.KEY_Down || symbol === Clutter.KEY_Up)
                this._select(cards[Math.clamp(at + (symbol === Clutter.KEY_Down ? 1 : -1), 0, cards.length - 1)]);
            else if (enter)
                this.paste((this._card ?? cards[0]).item);
            else if (symbol === Clutter.KEY_Delete && this._card)
                this._clipboard.remove(this._card.item);
            else
                return Clutter.EVENT_PROPAGATE;
            return Clutter.EVENT_STOP;
        }
        const {Left, Right, Up, Down} = {Left: Clutter.KEY_Left, Right: Clutter.KEY_Right, Up: Clutter.KEY_Up, Down: Clutter.KEY_Down};
        const inText = this._entry.text && !this._list.chosen;
        if ([Up, Down].includes(symbol) || [Left, Right].includes(symbol) && !inText) {
            this._list.move(symbol);
            return Clutter.EVENT_STOP;
        }
        if (enter) {
            this._list.choose();
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    }

    onEscape() {
        if (!this._entry.text || this.page === 'clipboard')
            return false;
        this._entry.text = '';
        return true;
    }

    // -- into the text -------------------------------------------------------------------

    // The panel stays, so one can follow another.
    insert(text) {
        const used = this._settings.get_strv('emoji-recent').filter(t => t !== text);
        this._settings.set_strv('emoji-recent', [text, ...used].slice(0, RECENT + 9));
        this._work = this._work.then(() => this._write(text)).catch(e => logError(e, 'win11-taskbar'));
    }

    async _write(text) {
        const {flyouts} = this.host ?? {};
        if (!flyouts)
            return;
        // Whoever holds the keys gets the text, and for now that is this panel.
        const lent = this.isOpen && flyouts.activeMenu === this && flyouts._grab && flyouts._grabParams;
        if (lent) {
            this._lent = true;
            Main.popModal(flyouts._grab);
            flyouts._grab = null;
        } else if (this.isOpen) {
            this.close(0);
        }
        try {
            await wait(20);
            for (let i = 0; this._writes && !Main.inputMethod.currentFocus && i < 12; i++)
                await wait(15);
            if (Main.inputMethod.currentFocus) {
                Main.inputMethod.commit(text);
                await wait(20);
            } else if (global.display.focus_window) {
                const back = this._clipboard.lend(text);
                await this._pressPaste();
                await wait(250);        // the program has to fetch it first
                back();
            }
        } finally {
            this._takeKeys();
        }
    }

    _takeKeys() {
        if (!this._lent)
            return;
        this._lent = false;
        const {flyouts} = this.host;
        flyouts._grab = Main.pushModal(this.actor, flyouts._grabParams);
        this._entry.clutter_text.grab_key_focus();
    }

    paste(item) {
        this._clipboard.put(item);
        this.close(0);
        this._work = this._work.then(async () => {
            await wait(60);
            await this._pressPaste();
        }).catch(e => logError(e, 'win11-taskbar'));
    }

    async _pressPaste() {
        const window = global.display.focus_window;
        if (!window)
            return;
        this._keyboard ??= backend().get_default_seat().create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
        const keys = [Clutter.KEY_Control_L, ...TERMINAL.test(window.get_wm_class() ?? '') ? [Clutter.KEY_Shift_L] : [], Clutter.KEY_v];
        const press = (key, state) => this._keyboard.notify_keyval(GLib.get_monotonic_time(), key, state);
        keys.forEach(key => press(key, Clutter.KeyState.PRESSED));
        await wait(15);
        keys.reverse().forEach(key => press(key, Clutter.KeyState.RELEASED));
    }

    close(animate) {
        this._takeKeys();       // or there would be nothing to give back
        super.close(animate);
    }

    destroy() {
        this._takeKeys();
        if (this._warmId)
            GLib.source_remove(this._warmId);
        this._clipboard.connectChanged(null);
        this._keyboard = null;
        super.destroy();
    }
}

function imageOf(pixbuf) {
    const image = St.ImageContent.new_with_preferred_size(pixbuf.get_width(), pixbuf.get_height());
    const data = [pixbuf.read_pixel_bytes(), pixbuf.get_has_alpha() ? Cogl.PixelFormat.RGBA_8888 : Cogl.PixelFormat.RGB_888, pixbuf.get_width(), pixbuf.get_height(), pixbuf.get_rowstride()];
    // Since 48 it wants to know where it will be drawn.
    if (image.set_bytes.length > 5)
        image.set_bytes(global.stage.context.get_backend().get_cogl_context(), ...data);
    else
        image.set_bytes(...data);
    return image;
}

function reveal(scroll, actor) {
    const bar = scroll.vadjustment, {y1, y2} = actor.get_allocation_box();
    if (y1 < bar.value)
        bar.value = y1;
    else if (y2 > bar.value + bar.page_size)
        bar.value = y2 - bar.page_size;
}

// Two thousand characters in rows, of which there are only as many as can be seen.
class CharList {
    constructor(panel) {
        this._panel = panel;
        this._rows = [];
        this._cells = [];
        this._shown = new Map();
        this._spare = [];
        this.chosen = null;
        this.sheet = new St.Widget({layout_manager: new Clutter.FixedLayout()});
        const box = new St.BoxLayout({...VERTICAL});
        box.add_child(this.sheet);
        this.scroll = glide(new St.ScrollView({style_class: 'win11-char-scroll', x_expand: true, y_expand: true, hscrollbar_policy: St.PolicyType.NEVER, child: box}));
        this.scroll.vadjustment.connect('notify::value', () => this._draw());
        this.scroll.vadjustment.connect('notify::page-size', () => this._draw());
    }

    get value() {
        return this.scroll.vadjustment.value;
    }

    set value(v) {
        this.scroll.vadjustment.value = v;
        this._draw();
    }

    // first: choose the first one, for Enter.
    set(sections, first) {
        const s = scaleFactor();
        let y = 0;
        const rows = this._rows = [], cells = this._cells = [];
        const add = (high, row) => {
            rows.push({...row, y, high: high * s});
            y += high * s;
        };
        this._starts = sections.map(({title, cells: all, wide, more, tones}) => {
            const start = y;
            add(HEADER, {title, more, tones});
            let line = [], used = 0;
            const flush = () => line.length && add(CELL, {cells: line, wide});
            for (const cell of all) {
                // Kaomoji take two, three or more places.
                const width = wide ? Math.min(COLUMNS, Math.max(2, Math.ceil(([...cell.text].length * 11 + 14) / CELL))) : 1;
                if (used + width > COLUMNS) {
                    flush();
                    line = [];
                    used = 0;
                }
                const placed = {...cell, x: used, width, row: rows.length, index: cells.length};
                line.push(placed);
                cells.push(placed);
                used += width;
            }
            flush();
            return start;
        });
        this.sheet.set_size(WIDE * s, y + 8 * s);
        for (const row of this._shown.keys())
            this._drop(row);
        this.chosen = first ? cells[0] ?? null : null;
        this._none ??= this._message();
        this._none.visible = !cells.length;
        this.value = 0;
    }

    _message() {
        const label = new St.Label({text: 'We couldn’t find anything', style_class: 'win11-char-none'});
        this.sheet.add_child(label);
        label.set_size(WIDE * scaleFactor(), 60 * scaleFactor());
        return label;
    }

    _draw() {
        const {value, page_size: page} = this.scroll.vadjustment, near = CELL * scaleFactor();
        const from = value - near, to = value + Math.max(page, 300 * scaleFactor()) + near;
        const seen = new Set(this._rows.filter(r => r.y + r.high > from && r.y < to));
        for (const row of this._shown.keys()) {
            if (!seen.has(row))
                this._drop(row);
        }
        for (const row of seen) {
            if (!this._shown.has(row))
                this._shown.set(row, row.cells ? this._line(row) : this._title(row));
        }
        this._mark();
        const at = this._starts?.findLastIndex(y => y <= value + near) ?? 0;
        if (at !== this._at) {
            this._at = at;
            this.onSection?.(at);
        }
    }

    _drop(row) {
        const actor = this._shown.get(row);
        this._shown.delete(row);
        if (row.cells && this._spare.length < 12) {
            actor.hide();
            this._spare.push(actor);
        } else {
            actor.destroy();
        }
    }

    _title({title, more, tones, y, high}) {
        const line = new St.BoxLayout({style_class: 'win11-char-title'});
        line.set_position(0, y);
        line.set_size(WIDE * scaleFactor(), high);
        line.add_child(new St.Label({text: title, x_expand: true, y_align: Clutter.ActorAlign.CENTER}));
        if (tones) {
            const button = new St.Button({style_class: 'win11-char-tone', label: `✋${TONES[this._panel.tone]}`, accessible_name: 'Skin tone', track_hover: true, y_align: Clutter.ActorAlign.CENTER});
            button.connect('clicked', () => this._panel.changeTone());
            line.add_child(button);
        }
        if (more) {
            const button = pillButton('See more', this._panel.host.icon('chevron-right-symbolic'));
            button.connect('clicked', () => this._panel.show(more));
            line.add_child(button);
        }
        this.sheet.add_child(line);
        return line;
    }

    _line(row) {
        const s = scaleFactor();
        let line = this._spare.pop();
        if (!line) {
            line = new St.Widget({layout_manager: new Clutter.FixedLayout()});
            line.buttons = Array.from({length: COLUMNS}, () => {
                const button = new St.Button({style_class: 'win11-char', track_hover: true});
                button.connect('clicked', () => this._panel.insert(button.cell.text));
                button.connect('notify::hover', () => button.hover && this.chosen && this._choose(null));
                line.add_child(button);
                return button;
            });
            this.sheet.add_child(line);
        }
        line.set_position(0, row.y);
        line.buttons.forEach((button, i) => {
            const cell = button.cell = row.cells[i] ?? null;
            button.visible = !!cell;
            if (!cell)
                return;
            button.set_position(cell.x * CELL * s, 0);
            button.set_size(cell.width * CELL * s, CELL * s);
            button[row.wide ? 'add_style_class_name' : 'remove_style_class_name']('wide');
            if (button.label !== cell.text)
                button.label = cell.text;
            button.accessible_name = cell.name;
        });
        line.show();
        return line;
    }

    _mark() {
        for (const [row, line] of this._shown) {
            if (row.cells)
                line.buttons.forEach(b => b[b.cell && b.cell === this.chosen ? 'add_style_class_name' : 'remove_style_class_name']('selected'));
        }
    }

    _choose(cell) {
        this.chosen = cell;
        if (cell) {
            const row = this._rows[cell.row], bar = this.scroll.vadjustment, title = this._rows[cell.row - 1]?.title ? HEADER * scaleFactor() : 0;
            if (row.y - title < bar.value)
                bar.value = row.y - title;
            else if (row.y + row.high > bar.value + bar.page_size)
                bar.value = row.y + row.high - bar.page_size;
        }
        this._mark();
    }

    move(symbol) {
        const cells = this._cells, now = this.chosen;
        if (!cells.length)
            return;
        if (!now) {
            const top = this._rows.findIndex(r => r.cells && r.y >= this.value - 1);
            this._choose(this._rows[top]?.cells[0] ?? cells[0]);
            return;
        }
        if (symbol === Clutter.KEY_Left || symbol === Clutter.KEY_Right) {
            this._choose(cells[Math.clamp(now.index + (symbol === Clutter.KEY_Right ? 1 : -1), 0, cells.length - 1)]);
            return;
        }
        const step = symbol === Clutter.KEY_Down ? 1 : -1;
        let row = now.row + step;
        while (this._rows[row] && !this._rows[row].cells)
            row += step;
        const line = this._rows[row]?.cells;
        if (line)
            this._choose(line.findLast(c => c.x <= now.x) ?? line[0]);
    }

    choose() {
        if (this.chosen)
            this._panel.insert(this.chosen.text);
    }

    goTo(section) {
        this._choose(null);
        this.value = Math.min(this._starts[section], this.scroll.vadjustment.upper - this.scroll.vadjustment.page_size);
    }
}
