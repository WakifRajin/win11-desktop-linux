// The Run box of Win+R: a program, folder, document or address is typed and opens. What has been run before is in the list
// of the field, which GNOME's own command prompt on Alt+F2 shares. All of it is made only when it is first opened.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as Util from 'resource:///org/gnome/shell/misc/util.js';

import {Flyout, monitorInUse, scaleFactor} from './flyout.js';
import {glide} from './glide.js';
import {lookup, openApp, openFileManager, openSettings, SETTINGS, taskManager, terminalApp} from './menus.js';
import {VERTICAL} from './versions.js';

const WIDTH = 412, MARGIN = 12, ROW = 28, ROWS = 6, KEPT = 26;
const HISTORY = 'command-history';

const settings = page => () => openSettings(page) || openApp(SETTINGS);
const first = (...ids) => () => {
    const id = ids.find(i => lookup(`${i}.desktop`));
    if (!id)
        return false;
    fresh(lookup(`${id}.desktop`));
    return true;
};
const preferred = type => () => {
    const app = lookup(Gio.AppInfo.get_default_for_type(type, false)?.get_id() ?? '');
    if (app)
        fresh(app);
    return !!app;
};
const manager = page => () => {
    const command = lookup('win11-task-manager.desktop')?.get_app_info().get_executable();
    if (command)
        Util.trySpawn([command, page]);
    else if (taskManager())
        openApp(taskManager());
    return !!taskManager();
};
const terminal = () => {
    const app = terminalApp();
    if (app)
        fresh(app);
    return !!app;
};
const files = () => {
    openFileManager();
    return !!Gio.AppInfo.get_default_for_type('inode/directory', false);
};

// What these are called in Windows, and what does the same here.
const KNOWN = {
    'cmd': terminal, 'powershell': terminal, 'pwsh': terminal, 'wt': terminal,
    'explorer': files,
    'taskmgr': manager('processes'), 'resmon': manager('performance'), 'perfmon': manager('performance'),
    'msconfig': manager('startup'), 'services.msc': manager('services'),
    'notepad': preferred('text/plain'), 'iexplore': preferred('x-scheme-handler/https'), 'outlook': preferred('x-scheme-handler/mailto'),
    'calc': first('org.gnome.Calculator', 'org.kde.kcalc', 'galculator'),
    'mspaint': first('org.gimp.GIMP', 'gimp', 'com.github.PintaProject.Pinta', 'pinta', 'org.kde.kolourpaint', 'com.github.maoschanz.drawing'),
    'winword': first('libreoffice-writer', 'org.libreoffice.LibreOffice.writer'),
    'excel': first('libreoffice-calc', 'org.libreoffice.LibreOffice.calc'),
    'powerpnt': first('libreoffice-impress', 'org.libreoffice.LibreOffice.impress'),
    'chrome': first('google-chrome', 'com.google.Chrome', 'chromium', 'chromium-browser', 'chromium_chromium', 'org.chromium.Chromium'),
    'msedge': first('microsoft-edge', 'com.microsoft.Edge'),
    'eventvwr': first('org.gnome.Logs'), 'eventvwr.msc': first('org.gnome.Logs'),
    'regedit': first('ca.desrt.dconf-editor'),
    'charmap': first('org.gnome.Characters', 'org.gnome.CharacterMap', 'gucharmap'),
    'diskmgmt.msc': () => first('org.gnome.DiskUtility')() || settings('disks')(),
    'snippingtool': () => {
        Main.screenshotUI.open().catch(logError);
        return true;
    },
    'control': settings('home'), 'winver': settings('about'), 'msinfo32': settings('about'), 'dxdiag': settings('about'), 'sysdm.cpl': settings('about'),
    'appwiz.cpl': settings('installed-apps'), 'ncpa.cpl': settings('network'), 'inetcpl.cpl': settings('proxy'), 'mmsys.cpl': settings('sound'),
    'desk.cpl': settings('display'), 'main.cpl': settings('mouse'), 'timedate.cpl': settings('time'), 'intl.cpl': settings('language'),
    'powercfg.cpl': settings('power'), 'netplwiz': settings('accounts'), 'devmgmt.msc': settings('devices'), 'cleanmgr': settings('temporary-files'),
    'control printers': settings('printers'), 'fsquirt': settings('bluetooth'),
};
// Programs that only talk in a terminal, and close with what they said when they have none.
const TALKERS = new Set(['bash', 'sh', 'zsh', 'fish', 'dash', 'python', 'python3', 'node', 'top', 'htop', 'btop', 'nvtop', 'nano', 'vim', 'vi', 'nvim',
    'less', 'more', 'man', 'ssh', 'sftp', 'telnet', 'ftp', 'ping', 'traceroute', 'tracepath', 'mtr', 'journalctl', 'dmesg', 'sudo', 'su', 'apt', 'dnf',
    'pacman', 'zypper', 'nmtui', 'watch', 'mc', 'ranger', 'tmux', 'screen', 'gdb', 'bc', 'ip', 'ls', 'df', 'free', 'lsblk', 'lscpu', 'neofetch', 'fastfetch']);
