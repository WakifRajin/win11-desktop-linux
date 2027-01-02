// Start: one page with pinned apps, recent files and all apps; account, power, and search.
import AccountsService from 'gi://AccountsService';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as AppFavorites from 'resource:///org/gnome/shell/ui/appFavorites.js';
import {ensureActorVisibleInScrollView} from 'resource:///org/gnome/shell/misc/animationUtils.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as SystemActions from 'resource:///org/gnome/shell/misc/systemActions.js';
import * as UserWidget from 'resource:///org/gnome/shell/ui/userWidget.js';

import {dragOut} from './dragOut.js';
import {ContextMenu, Flyout, riseBehind, scaleFactor} from './flyout.js';
import {glide} from './glide.js';
import {pin, unpin} from './favorites.js';
import {addPowerItems, lookup, openApp, openSettings, pageOf, SETTINGS, settingsApp, showAppMenu, taskManager} from './menus.js';
import {SettingsSearch} from './settingsSearch.js';
import {StartApps} from './startApps.js';
import {appTile, boxed, pillButton, rowButton, sectionHeader} from './startPieces.js';
import {VERTICAL} from './versions.js';

const PINNED_ROWS = 2;         // before "Show all"
const WIDE_FROM = 1900;        // of the display, unscaled: laptops get the small Start, as in Windows
const DEFAULT_PINS = 16;
const RECENT = 6;
const RESULTS_PER_GROUP = 5;
const SEARCH_DELAY = 120;

export class StartMenu extends Flyout {
    constructor(host) {
        super(host, null, {styleClass: 'win11-start', slide: 60});
        this._recentToken = 0;
        this._cancellable = null;
        this._searchId = 0;

        this._entry = new St.Entry({
            style_class: 'win11-search-entry', can_focus: true, track_hover: true, x_expand: true,
            hint_text: 'Search for apps, settings, and documents',
            primary_icon: new St.Icon({gicon: host.icon('search-symbolic'), style_class: 'win11-small-icon'}),
        });
        this._entry.clutter_text.connect('text-changed', () => this._onText());
        this._entry.clutter_text.connect('key-press-event', (_t, event) => this._onEntryKey(event));
        this._entry.clutter_text.connect('activate', () => this._onEnter());     // since 51 the text takes Enter first
        this.box.add_child(this._entry);
        this.actor.connect('key-press-event', (_a, event) => this._onKey(event));

        this._pages = new St.Widget({layout_manager: new Clutter.BinLayout(), x_expand: true, y_expand: true});
        this.box.add_child(this._pages);
        this._home = this._buildHome();
        this._search = new SearchPage(host, this);
        [this._home, this._search.actor, this._apps.overlay.actor].forEach(p => this._pages.add_child(p));
        this.box.add_child(this._buildFooter());

        host.settings.connectObject('changed::start-pinned', () => this._fillPinned(), this);
        AppFavorites.getAppFavorites().connectObject('changed', () => {
            if (!host.settings.get_strv('start-pinned').length)
                this._pinnedStale = true;
        }, this);
        Shell.AppSystem.get_default().connectObject('installed-changed', () => {
            this.refresh();
        }, this);
        this.refresh();
        this._showPage(this._home);
    }

    // -- opening ------------------------------------------------------------------

    toggleFrom(bar, options) {
        if (this.isOpen)
            this.close();
        else
            this.open({bar, ...options});
    }

