// The lower part of Start: all apps, in groups, as a grid or as a list.
import Clutter from 'gi://Clutter';
import Shell from 'gi://Shell';
import St from 'gi://St';

import {glide} from './glide.js';
import {ContextMenu, scaleFactor} from './flyout.js';
import {lookup} from './menus.js';
import {appTile, gridLayout, pillButton, rowButton, sectionHeader} from './startPieces.js';
import {VERTICAL} from './versions.js';

const VIEWS = [['category', 'Category'], ['grid', 'Grid'], ['list', 'List']];
const ANY_BUTTON = St.ButtonMask.ONE | St.ButtonMask.TWO | St.ButtonMask.THREE;

// The first that fits. "Other" takes the rest.
const GROUPS = [
    ['Games', ['Game']],
    ['Developer tools', ['Development', 'IDE']],
    ['Social', ['InstantMessaging', 'Chat', 'IRCClient', 'VideoConference', 'Telephony', 'ContactManagement']],
    ['Productivity', ['Office', 'Email', 'Calendar', 'ProjectManagement', 'WebBrowser', 'TextEditor']],
    ['System', ['Settings', 'DesktopSettings', 'HardwareSettings', 'PackageManager', 'Monitor', 'System']],
    ['Creativity', ['AudioVideoEditing', 'Recorder', 'Photography', 'Graphics', '3DGraphics']],
    ['Entertainment', ['AudioVideo', 'Audio', 'Video', 'Player', 'TV', 'Music']],
    ['Information & reading', ['Education', 'Science', 'News', 'Dictionary', 'Maps', 'Documentation']],
    ['Utilities & tools', ['Utility', 'Network', 'RemoteAccess', 'FileTransfer', 'Accessibility']],
];
// Web apps rarely say what they are, and some programs only say "utility".
const BY_NAME = [
    ['Social', /telegram|whatsapp|messenger|discord|slack|signal|\bteams\b|\bzoom\b|facebook|instagram|linkedin|reddit|twitter/i],
    ['Productivity', /outlook|gmail|calendar|notion|chatgpt|gemini|claude|copilot|\bdocs\b|\bsheets\b|\bslides\b|\bdrive\b|gnote|\btasks\b/i],
    ['Developer tools', /github|gitlab|\bgit\b|jupyter|stack overflow/i],
    ['Entertainment', /youtube|spotify|netflix|twitch|prime video|disney/i],
];
const OTHER = 'Other';

export function groupOfApp(app) {
    const categories = (app.get_app_info()?.get_categories() ?? '').split(';');
    if (!categories.includes('Game')) {
        const named = BY_NAME.find(([, pattern]) => pattern.test(app.get_name()));
        if (named)
            return named[0];
    }
    // Players that can also record are for watching.
    if (categories.includes('Player'))
        return 'Entertainment';
    return GROUPS.find(([, wanted]) => wanted.some(c => categories.includes(c)))?.[0] ?? OTHER;
}

export class StartApps {
    constructor(start) {
        this._start = start;
        this._host = start.host;
        this._stale = true;
        this.actor = new St.BoxLayout({...VERTICAL, x_expand: true});
        this._viewButton = pillButton('', this._host.icon('chevron-down-symbolic'));
        this._viewButton.connect('clicked', () => this._chooseView());
        this.actor.add_child(sectionHeader('All', this._viewButton));
        this.content = new St.BoxLayout({...VERTICAL, x_expand: true, style_class: 'win11-all'});
        this.actor.add_child(this.content);
        this.overlay = new GroupOverlay(start);
        this._host.settings.connectObject('changed::start-view', () => this.fill(), this);
    }

    get view() {
        return this._host.settings.get_string('start-view');
    }

    _chooseView() {
        const menu = new ContextMenu(this._host, this._viewButton, {manager: this._host.subFlyouts, alignment: 0.5});
        for (const [id, label] of VIEWS)
            menu.add(label, id === this.view ? this._host.icon('check-symbolic') : null, () => this._host.settings.set_string('start-view', id));
        menu.popup();
    }