const TERMINALS = [['x-terminal-emulator', '-e'], ['ptyxis', '--'], ['kgx', '--'], ['gnome-terminal', '--'], ['konsole', '-e'], ['xterm', '-e']];
const SITE = /^(www\.\S+|[\w-]+(\.[\w-]+)*\.(com|org|net|edu|gov|io|dev|app|info|me|tv|ai|co|uk|de|fr|eu|in|bd)(:\d+)?([/?#]\S*)?)$/i;

const home = () => GLib.get_home_dir();
const exists = path => GLib.file_test(path, GLib.FileTest.EXISTS);

function places() {
    const special = name => GLib.get_user_special_dir(GLib.UserDirectory[`DIRECTORY_${name}`]) ?? home();
    return {
        'startup': `${GLib.get_user_config_dir()}/autostart`, 'personal': special('DOCUMENTS'), 'documents': special('DOCUMENTS'),
        'downloads': special('DOWNLOAD'), 'desktop': special('DESKTOP'), 'my pictures': special('PICTURES'), 'my music': special('MUSIC'),
        'my video': special('VIDEOS'), 'profile': home(), 'appdata': GLib.get_user_config_dir(), 'local appdata': GLib.get_user_data_dir(),
        'fonts': `${GLib.get_user_data_dir()}/fonts`, 'recyclebinfolder': 'trash:///',
    };
}

// %temp% and its like.
function expand(text) {
    const own = {
        temp: GLib.get_tmp_dir(), tmp: GLib.get_tmp_dir(), userprofile: home(), homepath: home(), appdata: GLib.get_user_config_dir(),
        localappdata: GLib.get_user_data_dir(), username: GLib.get_user_name(), systemdrive: '/',
    };
    return text.replace(/%(\w+)%/g, (all, name) => own[name.toLowerCase()] ?? GLib.getenv(name) ?? all);
}

function openUri(uri) {
    const scheme = uri.split(':')[0];
    const places = ['file', 'trash', 'smb', ...Gio.Vfs.get_default().get_supported_uri_schemes()];        // for the file manager
    if (!places.includes(scheme) && !Gio.AppInfo.get_default_for_uri_scheme(scheme))
        throw new Error(`There is no app to open “${scheme}” addresses with. Install one, and then try again.`);
    Gio.AppInfo.launch_default_for_uri(uri, global.create_app_launch_context(0, -1));
}

// Another window, as Run does not go back to the one that is there.
function fresh(app) {
    if (app.state === Shell.AppState.RUNNING && app.can_open_new_window())
        app.open_new_window(-1);
    else
        app.activate();
}

function inTerminal(argv) {
    const found = TERMINALS.find(([name]) => GLib.find_program_in_path(name));
    if (!found)
        throw new Error('There is no terminal to run it in.');
    Util.trySpawn([...found, ...argv]);
}

function openPath(path, args = []) {
    const file = Gio.File.new_for_path(path), folder = GLib.file_test(path, GLib.FileTest.IS_DIR);
    if (!folder && GLib.file_test(path, GLib.FileTest.IS_EXECUTABLE)) {
        const type = Gio.content_type_guess(path, null)[0];
        // On a disk of Windows every file counts as a program.
        if (!/^(image|audio|video|text\/plain|application\/(pdf|zip|vnd))/.test(type) || args.length) {
            Util.trySpawn([path, ...args]);
            return;
        }
    }
    openUri(file.get_uri());
}

function words(text) {
    try {
        return GLib.shell_parse_argv(text)[1];
    } catch {
        return [text];
    }
}

const visible = () => Shell.AppSystem.get_default().get_installed().filter(info => info.should_show());

// Opens what was typed. Returns false if there is no such thing, and throws if it does not open.
export function run(input, {terminal: wanted = false} = {}) {
    const text = expand(input.trim()), bare = text.replace(/^"([^"]*)"$/, '$1');
    if (!bare)
        return true;
    const scheme = /^([a-z][a-z0-9+.-]+):/i.exec(bare)?.[1].toLowerCase();
    if (scheme === 'ms-settings')
        return openSettings(GLib.shell_quote(bare)) || (openApp(SETTINGS), true);
    if (scheme === 'shell') {
        const name = bare.slice(6).toLowerCase(), at = places()[name];
        if (name === 'appsfolder')
            return settings('installed-apps')() ?? true;
        if (!at)
            return false;
        if (at.startsWith('/'))
            GLib.mkdir_with_parents(at, 0o755);
        openUri(at.startsWith('/') ? Gio.File.new_for_path(at).get_uri() : at);
        return true;
    }
    if (scheme && !exists(bare)) {
        openUri(bare);
        return true;
    }
    if (/^\\\\[^\\]/.test(bare)) {
        openUri(`smb:${encodeURI(bare.replaceAll('\\', '/'))}`);
        return true;
    }
    if (bare === '\\')
        return openPath('/') ?? true;

    const at = name => (/^~(\/|$)/.test(name) ? home() + name.slice(1) : name.startsWith('/') ? name : `${home()}/${name}`);
    const argv = words(text), [name, ...args] = argv;
    if (/^[/~.]/.test(bare)) {
        if (exists(at(bare)))
            return openPath(at(bare)) ?? true;
        if (!args.length || !exists(at(name)))
            return false;
        if (wanted)
            inTerminal([at(name), ...args]);
        else
            openPath(at(name), args);
        return true;
    }

    const program = name ? GLib.find_program_in_path(name) : null;
    if (program) {
        const own = visible().filter(info => GLib.path_get_basename(info.get_executable() ?? '') === name);
        const info = own.find(i => i.get_id() === `${name}.desktop`) ?? (own.length === 1 ? own[0] : null);
        if (wanted || info?.get_boolean('Terminal') || TALKERS.has(name))
            inTerminal(argv);
        else if (info && !args.length && lookup(info.get_id()))
            fresh(lookup(info.get_id()));
        else
            Util.trySpawn(argv);
        return true;
    }
    const short = (name ?? '').toLowerCase().replace(/\.exe$/, '');
    if (short === 'explorer' && args.length && exists(at(args[0])))
        return openPath(at(args[0])) ?? true;
    const known = KNOWN[bare.toLowerCase()] ?? KNOWN[short];
    if (known && known() !== false)
        return true;
    const wish = bare.toLowerCase().replace(/\.exe$/, '');
    const called = info => [info.get_name(), info.get_display_name(), info.get_id()?.replace(/\.desktop$/, ''),
        info.get_id()?.replace(/\.desktop$/, '').split('.').at(-1)].some(n => n?.toLowerCase() === wish);
    const app = visible().map(info => called(info) && lookup(info.get_id())).find(Boolean);
    if (app) {
        fresh(app);
        return true;
    }
    if (exists(at(bare)))
        return openPath(at(bare)) ?? true;
    if (SITE.test(bare)) {
        openUri(`https://${bare}`);
        return true;
    }
    return false;
}

export class Run {
    constructor(host) {
        this._host = host;
    }

    open() {
        this.box ??= new RunBox(this._host);
        this.box.popup();
    }

    destroy() {
        this.box?.destroy();
        this.box = null;
    }
}

const button = (label, clicked) => {
    const actor = new St.Button({label, style_class: 'win11-run-button', can_focus: true, track_hover: true, x_expand: true});
    actor.connect('clicked', clicked);
    return actor;
};

const paragraph = () => {
    const label = new St.Label({style_class: 'win11-run-text', x_expand: true, y_align: Clutter.ActorAlign.CENTER});
    label.clutter_text.set({line_wrap: true, line_wrap_mode: Pango.WrapMode.WORD_CHAR, ellipsize: Pango.EllipsizeMode.NONE});
    return label;
};

class RunBox extends Flyout {
    constructor(host) {
        super(host, Main.layoutManager.dummyCursor, {styleClass: 'win11-run', slide: 16});
        this._completer = new Gio.FilenameCompleter();
        this._completer.connect('got-completion-data', () => this._typed && this._suggest());

        this._title = new St.BoxLayout({style_class: 'win11-run-title', reactive: true});
        this._title.add_child(new St.Icon({gicon: host.icon('run'), icon_size: 16, y_align: Clutter.ActorAlign.CENTER}));
        this._name = new St.Label({text: 'Run', x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        this._title.add_child(this._name);
        const close = new St.Button({style_class: 'win11-run-close', accessible_name: 'Close', track_hover: true,
            child: new St.Icon({gicon: host.icon('close-symbolic'), icon_size: 10, x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER})});
        close.connect('clicked', () => this.close());
        this._title.add_child(close);
        this.box.add_child(this._title);

        this._form = new St.BoxLayout({...VERTICAL, style_class: 'win11-run-form'});
        const top = new St.BoxLayout({style_class: 'win11-run-top'}), text = paragraph();
        top.add_child(new St.Icon({gicon: host.icon('run'), icon_size: 32, y_align: Clutter.ActorAlign.CENTER}));
        text.text = 'Type the name of a program, folder, document, or Internet resource, and it will open for you.';
        top.add_child(text);
        this._form.add_child(top);
        const line = new St.BoxLayout({style_class: 'win11-run-line'});
        line.add_child(new St.Label({text: 'Open:', y_align: Clutter.ActorAlign.CENTER}));
        this._field = new St.Widget({layout_manager: new Clutter.BinLayout(), x_expand: true});
        this._entry = new St.Entry({style_class: 'win11-run-entry', can_focus: true, x_expand: true, accessible_name: 'Open',
            secondary_icon: new St.Icon({gicon: host.icon('chevron-down-symbolic'), icon_size: 10})});
        this._entry.connect('secondary-icon-clicked', () => (this._list.visible ? this._hideList() : this._showList(this._history())));
        this._entry.clutter_text.connect('text-changed', () => this._onText());
        this._field.add_child(this._entry);
        // Without a size of its own, so that the list lies over everything else.
        const over = new St.Widget({layout_manager: new Clutter.FixedLayout(), x_expand: true, y_expand: true,
            x_align: Clutter.ActorAlign.START, y_align: Clutter.ActorAlign.START});
        over.set_size(0, 0);
        this._rows = new St.BoxLayout({...VERTICAL});
        this._list = glide(new St.ScrollView({style_class: 'win11-run-list', hscrollbar_policy: St.PolicyType.NEVER, overlay_scrollbars: true,
            reactive: true, visible: false, child: this._rows}));
        over.add_child(this._list);
        this._field.add_child(over);
        line.add_child(this._field);
        this._form.add_child(line);
        this.box.add_child(this._form);

        this._note = new St.BoxLayout({style_class: 'win11-run-note', visible: false});
        this._note.add_child(new St.Icon({gicon: host.icon('error'), icon_size: 32, y_align: Clutter.ActorAlign.START}));
        this._said = paragraph();
        this._note.add_child(this._said);
        this.box.add_child(this._note);

        this._foot = new St.BoxLayout({style_class: 'win11-run-foot'});
        this._foot.layout_manager.homogeneous = true;
        this._ok = button('OK', () => (this._note.visible ? this._back() : this._go()));
        this._ok.add_style_class_name('first');
        this._foot.add_child(this._ok);
        this._others = [button('Cancel', () => this.close()), button('Browse...', () => this._browse().catch(logError))];
        this._others.forEach(b => this._foot.add_child(b));
        this.box.add_child(this._foot);

        this.actor.connect('captured-event', (_a, event) => this._onEvent(event));
        this.connect('open-state-changed', (_m, open) => {
            if (!open) {
                this._hideList();
                this._drag = null;
            }
        });
    }

    popup(text = null) {
        const area = Main.layoutManager.getWorkAreaForMonitor(monitorInUse().index), s = scaleFactor();
        this._area = area;
        this.actor.set({translation_x: 0, translation_y: 0});
        Main.layoutManager.setDummyCursorGeometry(area.x + Math.round((MARGIN + WIDTH / 2) * s), area.y + area.height, 0, 0);
        this.open();
        if (new Gio.Settings({schema_id: 'org.gnome.desktop.lockdown'}).get_boolean('disable-command-line')) {
            this._tell('Restrictions', 'This has been switched off by the administrator of this computer.', true);
            return;
        }
        this._set(text ?? this._history()[0] ?? '');
        this._back();
    }

    onEscape() {
        if (this._list.visible) {
            this._hideList();
            return true;
        }
        if (this._note.visible && !this._final) {
            this._back();
            return true;
        }
        return false;
    }

    // -- what is typed ------------------------------------------------------------

    _set(text) {
        this._quiet = true;
        this._entry.text = text;
        this._quiet = false;
        this._typed = false;
    }

    _onText() {
        const some = this._entry.text.trim() !== '';
        this._ok.set({reactive: some, can_focus: some});
        if (this._quiet)
            return;
        this._typed = true;
        this._suggest();
    }

    _suggest() {
        const text = this._entry.text, low = text.toLowerCase();
        if (!this.isOpen || !text.trim() || this._note.visible) {
            this._hideList();
            return;
        }
        const found = this._history().filter(h => h.toLowerCase().startsWith(low) && h !== text);
        if (/^[/~]/.test(text))
            found.push(...this._completer.get_completions(text).sort().slice(0, 40).filter(p => p !== text && !found.includes(p)));
        found.length ? this._showList(found) : this._hideList();
    }

    _history() {
        const known = global.settings.settings_schema.has_key(HISTORY) ? global.settings.get_strv(HISTORY) : [];
        return known.reverse().slice(0, KEPT);
    }

    _keep(text) {
        if (!global.settings.settings_schema.has_key(HISTORY))
            return;
        const known = global.settings.get_strv(HISTORY).filter(h => h !== text);
        global.settings.set_strv(HISTORY, [...known, text].slice(-512));
    }

    // -- the list -----------------------------------------------------------------

    _showList(texts) {
        this._rows.destroy_all_children();
        this._at = -1;
        if (!texts.length) {
            this._hideList();
            return;
        }
        for (const text of texts) {
            const label = new St.Label({text, x_expand: true, y_align: Clutter.ActorAlign.CENTER});
            label.clutter_text.ellipsize = Pango.EllipsizeMode.MIDDLE;
            const row = new St.Button({style_class: 'win11-run-row', track_hover: true, x_expand: true, accessible_name: text, child: label});
            row.connect('clicked', () => {
                this._set(text);
                this._hideList();
                this._focus(false);
            });
            this._rows.add_child(row);
        }
        const s = scaleFactor(), height = (Math.min(texts.length, ROWS) * ROW + 10) * s;
        this._list.set_size(this._field.width, height);
        this._list.set_position(0, -height - 2 * s);
        this._list.vadjustment.value = 0;
        this._list.show();
    }

    _hideList() {
        this._list.hide();
        this._at = -1;
    }

    _step(by) {
        if (!this._list.visible) {
            this._showList(this._history());
            if (!this._list.visible)
                return;
        }
        const rows = this._rows.get_children();
        this._at = this._at < 0 ? (by > 0 ? 0 : rows.length - 1) : Math.max(0, Math.min(rows.length - 1, this._at + by));
        rows.forEach((row, i) => row[i === this._at ? 'add_style_class_name' : 'remove_style_class_name']('on'));
        this._set(rows[this._at].accessible_name);
        this._entry.clutter_text.set_cursor_position(-1);
        const bar = this._list.vadjustment, high = ROW * scaleFactor(), at = this._at * high;
        bar.value = Math.max(Math.min(bar.value, at), at + high - bar.page_size);
    }

    // -- doing it -----------------------------------------------------------------

    _go(terminal = false) {
        const text = this._entry.text.trim();
        if (!text)
            return;
        this._hideList();
        try {
            if (!run(text, {terminal})) {
                this._tell(text, `“${text}” cannot be found. Make sure you typed the name correctly, and then try again.`);
                return;
            }
        } catch (e) {
            this._tell(text, e.message.replace(/^[\w.]+Error: |^Error invoking [^:]*: /, ''));
            return;
        }
        this._keep(text);
        this.close();
        Main.overview.hide();
    }

    _tell(title, text, final = false) {
        this._final = final;
        this._name.text = title;
        this._said.text = text;
        this._form.hide();
        this._only(true);
        this._note.show();
        this._ok.set({reactive: true, can_focus: true});
        this._ok.grab_key_focus();
    }

    // OK alone stands at the right, as large as always.
    _only(ok) {
        this._others.forEach(b => b.set({opacity: ok ? 0 : 255, reactive: !ok, can_focus: !ok}));
        this._foot.set_child_at_index(this._ok, ok ? 2 : 0);
    }

    // To what was typed, for another try.
    _back() {
        if (this._final && this._note.visible && this.isOpen && this._name.text !== 'Run') {
            this._final = false;
            this.close();
            return;
        }
        this._name.text = 'Run';
        this._note.hide();
        this._form.show();
        this._only(false);
        const some = this._entry.text.trim() !== '';
        this._ok.set({reactive: some, can_focus: some});
        this._focus(true);
    }

    _focus(all) {
        const text = this._entry.clutter_text;
        text.grab_key_focus();
        if (all)
            text.set_selection(0, -1);
        else
            text.set_cursor_position(-1);
    }

    // The Open window of File Explorer, or whichever this desktop uses.
    async _browse() {
        const before = this._entry.text, bus = Gio.DBus.session, token = `win11run${GLib.random_int()}`;
        const sender = bus.get_unique_name().slice(1).replaceAll('.', '_');
        this.close();
        const id = bus.signal_subscribe('org.freedesktop.portal.Desktop', 'org.freedesktop.portal.Request', 'Response',
            `/org/freedesktop/portal/desktop/request/${sender}/${token}`, null, Gio.DBusSignalFlags.NONE, (_c, _s, _p, _i, _n, args) => {
                bus.signal_unsubscribe(id);
                const [answer, {uris}] = args.recursiveUnpack();
                const path = answer === 0 && uris?.length ? Gio.File.new_for_uri(uris[0]).get_path() ?? uris[0] : null;
                if (this._gone)
                    return;
                this.popup(path ? (path.includes(' ') ? `"${path}"` : path) : before);
            });
        try {
            await new Promise((resolve, reject) => bus.call('org.freedesktop.portal.Desktop', '/org/freedesktop/portal/desktop',
                'org.freedesktop.portal.FileChooser', 'OpenFile',
                new GLib.Variant('(ssa{sv})', ['', 'Browse', {handle_token: new GLib.Variant('s', token)}]), null, Gio.DBusCallFlags.NONE, -1, null,
                (_b, result) => {
                    try {
                        resolve(bus.call_finish(result));
                    } catch (e) {
                        reject(e);
                    }
                }));
        } catch (e) {
            bus.signal_unsubscribe(id);
            if (this._gone)
                return;
            this.popup(before);
            this._tell('Browse', e.message.replace(/^GDBus\.Error:[^:]*: /, ''));
        }
    }

    // -- keys and the title bar -----------------------------------------------------

    _onEvent(event) {
        const type = event.type();
        if (type === Clutter.EventType.KEY_PRESS)
            return this._onKey(event);
        if (type === Clutter.EventType.BUTTON_PRESS) {
            const on = global.stage.get_event_actor(event);
            if (this._list.visible && !this._list.contains(on) && !this._entry.contains(on))
                this._hideList();
            if (event.get_button() === 1 && (on === this._title || on === this._name)) {
                const [x, y] = event.get_coords();
                this._drag = [x - this.actor.translation_x, y - this.actor.translation_y];
                return Clutter.EVENT_STOP;
            }
        } else if (type === Clutter.EventType.MOTION && this._drag) {
            const [x, y] = event.get_coords(), {_area: area, box} = this;
            const [bx, by] = box.get_transformed_position(), dx = x - this._drag[0] - this.actor.translation_x, dy = y - this._drag[1] - this.actor.translation_y;
            // Some of it stays in reach, as with a window.
            this.actor.translation_x += Math.max(area.x - bx - box.width + 60, Math.min(area.x + area.width - bx - 60, dx));
            this.actor.translation_y += Math.max(area.y - by, Math.min(area.y + area.height - by - 30, dy));
            return Clutter.EVENT_STOP;
        } else if (type === Clutter.EventType.BUTTON_RELEASE && this._drag) {
            this._drag = null;
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    }

    _onKey(event) {
        const key = event.get_key_symbol(), typing = global.stage.key_focus === this._entry.clutter_text;
        const way = {[Clutter.KEY_Tab]: 1, [Clutter.KEY_ISO_Left_Tab]: -1, ...typing ? {} : {[Clutter.KEY_Right]: 1, [Clutter.KEY_Left]: -1}}[key];
        if (way) {
            this._hideList();
            const stops = [this._entry.clutter_text, this._ok, ...this._others].filter(a => a.mapped && a.reactive);
            const next = stops[(stops.indexOf(global.stage.key_focus) + way + stops.length) % stops.length];
            next === this._entry.clutter_text ? this._focus(true) : next?.grab_key_focus();
            return Clutter.EVENT_STOP;
        }
        if (!typing || this._note.visible)
            return Clutter.EVENT_PROPAGATE;
        if ([Clutter.KEY_Return, Clutter.KEY_KP_Enter, Clutter.KEY_ISO_Enter].includes(key)) {
            this._go(!!(event.get_state() & Clutter.ModifierType.CONTROL_MASK));
        } else if (key === Clutter.KEY_Down || key === Clutter.KEY_Up) {
            this._step(key === Clutter.KEY_Down ? 1 : -1);
        } else if (key === Clutter.KEY_F4 && !(event.get_state() & Clutter.ModifierType.MOD1_MASK)) {
            this._list.visible ? this._hideList() : this._showList(this._history());
        } else {
            return Clutter.EVENT_PROPAGATE;
        }
        return Clutter.EVENT_STOP;
    }

    destroy() {
        this._gone = true;
        super.destroy();
    }
}