    open({bar = null, search = false} = {}) {
        if (this.isOpen)
            return;
        this._bar = bar ?? this.host.currentBar();
        if (!this._bar)
            return;
        // Start also comes up over a fullscreen window, taskbar included.
        if (!this._bar.visible) {
            this._revealed = this._bar;
            this._bar.show();
        }
        this.sourceActor = this._bar;
        const left = this.host.settings.get_string('alignment') === 'left';
        this._arrowAlignment = left ? 0 : 0.5;
        this.setSourceAlignment(left ? 0 : 0.5);

        const s = scaleFactor();
        const room = (this._bar.monitor.height - this._bar.height) / s - 24;
        this._setWide(this._bar.monitor.width / s >= WIDE_FROM);
        const height = Math.floor(Math.min(this.wide ? 860 : 720, room, Math.max(560, this._bar.monitor.height / s * 0.8)));
        this.box.set_style(`height: ${height}px; width: ${this.wide ? 826 : 642}px;`);
        this.pagesHeight = (height - 130) * s;

        this._fill(this._bar.monitor);
        this._fillRecent();
        this._showAllPinned(false);
        this._homeScroll.vadjustment.value = 0;
        this._entry.text = '';
        this._showPage(search ? this._search.actor : this._home);
        if (search)
            this._search.showSuggestions();
        super.open();
        riseBehind(this._bar, this.actor);
        if (this.isOpen)
            this._entry.clutter_text.grab_key_focus();
    }

    close(animate) {
        const wasOpen = this.isOpen;
        super.close(animate);
        if (!wasOpen)
            return;
        this._cancelSearch();
        if (this._revealed) {
            this._revealed = null;
            Main.layoutManager._updateVisibility();
        }
    }

    onEscape() {
        if (this._entry.text) {
            this._entry.text = '';
            return true;
        }
        return this._apps.overlay.close();
    }

    // Typing searches, whichever part of Start has the keyboard.
    _onKey(event) {
        const char = event.get_key_unicode();
        const mods = event.get_state() & (Clutter.ModifierType.CONTROL_MASK | Clutter.ModifierType.MOD1_MASK);
        if (mods || !char || !/[\p{L}\p{N}\p{P}\p{S}]/u.test(char) ||
            global.stage.get_key_focus() === this._entry.clutter_text)
            return Clutter.EVENT_PROPAGATE;
        this._entry.clutter_text.grab_key_focus();
        return this._entry.clutter_text.event(event, false);
    }

    _showPage(page) {
        this._page = page;
        this._apps.overlay.close();
        this._home.visible = page === this._home;
        this._search.actor.visible = page === this._search.actor;
    }

    launch(app, newWindow = false) {
        this.close();
        if (newWindow && app.can_open_new_window())
            app.open_new_window(-1);
        else
            app.activate();
        Main.overview.hide();
    }

    // -- home -----------------------------------------------------------------------

    _buildHome() {
        const page = new St.BoxLayout({...VERTICAL, style_class: 'win11-start-home', x_expand: true});
        this._showAll = pillButton('Show all', this.host.icon('chevron-down-symbolic'));
        this._showAll.connect('clicked', () => this._showAllPinned(!this._allPinned));
        page.add_child(sectionHeader('Pinned', this._showAll));
        const grid = style => new St.Widget({style_class: style, x_expand: true,
            layout_manager: new Clutter.GridLayout({orientation: Clutter.Orientation.VERTICAL, column_homogeneous: true})});
        this._pinnedGrid = grid('win11-pinned');
        page.add_child(this._pinnedGrid);

        this._recentHeader = sectionHeader('Recommended');
        page.add_child(this._recentHeader);
        this._recentGrid = grid('win11-recent');
        page.add_child(this._recentGrid);

        this._apps = new StartApps(this);
        page.add_child(this._apps.actor);
        this._homeScroll = new St.ScrollView({x_expand: true, y_expand: true, style_class: 'win11-start-scroll',
            hscrollbar_policy: St.PolicyType.NEVER, overlay_scrollbars: true, child: boxed(page)});      // GNOME does not redraw the padding of what scrolls
        glide(this._homeScroll);
        this.keepInView(this._homeScroll);
        return this._homeScroll;
    }

    // What the keyboard goes to is scrolled to.
    keepInView(scroll) {
        global.stage.connectObject('notify::key-focus', () => {
            const focus = global.stage.key_focus;
            if (focus && scroll.mapped && scroll.child.contains(focus))
                ensureActorVisibleInScrollView(scroll, focus);
        }, scroll);
    }

