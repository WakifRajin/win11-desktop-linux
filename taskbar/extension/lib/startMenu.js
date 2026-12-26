// Start: pinned apps, all apps, recent files, account, power, and search.
import AccountsService from 'gi://AccountsService';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as AppFavorites from 'resource:///org/gnome/shell/ui/appFavorites.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as SystemActions from 'resource:///org/gnome/shell/misc/systemActions.js';
import * as UserWidget from 'resource:///org/gnome/shell/ui/userWidget.js';

import {ContextMenu, Flyout, scaleFactor} from './flyout.js';
import {addPowerItems, lookup, openApp, showAppMenu, taskManager} from './menus.js';

const COLUMNS = 6;
const DEFAULT_PINS = 18;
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
        this.box.add_child(this._entry);
        this.actor.connect('key-press-event', (_a, event) => this._onKey(event));

        this._pages = new St.Widget({layout_manager: new Clutter.BinLayout(), x_expand: true, y_expand: true});
        this.box.add_child(this._pages);
        this._home = this._buildHome();
        this._all = this._buildAll();
        this._search = new SearchPage(host, this);
        [this._home, this._all, this._search.actor].forEach(p => this._pages.add_child(p));
        this.box.add_child(this._buildFooter());

        host.settings.connectObject('changed::start-pinned', () => this._fillPinned(), this);
        AppFavorites.getAppFavorites().connectObject('changed', () => {
            if (!host.settings.get_strv('start-pinned').length)
                this._pinnedStale = true;
        }, this);
        Shell.AppSystem.get_default().connectObject('installed-changed', () => {
            this._pinnedStale = this._allStale = true;
        }, this);
        this._pinnedStale = this._allStale = true;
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
        this.box.set_style(`height: ${Math.min(720, Math.floor(room))}px;`);

        if (this._pinnedStale)
            this._fillPinned();
        this._fillRecent();
        this._entry.text = '';
        this._showPage(search ? this._search.actor : this._home);
        if (search)
            this._search.showSuggestions();
        super.open();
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
        if (this._page === this._all) {
            this._showPage(this._home);
            this._entry.clutter_text.grab_key_focus();
            return true;
        }
        return false;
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
        this._pages.get_children().forEach(p => (p.visible = p === page));
        if (page === this._all && this._allStale)
            this._fillAll();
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
        const page = new St.BoxLayout({vertical: true, style_class: 'win11-start-home', x_expand: true, y_expand: true});
        const allButton = pillButton('All apps', this.host.icon('chevron-right-symbolic'));
        allButton.connect('clicked', () => {
            this._showPage(this._all);
            this._all.get_first_child().get_last_child().grab_key_focus();
        });
        page.add_child(sectionHeader('Pinned', allButton));
        this._pinnedGrid = new St.Widget({style_class: 'win11-pinned', x_expand: true,
            layout_manager: new Clutter.GridLayout({orientation: Clutter.Orientation.VERTICAL, column_homogeneous: true})});
        const scroll = new St.ScrollView({style_class: 'win11-pinned-scroll', x_expand: true, y_expand: true,
            hscrollbar_policy: St.PolicyType.NEVER, overlay_scrollbars: true, child: boxed(this._pinnedGrid)});
        page.add_child(scroll);

        this._recentHeader = sectionHeader('Recommended');
        page.add_child(this._recentHeader);
        this._recentGrid = new St.Widget({style_class: 'win11-recent', x_expand: true,
            layout_manager: new Clutter.GridLayout({orientation: Clutter.Orientation.VERTICAL, column_homogeneous: true})});
        page.add_child(this._recentGrid);
        return page;
    }

    _pinnedIds() {
        const own = this.host.settings.get_strv('start-pinned');
        if (own.length)
            return own;
        const ids = [
            ...AppFavorites.getAppFavorites().getFavorites(),
            ...Shell.AppUsage.get_default().get_most_used(),
            ...['org.gnome.Settings.desktop', 'org.gnome.Calculator.desktop', taskManager() ?? '',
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

    _fillPinned() {
        this._pinnedStale = false;
        this._pinnedGrid.destroy_all_children();
        const layout = this._pinnedGrid.layout_manager;
        this._pinnedIds().map(lookup).filter(a => a).forEach((app, i) =>
            layout.attach(this._tile(app), i % COLUMNS, Math.floor(i / COLUMNS), 1, 1));
    }

    _tile(app) {
        const tile = new St.Button({style_class: 'win11-tile', can_focus: true, track_hover: true, x_expand: true,
            button_mask: St.ButtonMask.ONE | St.ButtonMask.TWO | St.ButtonMask.THREE, accessible_name: app.get_name()});
        const box = new St.BoxLayout({vertical: true, x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        const icon = app.create_icon_texture(32);
        icon.x_align = Clutter.ActorAlign.CENTER;
        box.add_child(icon);
        const label = new St.Label({text: app.get_name(), style_class: 'win11-tile-label', x_align: Clutter.ActorAlign.CENTER});
        label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        box.add_child(label);
        tile.child = box;
        this._wireApp(tile, app);
        return tile;
    }

    _wireApp(button, app) {
        button.connect('clicked', (_b, which) => {
            if (which === Clutter.BUTTON_SECONDARY)
                showAppMenu(this.host, app, button, {start: this});
            else
                this.launch(app, which === Clutter.BUTTON_MIDDLE);
        });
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
        file.load_contents_async(null, (_f, res) => {
            if (token !== this._recentToken)
                return;
            try {
                const [, bytes] = file.load_contents_finish(res);
                this._showRecent(recentFiles(bytes));
            } catch {
                this._showRecent([]);
            }
        });
    }

    _showRecent(files) {
        this._recentGrid.destroy_all_children();
        this._recentHeader.visible = this._recentGrid.visible = files.length > 0;
        const layout = this._recentGrid.layout_manager;
        files.forEach(({file, mime, when}, i) => {
            const button = rowButton(new St.Icon({gicon: Gio.content_type_get_icon(mime), icon_size: 32}),
                file.get_basename(), agoText(when));
            button.connect('clicked', () => {
                this.close();
                openUri(file.get_uri());
            });
            layout.attach(button, i % 2, Math.floor(i / 2), 1, 1);
        });
    }

    // -- all apps ------------------------------------------------------------------------

    _buildAll() {
        const page = new St.BoxLayout({vertical: true, style_class: 'win11-start-home', x_expand: true, y_expand: true});
        const back = pillButton('Back', this.host.icon('chevron-left-symbolic'), true);
        back.connect('clicked', () => {
            this._showPage(this._home);
            this._entry.clutter_text.grab_key_focus();
        });
        page.add_child(sectionHeader('All apps', back));
        this._allList = new St.BoxLayout({vertical: true, x_expand: true, style_class: 'win11-all-list'});
        page.add_child(new St.ScrollView({x_expand: true, y_expand: true, style_class: 'win11-all-scroll',
            hscrollbar_policy: St.PolicyType.NEVER, overlay_scrollbars: true, child: this._allList}));
        return page;
    }

    _fillAll() {
        this._allStale = false;
        this._allList.destroy_all_children();
        const apps = Shell.AppSystem.get_default().get_installed()
            .filter(info => info.should_show())
            .map(info => lookup(info.get_id()))
            .filter(app => app)
            .sort((a, b) => a.get_name().localeCompare(b.get_name()));
        let letter = null;
        for (const app of apps) {
            const first = app.get_name().trim().charAt(0).toLocaleUpperCase();
            const group = /\p{L}/u.test(first) ? first : '#';
            if (group !== letter) {
                letter = group;
                this._allList.add_child(new St.Label({text: group, style_class: 'win11-letter'}));
            }
            const button = rowButton(app.create_icon_texture(24), app.get_name());
            button.button_mask = St.ButtonMask.ONE | St.ButtonMask.TWO | St.ButtonMask.THREE;
            this._wireApp(button, app);
            this._allList.add_child(button);
        }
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
                child: new St.Icon({icon_name: icon, style_class: 'win11-footer-icon'})});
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
        shortcut('emblem-system-symbolic', 'Settings', () => {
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
        if (lookup('gnome-users-panel.desktop')) {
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

    _onEntryKey(event) {
        const symbol = event.get_key_symbol();
        const searching = this._page === this._search.actor;
        if (symbol === Clutter.KEY_Return || symbol === Clutter.KEY_KP_Enter) {
            if (this._searchId) {
                // Typed and pressed Enter at once: wait for that search.
                this._search.activateWhenReady = true;
            } else if (searching) {
                this._search.activate();
            }
            return Clutter.EVENT_STOP;
        }
        if (searching && (symbol === Clutter.KEY_Down || symbol === Clutter.KEY_Up)) {
            this._search.move(symbol === Clutter.KEY_Down ? 1 : -1);
            return Clutter.EVENT_STOP;
        }
        if (symbol === Clutter.KEY_Down || symbol === Clutter.KEY_Tab) {
            this._page.navigate_focus(null, St.DirectionType.TAB_FORWARD, false);
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    }

    destroy() {
        this._cancelSearch();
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

        this.actor = new St.BoxLayout({style_class: 'win11-search-page', x_expand: true, y_expand: true});
        this._list = new St.BoxLayout({vertical: true, x_expand: true, style_class: 'win11-results'});
        this._scroll = new St.ScrollView({x_expand: true, y_expand: true, style_class: 'win11-results-scroll',
            hscrollbar_policy: St.PolicyType.NEVER, overlay_scrollbars: true, child: this._list});
        this.actor.add_child(this._scroll);
        this._detail = new St.BoxLayout({vertical: true, style_class: 'win11-detail', y_expand: true});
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
        const apps = Shell.AppUsage.get_default().get_most_used().filter(a => !a.is_window_backed());
        const pinned = AppFavorites.getAppFavorites().getFavorites();
        const top = [...new Set([...apps, ...pinned])].slice(0, 6);
        this._list.add_child(new St.Label({text: 'Top apps', style_class: 'win11-group'}));
        top.forEach(app => this._addRow(appResult(app)));
    }

    async run(text, cancellable) {
        const terms = text.split(/\s+/);
        const providers = Main.overview.searchController?._searchResults?._providers ??
            Main.overview._overview.controls._searchController._searchResults._providers;
        const groups = new Map(providers.map(p => [p, null]));
        this._render(text, groups, true);
        await Promise.all(providers.map(async provider => {
            let results = [];
            try {
                const ids = await provider.getInitialResultSet(terms, cancellable);
                const best = provider.filterResults(ids, RESULTS_PER_GROUP);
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
        const kind = provider.isRemoteProvider ? provider.appInfo.get_name() : 'System';
        return {
            title: meta.name ?? '', subtitle: (meta.description ?? '').split('\n')[0], kind,
            icon: size => meta.createIcon?.(size) ?? (provider.appInfo
                ? new St.Icon({gicon: provider.appInfo.get_icon(), icon_size: size}) : null),
            activate: () => {
                if (meta.clipboardText)
                    St.Clipboard.get_default().set_text(St.ClipboardType.CLIPBOARD, meta.clipboardText);
                if (provider.isRemoteProvider)
                    provider.activateResult(meta.id, terms);
                else
                    SystemActions.getDefault().activateAction(meta.id);
            },
        };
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
                text: provider.isRemoteProvider ? provider.appInfo.get_name() : 'Apps'}));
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

        const action = (label, iconName, callback) => {
            const button = rowButton(new St.Icon({icon_name: iconName, icon_size: 16}), label);
            button.connect('clicked', callback);
            this._detail.add_child(button);
        };
        action('Open', 'external-link-symbolic', () => this._activate(result));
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
                favorites.removeFavorite(id);
            else
                favorites.addFavorite(id);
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

function boxed(child) {
    const box = new St.BoxLayout({vertical: true, x_expand: true});
    box.add_child(child);
    return box;
}

function sectionHeader(text, button = null) {
    const header = new St.BoxLayout({style_class: 'win11-section', x_expand: true});
    header.add_child(new St.Label({text, x_expand: true, y_align: Clutter.ActorAlign.CENTER}));
    if (button)
        header.add_child(button);
    return header;
}

function pillButton(text, gicon, iconFirst = false) {
    const box = new St.BoxLayout();
    const label = new St.Label({text, y_align: Clutter.ActorAlign.CENTER});
    const icon = new St.Icon({gicon, style_class: 'win11-pill-icon', y_align: Clutter.ActorAlign.CENTER});
    (iconFirst ? [icon, label] : [label, icon]).forEach(c => box.add_child(c));
    return new St.Button({style_class: 'win11-pill-button', can_focus: true, track_hover: true,
        accessible_name: text, y_align: Clutter.ActorAlign.CENTER, child: box});
}

function rowButton(icon, title, subtitle = '') {
    const box = new St.BoxLayout({x_expand: true});
    if (icon) {
        icon.y_align = Clutter.ActorAlign.CENTER;
        box.add_child(icon);
    }
    const lines = new St.BoxLayout({vertical: true, x_expand: true, y_align: Clutter.ActorAlign.CENTER});
    for (const [text, style] of [[title, 'win11-row-title'], [subtitle, 'win11-row-subtitle']]) {
        if (!text)
            continue;
        const label = new St.Label({text, style_class: style});
        label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        lines.add_child(label);
    }
    box.add_child(lines);
    return new St.Button({style_class: 'win11-row', can_focus: true, track_hover: true, x_expand: true,
        accessible_name: title, child: box});
}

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

function recentFiles(bytes) {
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
    const found = [];
    for (const item of items) {
        const file = Gio.File.new_for_uri(item.uri);
        if (item.mime !== 'inode/directory' && file.query_exists(null))
            found.push({file, ...item});
        if (found.length === RECENT)
            break;
    }
    return found;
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