    refresh() {
        this._stale = true;
    }

    fillIfNeeded() {
        if (this._stale)
            this.fill();
    }

    apps() {
        return Shell.AppSystem.get_default().get_installed()
            .filter(info => info.should_show() && !this._host.oldApps?.replacement(info.get_id()))
            .map(info => lookup(info.get_id()))
            .filter(app => app)
            .sort((a, b) => a.get_name().localeCompare(b.get_name()));
    }

    // [name, apps], what is used most first.
    groups() {
        const used = Shell.AppUsage.get_default().get_most_used().map(app => app.get_id());
        const rank = app => used.includes(app.get_id()) ? used.indexOf(app.get_id()) : Infinity;
        const groups = new Map([...GROUPS.map(([name]) => [name, []]), [OTHER, []]]);
        this.apps().forEach(app => groups.get(groupOfApp(app)).push(app));
        // One app alone is no group.
        for (const [name, apps] of groups) {
            if (name !== OTHER && apps.length === 1)
                groups.get(OTHER).push(...apps.splice(0));
            // Compared as numbers, two infinities would give no order at all.
            apps.sort((a, b) => rank(a) === rank(b) ? 0 : rank(a) - rank(b));
        }
        const best = apps => Math.min(...apps.map(rank));
        return [...groups].filter(([, apps]) => apps.length).sort(([an, a], [bn, b]) =>
            (an === OTHER) - (bn === OTHER) || (best(a) === best(b) ? 0 : best(a) - best(b)));
    }

    fill() {
        this._stale = false;
        this.overlay.close();
        this.content.destroy_all_children();
        const {view} = this;
        const label = `View: ${VIEWS.find(([id]) => id === view)[1]}`;
        this._viewButton.label_actor.text = this._viewButton.accessible_name = label;
        if (view === 'category')
            this._fillGroups();
        else
            this._fillLetters(view === 'grid');
    }

    _fillGroups() {
        const columns = this._start.wide ? 4 : 3;
        const grid = gridLayout('win11-groups');
        this.groups().forEach(([name, apps], i) =>
            grid.layout_manager.attach(this._groupTile(name, apps), i % columns, Math.floor(i / columns), 1, 1));
        this.content.add_child(grid);
    }

    // Three apps to start right away, and the rest small in the fourth corner.
    _groupTile(name, apps) {
        const tile = new St.BoxLayout({...VERTICAL, style_class: 'win11-group-tile', x_align: Clutter.ActorAlign.CENTER, x_expand: true});
        const box = gridLayout('win11-group-box');
        box.x_expand = false;
        box.x_align = Clutter.ActorAlign.CENTER;
        const cells = apps.length > 4 ? 3 : apps.length;
        for (let i = 0; i < 4; i++) {
            let cell;
            if (i < cells) {
                const app = apps[i];
                cell = new St.Button({style_class: 'win11-group-cell', can_focus: true, track_hover: true, button_mask: ANY_BUTTON,
                    accessible_name: app.get_name(), child: app.create_icon_texture(32)});
                this._start.wireApp(cell, app);
                this._host.tooltips.attach(cell, app.get_name());
            } else if (i === 3 && apps.length > 4) {
                const small = gridLayout('win11-group-more');
                small.x_expand = false;
                small.x_align = small.y_align = Clutter.ActorAlign.CENTER;
                apps.slice(3, 7).forEach((app, n) => small.layout_manager.attach(app.create_icon_texture(16), n % 2, Math.floor(n / 2), 1, 1));
                cell = new St.Button({style_class: 'win11-group-cell', can_focus: true, track_hover: true,
                    accessible_name: `All ${apps.length} apps of ${name}`, child: small});
                cell.connect('clicked', () => this.overlay.open(name, apps, cell));
            } else {
                cell = new St.Widget({style_class: 'win11-group-cell'});
            }
            box.layout_manager.attach(cell, i % 2, Math.floor(i / 2), 1, 1);
        }
        tile.add_child(box);
        const title = new St.Button({style_class: 'win11-group-name', can_focus: true, track_hover: true, label: name,
            x_align: Clutter.ActorAlign.CENTER, accessible_name: name});
        title.connect('clicked', () => this.overlay.open(name, apps, title));
        tile.add_child(title);
        return tile;
    }