    _setWide(wide) {
        if (wide === this.wide)
            return;
        this.wide = wide;
        this.columns = wide ? 8 : 6;
        this.refresh();
    }

    _showAllPinned(on) {
        this._allPinned = on;
        const tiles = this._pinnedGrid.get_children(), few = this.columns * PINNED_ROWS;
        tiles.forEach((tile, i) => (tile.visible = on || i < few));
        this._showAll.visible = tiles.length > few;
        this._showAll.label_actor.text = this._showAll.accessible_name = on ? 'Show less' : 'Show all';
        this._showAll.child.get_last_child().gicon = this.host.icon(on ? 'chevron-up-symbolic' : 'chevron-down-symbolic');
    }

    _pinnedIds() {
        const own = this.host.settings.get_strv('start-pinned');
        if (own.length)
            return own;
        const ids = [
            ...AppFavorites.getAppFavorites().getFavorites(),
            ...Shell.AppUsage.get_default().get_most_used(),
            ...[settingsApp()?.get_id() ?? '', 'org.gnome.Calculator.desktop', taskManager() ?? '',
                'org.gnome.Calendar.desktop', 'org.gnome.Totem.desktop', 'org.gnome.eog.desktop'].map(lookup),
        ].filter(app => app && !app.is_window_backed()).map(app => app.get_id());
        return [...new Set(ids)].slice(0, DEFAULT_PINS);
    }

    isPinned(id) {
        return this._pinnedIds().includes(id);
    }

    setPinned(id, on) {
        const ids = this._pinnedIds().filter(i => i !== id);
        if (on)
            ids.push(id);
        this.host.settings.set_strv('start-pinned', ids);
    }

    // Which apps there are to show has changed.
    refresh() {
        this._pinnedStale = true;
        this._apps.refresh();
        this._prepare();
    }

    // Makes the page when nothing else is going on, so that opening it does not have to.
    _prepare() {
        if (this._prepareId)
            GLib.source_remove(this._prepareId);
        this._prepareId = GLib.timeout_add(GLib.PRIORITY_LOW, 1500, () => {
            if (this.isOpen)
                return GLib.SOURCE_CONTINUE;
            this._prepareId = 0;
            const monitor = (this._bar ?? this.host.currentBar())?.monitor;
            if (monitor) {
                this._fill(monitor);
                // Working out all the styles takes longest. It is done here, and never drawn.
                this.actor.show();
                this.actor.get_preferred_size();
                this._homeScroll.child.get_preferred_height(600 * scaleFactor());
                this.actor.hide();
            }
            return GLib.SOURCE_REMOVE;
        });
    }

    _fill(monitor) {
        this._setWide(monitor.width / scaleFactor() >= WIDE_FROM);
        if (this._pinnedStale)
            this._fillPinned();
        this._apps.fillIfNeeded();
    }

    _fillPinned() {
        this._pinnedStale = false;
        this._pinnedGrid.destroy_all_children();
        const layout = this._pinnedGrid.layout_manager;
        const pinned = this._pinnedIds().map(id => this.host.oldApps?.replacement(id)?.get_id() ?? id);
        [...new Set(pinned)].map(lookup).filter(a => a).forEach((app, i) => {
            const tile = appTile(app);
            this.wireApp(tile, app);
            layout.attach(tile, i % this.columns, Math.floor(i / this.columns), 1, 1);
        });
        this._showAllPinned(this._allPinned);
    }

    wireApp(button, app) {
        button.connect('clicked', (_b, which) => {
            if (which === Clutter.BUTTON_SECONDARY)
                showAppMenu(this.host, app, button, {start: this});
            else
                this.launch(app, which === Clutter.BUTTON_MIDDLE);
        });
        dragOut(button, this, {app, icon: size => app.create_icon_texture(size)});
    }

    // -- recent files -------------------------------------------------------------------

    _fillRecent() {
        const token = ++this._recentToken;
        const privacy = this._privacy ??= new Gio.Settings({schema_id: 'org.gnome.desktop.privacy'});
        if (!privacy.get_boolean('remember-recent-files')) {
            this._showRecent([]);
            return;
        }
        const file = Gio.File.new_for_path(GLib.build_filenamev([GLib.get_user_data_dir(), 'recently-used.xbel']));
        file.load_contents_async(null, async (_f, res) => {
            if (token !== this._recentToken)
                return;
            let files = [];
            try {
                const [, bytes] = file.load_contents_finish(res);
                files = await recentFiles(bytes);
            } catch (e) {
                if (!e.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.NOT_FOUND))
                    logError(e, 'win11-taskbar: recent files');
            }
            if (token === this._recentToken)
                this._showRecent(files);
        });
    }

    _showRecent(files) {
        this._recentGrid.destroy_all_children();
        this._recentHeader.visible = this._recentGrid.visible = files.length > 0;
        const layout = this._recentGrid.layout_manager;
        files.slice(0, this.wide ? 6 : 4).forEach(({file, mime, when}, i) => {
            const button = rowButton(new St.Icon({gicon: Gio.content_type_get_icon(mime), icon_size: 32}),
                file.get_basename(), agoText(when));
            button.connect('clicked', () => {
                this.close();
                openUri(file.get_uri());
            });
            dragOut(button, this, {uri: file.get_uri(), icon: size => new St.Icon({gicon: Gio.content_type_get_icon(mime), icon_size: size})});
            const columns = this.wide ? 3 : 2;
            layout.attach(button, i % columns, Math.floor(i / columns), 1, 1);
        });
    }

    // -- footer ------------------------------------------------------------------------------

    _buildFooter() {
        const footer = new St.BoxLayout({style_class: 'win11-start-footer', x_expand: true});
        const user = AccountsService.UserManager.get_default().get_user(GLib.get_user_name());
        const account = new St.Button({style_class: 'win11-account', can_focus: true, track_hover: true});
        const box = new St.BoxLayout();
        const avatar = new UserWidget.Avatar(user, {iconSize: 32, reactive: false, styleClass: 'win11-avatar'});
        avatar.y_align = Clutter.ActorAlign.CENTER;
        box.add_child(avatar);
        const name = new St.Label({y_align: Clutter.ActorAlign.CENTER});
        box.add_child(name);
        account.child = box;
        const sync = () => {
            avatar.update();
            name.text = (user.is_loaded && user.get_real_name()) || GLib.get_real_name() || GLib.get_user_name();
            account.accessible_name = name.text;
        };
        user.connectObject('notify::is-loaded', sync, 'changed', sync, this);
        this._user = user;
        sync();
        account.connect('clicked', () => this._accountMenu(account));
        footer.add_child(account);
        footer.add_child(new St.Widget({x_expand: true}));

        const shortcut = (icon, label, callback) => {
            const button = new St.Button({style_class: 'win11-footer-button', can_focus: true, track_hover: true,
                accessible_name: label, y_align: Clutter.ActorAlign.CENTER,
                child: new St.Icon({...typeof icon === 'string' ? {icon_name: icon} : {gicon: icon}, style_class: 'win11-footer-icon'})});
            button.connect('clicked', () => callback(button));
            this.host.tooltips.attach(button, label);
            footer.add_child(button);
        };
        for (const [dir, icon, label] of [
            [GLib.UserDirectory.DIRECTORY_DOCUMENTS, 'folder-documents-symbolic', 'Documents'],
            [GLib.UserDirectory.DIRECTORY_DOWNLOAD, 'folder-download-symbolic', 'Downloads']]) {
            const path = GLib.get_user_special_dir(dir);
            if (path) {
                shortcut(icon, label, () => {
                    this.close();
                    openUri(Gio.File.new_for_path(path).get_uri());
                });
            }
        }
        shortcut(this.host.icon('settings-symbolic'), 'Settings', () => {
            this.close();
            openApp('org.gnome.Settings.desktop');
        });
        shortcut('system-shutdown-symbolic', 'Power', button => {
            const menu = new ContextMenu(this.host, button, {manager: this.host.subFlyouts});
            addPowerItems(menu, () => this.close());
            menu.popup();
        });
        return footer;
    }

    _accountMenu(source) {
        const menu = new ContextMenu(this.host, source, {manager: this.host.subFlyouts, alignment: 0.5});
        if (settingsApp()) {
            menu.add('Change account settings', 'avatar-default-symbolic', () => {
                this.close();
                openApp('gnome-users-panel.desktop');
            });
        }
        const actions = SystemActions.getDefault();
        actions.forceUpdate();
        for (const [can, label, icon, method] of [
            ['canLockScreen', 'Lock', 'system-lock-screen-symbolic', 'activateLockScreen'],
            ['canLogout', 'Sign out', 'system-log-out-symbolic', 'activateLogout'],
            ['canSwitchUser', 'Switch user', 'system-users-symbolic', 'activateSwitchUser']]) {
            if (actions[can]) {
                menu.add(label, icon, () => {
                    this.close();
                    actions[method]();
                });
            }
        }
        menu.popup();
    }

    // -- search -----------------------------------------------------------------------------------

    _onText() {
        const text = this._entry.text.trim();
        this._cancelSearch();
        if (!text) {
            if (this._page === this._search.actor && this.isOpen)
                this._search.showSuggestions();
            return;
        }
        this._showPage(this._search.actor);
        this._searchId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, SEARCH_DELAY, () => {
            this._searchId = 0;
            this._cancellable = new Gio.Cancellable();
            this._search.run(text, this._cancellable);
            return GLib.SOURCE_REMOVE;
        });
    }

    _cancelSearch() {
        if (this._searchId)
            GLib.source_remove(this._searchId);
        this._searchId = 0;
        this._cancellable?.cancel();
        this._cancellable = null;
    }

    _onEnter() {
        if (this._searchId)         // Typed and pressed Enter at once: wait for that search.
            this._search.activateWhenReady = true;
        else if (this._page === this._search.actor)
            this._search.activate();
    }

    _onEntryKey(event) {
        const symbol = event.get_key_symbol();
        const searching = this._page === this._search.actor;
        if (symbol === Clutter.KEY_Return || symbol === Clutter.KEY_KP_Enter) {
            this._onEnter();
            return Clutter.EVENT_STOP;
        }
        if (searching && (symbol === Clutter.KEY_Down || symbol === Clutter.KEY_Up)) {
            this._search.move(symbol === Clutter.KEY_Down ? 1 : -1);
            return Clutter.EVENT_STOP;
        }
        if (symbol === Clutter.KEY_Down || symbol === Clutter.KEY_Tab) {
            (this._apps.overlay.isOpen ? this._apps.overlay.actor : this._page).navigate_focus(null, St.DirectionType.TAB_FORWARD, false);
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    }

    destroy() {
        this._cancelSearch();
        if (this._prepareId)
            GLib.source_remove(this._prepareId);
        this._prepareId = 0;
        this._apps.destroy();
        this._recentToken++;
        this.host.settings.disconnectObject(this);
        this._user.disconnectObject(this);
        AppFavorites.getAppFavorites().disconnectObject(this);
        Shell.AppSystem.get_default().disconnectObject(this);
        this._search.destroy();
        super.destroy();
    }
}