    _fillLetters(asTiles) {
        const columns = asTiles ? this._start.columns : this._start.wide ? 3 : 2;
        let letter = null, grid, i;
        for (const app of this.apps()) {
            const first = app.get_name().trim().charAt(0).toLocaleUpperCase();
            const group = /\p{L}/u.test(first) ? first : '#';
            if (group !== letter) {
                letter = group;
                i = 0;
                this.content.add_child(new St.Label({text: group, style_class: 'win11-letter'}));
                grid = gridLayout('win11-letter-grid');
                grid.layout_manager.column_homogeneous = true;
                this.content.add_child(grid);
                // Keeps the columns of all letters in line.
                for (let n = 0; n < columns; n++)
                    grid.layout_manager.attach(new St.Widget({x_expand: true}), n, 0, 1, 1);
            }
            let button;
            if (asTiles) {
                button = appTile(app);
            } else {
                button = rowButton(app.create_icon_texture(24), app.get_name());
                button.button_mask = ANY_BUTTON;
            }
            this._start.wireApp(button, app);
            grid.layout_manager.attach(button, i % columns, 1 + Math.floor(i / columns), 1, 1);
            i++;
        }
    }

    destroy() {
        this._host.settings.disconnectObject(this);
    }
}

// One group opened, over the page.
class GroupOverlay {
    constructor(start) {
        this._start = start;
        this.actor = new St.Button({style_class: 'win11-group-shade', x_expand: true, y_expand: true, visible: false, can_focus: false});
        this.actor.connect('clicked', () => this.close());
        this._card = new St.BoxLayout({...VERTICAL, reactive: true, style_class: 'win11-group-card',
            x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER});
        this.actor.child = this._card;
    }

    get isOpen() {
        return this.actor.visible;
    }

    open(name, apps, source) {
        this._source = source;
        source.connectObject('destroy', () => (this._source = null), this.actor);
        this._card.destroy_all_children();
        this._card.add_child(new St.Label({text: name, style_class: 'win11-group-title', x_align: Clutter.ActorAlign.CENTER}));
        const columns = this._start.wide ? 6 : 5, s = scaleFactor();
        const grid = gridLayout('win11-group-apps');
        apps.forEach((app, i) => {
            const tile = appTile(app);
            this._start.wireApp(tile, app);
            grid.layout_manager.attach(tile, i % columns, Math.floor(i / columns), 1, 1);
        });
        const rows = Math.ceil(apps.length / columns), room = Math.floor((this._start.pagesHeight / s - 110) / 82);
        const scroll = new St.ScrollView({hscrollbar_policy: St.PolicyType.NEVER, overlay_scrollbars: true,
            style: `height: ${Math.min(rows, Math.max(1, room)) * 82}px;`, child: grid.boxed()});
        glide(scroll);
        this._card.add_child(scroll);
        this._start.keepInView(scroll);
        this.actor.show();
        this.actor.opacity = 0;
        this.actor.ease({opacity: 255, duration: 120, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
        this._card.set_pivot_point(0.5, 0.5);
        this._card.scale_x = this._card.scale_y = 0.92;
        this._card.ease({scale_x: 1, scale_y: 1, duration: 180, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
        grid.get_first_child()?.grab_key_focus();
    }

    close() {
        if (!this.isOpen)
            return false;
        this.actor.hide();
        this._card.destroy_all_children();
        if (this._source?.mapped)
            this._source.grab_key_focus();
        return true;
    }
}