// Results on the left, the selected one in full on the right. The results come
// from the same providers as the overview's search, in the user's own order.
class SearchPage {
    constructor(host, start) {
        this._host = host;
        this._start = start;
        this._rows = [];
        this._selected = null;
        this.activateWhenReady = false;
        this._settingsSearch = new SettingsSearch();

        this.actor = new St.BoxLayout({style_class: 'win11-search-page', x_expand: true, y_expand: true});
        this._list = new St.BoxLayout({...VERTICAL, x_expand: true, style_class: 'win11-results'});
        this._scroll = new St.ScrollView({x_expand: true, y_expand: true, style_class: 'win11-results-scroll',
            hscrollbar_policy: St.PolicyType.NEVER, overlay_scrollbars: true, child: boxed(this._list)});
        glide(this._scroll);
        this.actor.add_child(this._scroll);
        this._detail = new St.BoxLayout({...VERTICAL, style_class: 'win11-detail', y_expand: true});
        this.actor.add_child(this._detail);
    }

    _clear() {
        this._rows = [];
        this._selected = null;
        this._list.destroy_all_children();
        this._detail.destroy_all_children();
        this._detail.hide();
        this._scroll.vadjustment.value = 0;
    }

    showSuggestions() {
        this._clear();
        const apps = Shell.AppUsage.get_default().get_most_used()
            .filter(a => !a.is_window_backed() && !this._host.oldApps?.replacement(a.get_id()));
        const pinned = AppFavorites.getAppFavorites().getFavorites();
        const top = [...new Set([...apps, ...pinned])].slice(0, 6);
        this._list.add_child(new St.Label({text: 'Top apps', style_class: 'win11-group'}));
        top.forEach(app => this._addRow(appResult(app)));
    }

    async run(text, cancellable) {
        const terms = text.split(/\s+/);
        let providers = Main.overview.searchController?._searchResults?._providers ??
            Main.overview._overview.controls._searchController._searchResults._providers;
        // Our Settings answers for the one of GNOME.
        const ours = this._host.oldApps?.replacement(SETTINGS) ? this._settingsSearch : null;
        if (ours) {
            providers = providers.filter(p => p.appInfo?.get_id() !== SETTINGS);
            providers.splice(1, 0, ours);
        }
        const groups = new Map(providers.map(p => [p, null]));
        this._render(text, groups, true);
        await Promise.all(providers.map(async provider => {
            let results = [];
            try {
                if (provider === ours)
                    results = await ours.find(terms, RESULTS_PER_GROUP);
                const ids = provider === ours ? [] : await provider.getInitialResultSet(terms, cancellable);
                // Our own Settings and File Explorer are found instead of the ones they replace.
                const wanted = provider.isRemoteProvider ? ids : ids.filter(id => !this._host.oldApps?.replacement(id));
                const best = wanted.length ? provider.filterResults(wanted, RESULTS_PER_GROUP) : [];
                if (best.length) {
                    const metas = await provider.getResultMetas(best, cancellable);
                    results = metas.map(meta => this._toResult(provider, meta, terms));
                }
            } catch {
                // A provider that is slow or broken just has no results.
            }
            if (cancellable.is_cancelled())
                return;
            groups.set(provider, results);
            this._render(text, groups);
        }));
        if (!cancellable.is_cancelled())
            this._render(text, groups);
    }

    _toResult(provider, meta, terms) {
        const app = meta.id?.endsWith?.('.desktop') && !provider.isRemoteProvider ? lookup(meta.id) : null;
        if (app)
            return appResult(app);
        const instead = this._instead(provider);
        const kind = provider.isRemoteProvider ? (instead ?? provider.appInfo).get_name() : 'System';
        return {
            uri: provider.isRemoteProvider && meta.id?.startsWith?.('file://') ? meta.id : null,
            title: meta.name ?? '', subtitle: (meta.description ?? '').split('\n')[0], kind,
            icon: size => meta.createIcon?.(size) ?? (provider.appInfo
                ? new St.Icon({gicon: provider.appInfo.get_icon(), icon_size: size}) : null),
            activate: () => {
                if (meta.clipboardText)
                    St.Clipboard.get_default().set_text(St.ClipboardType.CLIPBOARD, meta.clipboardText);
                if (instead && this._openInstead(meta.id))
                    return;
                if (provider.isRemoteProvider)
                    provider.activateResult(meta.id, terms);
                else
                    SystemActions.getDefault().activateAction(meta.id);
            },
        };
    }

    _instead(provider) {
        return provider.isRemoteProvider ? this._host.oldApps?.replacement(provider.appInfo.get_id()) ?? null : null;
    }

    // Files finds addresses of files, Settings finds its pages.
    _openInstead(id) {
        if (id.includes('://')) {
            openUri(id);
            return true;
        }
        return Boolean(pageOf(id)) && openSettings(pageOf(id));
    }

    _render(text, groups, starting = false) {
        const filled = [...groups].filter(([, results]) => results?.length);
        const pending = [...groups.values()].some(r => r === null);
        // Keep the old results until the first new ones arrive, instead of flashing.
        if (filled.length === 0 && pending) {
            if (starting && this._rows.length === 0)
                this._message('Searching…');
            return;
        }
        this._clear();
        if (filled.length === 0) {
            this._message(`No results for “${text}”`);
            this.activateWhenReady = false;
            return;
        }
        let best = true;
        for (const [provider, results] of filled) {
            let list = results;
            if (best) {
                this._list.add_child(new St.Label({text: 'Best match', style_class: 'win11-group'}));
                this._addRow(list[0], true);
                list = list.slice(1);
                best = false;
            }
            if (!list.length)
                continue;
            this._list.add_child(new St.Label({style_class: 'win11-group',
                text: provider.isRemoteProvider ? (this._instead(provider) ?? provider.appInfo).get_name() : provider.title ?? 'Apps'}));
            list.forEach(r => this._addRow(r));
        }
        this._select(this._rows[0]);
        if (this.activateWhenReady) {
            this.activateWhenReady = false;
            this.activate();
        }
    }

    _message(text) {
        this._clear();
        this._list.add_child(new St.Label({text, style_class: 'win11-search-message'}));
    }

    _addRow(result, best = false) {
        const button = rowButton(result.icon(best ? 40 : 24), result.title, best ? result.kind : result.subtitle);
        if (best)
            button.add_style_class_name('best');
        button.button_mask = St.ButtonMask.ONE | St.ButtonMask.THREE;
        const row = {button, result};
        button.connect('clicked', (_b, which) => {
            if (which === Clutter.BUTTON_SECONDARY && result.app)
                showAppMenu(this._host, result.app, button, {start: this._start});
            else
                this._activate(result);
        });
        button.connect('key-focus-in', () => this._select(row));
        if (result.app || result.uri)
            dragOut(button, this._start, result);
        this._rows.push(row);
        this._list.add_child(button);
    }

    _select(row) {
        if (!row || row === this._selected)
            return;
        this._selected?.button.remove_style_pseudo_class('selected');
        this._selected = row;
        row.button.add_style_pseudo_class('selected');
        this._showDetail(row.result);

        const {vadjustment: adjustment} = this._scroll;
        const box = row.button.get_allocation_box();
        if (box.y1 < adjustment.value)
            adjustment.value = Math.max(0, box.y1 - 40 * scaleFactor());
        else if (box.y2 > adjustment.value + adjustment.page_size)
            adjustment.value = box.y2 - adjustment.page_size;
    }

    _showDetail(result) {
        this._detail.destroy_all_children();
        this._detail.show();
        const icon = result.icon(64);
        if (icon) {
            icon.x_align = Clutter.ActorAlign.CENTER;
            this._detail.add_child(icon);
        }
        const title = new St.Label({text: result.title, style_class: 'win11-detail-title', x_align: Clutter.ActorAlign.CENTER});
        title.clutter_text.line_wrap = true;
        title.clutter_text.line_alignment = Pango.Alignment.CENTER;
        this._detail.add_child(title);
        this._detail.add_child(new St.Label({text: result.kind, style_class: 'win11-detail-kind', x_align: Clutter.ActorAlign.CENTER}));
        this._detail.add_child(new St.Widget({style_class: 'win11-detail-line', x_expand: true}));

        const action = (label, icon, callback) => {
            const button = rowButton(new St.Icon({...typeof icon === 'string' ? {icon_name: icon} : {gicon: icon}, icon_size: 16}), label);
            button.connect('clicked', callback);
            this._detail.add_child(button);
        };
        action('Open', this._host.icon('open-symbolic'), () => this._activate(result));
        const {app} = result;
        if (!app)
            return;
        const info = app.app_info;
        (info?.list_actions() ?? []).slice(0, 5).forEach(id =>
            action(info.get_action_name(id), 'go-next-symbolic', () => {
                this._start.close();
                app.launch_action(id, global.get_current_time(), -1);
            }));
        const favorites = AppFavorites.getAppFavorites();
        const id = app.get_id();
        const pinned = favorites.isFavorite(id);
        action(pinned ? 'Unpin from taskbar' : 'Pin to taskbar', pinned ? 'list-remove-symbolic' : 'view-pin-symbolic', () => {
            if (pinned)
                unpin(id);
            else
                pin(id);
            this._showDetail(result);
        });
        const onStart = this._start.isPinned(id);
        action(onStart ? 'Unpin from Start' : 'Pin to Start', onStart ? 'list-remove-symbolic' : 'view-pin-symbolic', () => {
            this._start.setPinned(id, !onStart);
            this._showDetail(result);
        });
    }

    move(step) {
        if (!this._rows.length)
            return;
        const at = this._rows.indexOf(this._selected);
        this._select(this._rows[Math.clamp(at + step, 0, this._rows.length - 1)]);
    }

    activate() {
        const row = this._selected ?? this._rows[0];
        if (row)
            this._activate(row.result);
    }

    _activate(result) {
        this._start.close();
        result.activate();
        Main.overview.hide();
    }

    destroy() {
        this.activateWhenReady = false;
    }
}

function appResult(app) {
    return {
        app, title: app.get_name(), subtitle: '', kind: 'App',
        icon: size => app.create_icon_texture(size),
        activate: () => app.activate(),
    };
}

// -- small pieces ---------------------------------------------------------------------------------

function openUri(uri) {
    Gio.AppInfo.launch_default_for_uri_async(uri, global.create_app_launch_context(0, -1), null, (_o, res) => {
        try {
            Gio.AppInfo.launch_default_for_uri_finish(res);
        } catch (e) {
            Main.notifyError('Could not open this', e.message);
        }
    });
    Main.overview.hide();
}

// Without waiting for a disk or network folder that does not answer: the desktop would stand still.
function isFile(file) {
    return new Promise(done => file.query_info_async('standard::type', Gio.FileQueryInfoFlags.NONE, GLib.PRIORITY_DEFAULT, null, (_f, res) => {
        try {
            done(file.query_info_finish(res).get_file_type() === Gio.FileType.REGULAR);
        } catch {
            done(false);
        }
    }));
}

async function recentFiles(bytes) {
    const list = new GLib.BookmarkFile();
    list.load_from_data(bytes);
    const items = [];
    for (const uri of list.get_uris()) {
        if (!uri.startsWith('file://'))
            continue;
        try {
            items.push({uri, mime: list.get_mime_type(uri), when: list.get_modified_date_time(uri).to_unix()});
        } catch {
            // An entry without a type or date.
        }
    }
    items.sort((a, b) => b.when - a.when);
    const looked = items.slice(0, 40).map(item => ({...item, file: Gio.File.new_for_uri(item.uri)}));
    const late = new Promise(done => GLib.timeout_add(GLib.PRIORITY_DEFAULT, 700, () => {
        done(false);
        return GLib.SOURCE_REMOVE;
    }));
    const there = await Promise.all(looked.map(({file}) => Promise.race([isFile(file), late])));
    return looked.filter((_f, i) => there[i]).slice(0, RECENT).map(({file, mime, when}) =>
        // Some programs leave the type out.
        ({file, mime: mime ?? Gio.content_type_guess(file.get_basename(), null)[0], when}));
}

function agoText(when) {
    const minutes = Math.max(0, Math.floor((Date.now() / 1000 - when) / 60));
    if (minutes < 1)
        return 'Just now';
    if (minutes < 60)
        return `${minutes}m ago`;
    if (minutes < 24 * 60)
        return `${Math.floor(minutes / 60)}h ago`;
    const date = GLib.DateTime.new_from_unix_local(when);
    return minutes < 48 * 60 ? `Yesterday at ${date.format('%-l:%M %p').trim()}` : date.format('%b %-d');
}
