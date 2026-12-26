// Windows 11 Taskbar - one bar in place of the Ubuntu dock and the top bar.
// SPDX-License-Identifier: GPL-3.0-or-later
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Clutter from 'gi://Clutter';
import Shell from 'gi://Shell';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import {ExtensionState} from 'resource:///org/gnome/shell/misc/extensionUtils.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

import {Borrowed} from './lib/borrow.js';
import {attempt, FlyoutManager} from './lib/flyout.js';
import {LauncherEntries} from './lib/launcherEntries.js';
import {OldApps} from './lib/oldApps.js';
import {Snap} from './lib/snap.js';
import {StartMenu} from './lib/startMenu.js';
import {Switching} from './lib/switching.js';
import {SuperKey, Takeover} from './lib/takeover.js';
import {Taskbar} from './lib/taskbar.js';
import {Theme} from './lib/theme.js';
import {Tooltips} from './lib/tooltip.js';
import {ShowDesktop, Tray} from './lib/tray.js';

// These arrange windows themselves, so they only have to go while snapping is on.
const TILERS = ['tilingshell@ferrarodomenico.com', 'tiling-assistant@ubuntu.com'];
const PARK_INTERVAL = 200;
const PARK_ATTEMPTS = 100;

// Survives being switched off and on, for as long as the shell runs.
let loadedBefore = false;

export default class Win11TaskbarExtension extends Extension {
    enable() {
        this.settings = this.getSettings();
        this.borrowed = new Borrowed(this.settings);
        this._skipOverviewAtLogin();
        if (this._conflicts().length === 0)
            this._setUp();
        else
            this._parkConflicts();
    }

    _setUp() {
        this._icons = new Map();
        this.theme = new Theme();
        this.tooltips = new Tooltips(this.theme);
        this.flyouts = new FlyoutManager(this);
        this.subFlyouts = new FlyoutManager(this);
        this.launchers = new LauncherEntries();
        this.desktop = new ShowDesktop(this);
        this.tray = new Tray(this);
        attempt(() => (this.oldApps = new OldApps(this)));
        this.start = new StartMenu(this);
        this._bars = [];
        this._buildBars();
        this._takeover = new Takeover(this);
        attempt(() => (this.switching = new Switching(this)));
        this._syncSnap();

        this._syncSuperKey();
        this.settings.connectObject(
            'changed::super-opens-start', () => this._syncSuperKey(),
            'changed::hide-replaced-apps', () => this.start.refresh(),
            'changed::snap-windows', () => this._syncSnap(),
            'changed::all-displays', () => this._buildBars(), this);
        Main.layoutManager.connectObject('monitors-changed', () => this._buildBars(), this);
    }

    disable() {
        if (this._parkId)
            GLib.source_remove(this._parkId);
        this._parkId = 0;
        if (this._icons)
            this._tearDown();
        this._unparkConflicts();
        this.settings = this.borrowed = null;
    }

    _tearDown() {
        Main.layoutManager.disconnectObject(this);
        this.settings.disconnectObject(this);
        if (this._forwardId)
            GLib.source_remove(this._forwardId);
        this._forwardId = 0;
        this._superKey?.destroy();
        this._superKey = null;

        [
            () => this.start.close(0),
            () => this.snap?.destroy(),
            () => this.switching?.destroy(),
            () => this.oldApps?.destroy(),
            () => this.tray.release(),
            () => this._takeover.destroy(),
            () => this._destroyBars(),
            () => this.start.destroy(),
            () => this.tray.destroy(),
            () => this.desktop.destroy(),
            () => this.launchers.destroy(),
            () => this.tooltips.destroy(),
            () => this.theme.destroy(),
        ].forEach(attempt);
        this._takeover = this.snap = this.switching = this.oldApps = null;
        this.start = this.tray = this.desktop = this.launchers = this.tooltips = this.theme = null;
        this.flyouts = this.subFlyouts = null;
        this._icons = null;
    }

    // -- bars ---------------------------------------------------------------

    _buildBars() {
        const {layoutManager} = Main;
        this._destroyBars();
        if (!layoutManager.primaryMonitor)
            return;
        const all = this.settings.get_boolean('all-displays');
        this._bars = layoutManager.monitors
            .filter(m => all || m.index === layoutManager.primaryIndex)
            .map(m => new Taskbar(this, m, m.index === layoutManager.primaryIndex ? this.tray : null));
    }

    _destroyBars() {
        this.start?.close(0);
        this.tray?.closeOverflow();
        this._bars.forEach(bar => {
            bar.releaseTray();
            bar.destroy();
        });
        this._bars = [];
    }

    // The bar on the display being used.
    currentBar() {
        const index = global.display.get_current_monitor();
        return this._bars.find(b => b.monitor.index === index) ?? this._bars[0] ?? null;
    }

    icon(name, suffix = '.svg') {
        const file = `${name}${suffix}`;
        if (!this._icons.has(file))
            this._icons.set(file, Gio.icon_new_for_string(this.dir.get_child('icons').get_child(file).get_path()));
        return this._icons.get(file);
    }

    // Tiling extensions step aside while snapping is on, and come back when it goes off.
    _syncSnap() {
        const on = this.settings.get_boolean('snap-windows');
        if (on && !this.snap) {
            const wanted = TILERS.filter(uuid => Main.extensionManager.lookup(uuid) && this._isWanted(uuid));
            if (wanted.length)
                this._park(wanted);
            attempt(() => (this.snap = new Snap(this)));
        } else if (!on && this.snap) {
            this.snap.destroy();
            this.snap = null;
            this.borrowed.giveBack(name => name === 'org.gnome.mutter edge-tiling');
            this._unpark(this.settings.get_strv('parked').filter(uuid => TILERS.includes(uuid)));
        }
    }

    _syncSuperKey() {
        this._superKey?.destroy();
        this._superKey = null;
        if (this.settings.get_boolean('super-opens-start')) {
            Main.wm.allowKeybinding('overlay-key',
                Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW | Shell.ActionMode.POPUP);
            this._superKey = new SuperKey(() => {
                Main.overview.hide();
                this.start.toggleFrom(this.currentBar());
            });
        } else {
            Main.wm.allowKeybinding('overlay-key', Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW);
        }
    }

    // menu: what was open, or null.
    // Clicking a taskbar button while something is open closes that and presses
    // the button too, instead of needing a second click.
    forwardPress(menu, event) {
        const [x, y] = event.get_coords();
        const button = event.type() === Clutter.EventType.BUTTON_PRESS ? event.get_button() : 1;
        if (this._forwardId)
            GLib.source_remove(this._forwardId);
        this._forwardId = GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
            this._forwardId = 0;
            let actor = global.stage.get_actor_at_pos(Clutter.PickMode.REACTIVE, x, y);
            if (!actor || !this._bars.some(bar => bar.contains(actor)))
                return GLib.SOURCE_REMOVE;
            for (; actor; actor = actor.get_parent()) {
                if (actor.pressFromFlyout) {
                    if (menu?.sourceActor !== actor && !(menu && menu === this.start && actor === menu._bar?.startButton))
                        actor.pressFromFlyout(button);
                    break;
                }
                if (actor instanceof PanelMenu.Button) {
                    if (actor.menu !== menu)
                        actor.menu?.toggle();
                    break;
                }
            }
            return GLib.SOURCE_REMOVE;
        });
    }

    // -- other extensions -----------------------------------------------------

    // Docks and top bar tweaks would fight over the same space, so they are
    // "parked": listed as disabled, which leaves their settings alone, and taking
    // them off that list again brings them back.
    _isWanted(uuid) {
        return (global.settings.get_strv('enabled-extensions').includes(uuid) ||
                (Main.sessionMode.enabledExtensions ?? []).includes(uuid)) &&
            !global.settings.get_strv('disabled-extensions').includes(uuid);
    }

    _conflicts() {
        const {ACTIVE, ACTIVATING, DEACTIVATING} = ExtensionState;
        const tilers = this.settings.get_boolean('snap-windows') ? TILERS : [];
        return [...this.settings.get_strv('conflicts'), ...tilers].filter(uuid => {
            const extension = Main.extensionManager.lookup(uuid);
            return extension && (this._isWanted(uuid) || [ACTIVE, ACTIVATING, DEACTIVATING].includes(extension.state));
        });
    }

    // GNOME loads extensions one by one and gets confused, up to crashing, when
    // the list changes halfway. So wait for that to finish, park the others, and
    // build the taskbar once they are gone.
    _parkConflicts() {
        const {INITIALIZED, ACTIVATING, DEACTIVATING} = ExtensionState;
        const {extensionManager, sessionMode} = Main;
        const loading = () => Main.layoutManager._startingUp ||
            global.settings.get_strv('enabled-extensions').some(uuid => {
                const extension = extensionManager.lookup(uuid);
                // Some are only for the lock screen and never load here.
                return extension && uuid !== this.uuid && this._isWanted(uuid) &&
                    extension.sessionModes.some(m => m === sessionMode.currentMode || m === sessionMode.parentMode) &&
                    [INITIALIZED, ACTIVATING, DEACTIVATING].includes(extension.state);
            });
        let left = PARK_ATTEMPTS;
        this._parkId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, PARK_INTERVAL, () => {
            if (--left > 0 && loading())
                return GLib.SOURCE_CONTINUE;
            const conflicts = this._conflicts();
            if (left > 0 && conflicts.length > 0) {
                const wanted = conflicts.filter(uuid => this._isWanted(uuid));
                // May restart this very extension, which removes this timer.
                if (wanted.length > 0)
                    this._park(wanted);
                return this._parkId ? GLib.SOURCE_CONTINUE : GLib.SOURCE_REMOVE;
            }
            this._parkId = 0;
            this._setUp();
            return GLib.SOURCE_REMOVE;
        });
    }

    _park(uuids) {
        this.settings.set_strv('parked', [...new Set([...this.settings.get_strv('parked'), ...uuids])]);
        Gio.Settings.sync();
        global.settings.set_strv('disabled-extensions',
            [...global.settings.get_strv('disabled-extensions'), ...uuids]);
    }

    _unpark(uuids) {
        this.settings.set_strv('parked', this.settings.get_strv('parked').filter(u => !uuids.includes(u)));
        global.settings.set_strv('disabled-extensions',
            global.settings.get_strv('disabled-extensions').filter(u => !uuids.includes(u)));
        Gio.Settings.sync();
    }

    // disable() also runs when the screen locks or other extensions change;
    // only a real switch-off brings the old dock and top bar extensions back.
    _unparkConflicts() {
        const {borrowed, settings, uuid} = this;
        const off = () => !global.settings.get_strv('enabled-extensions').includes(uuid) ||
            global.settings.get_strv('disabled-extensions').includes(uuid);
        if (!off())
            return;
        attempt(() => borrowed.giveBack());
        if (settings.get_strv('parked').length === 0)
            return;
        // Not while the shell is still busy switching this one off.
        GLib.timeout_add(GLib.PRIORITY_DEFAULT, PARK_INTERVAL, () => {
            const parked = settings.get_strv('parked');
            if (off() && parked.length > 0) {
                settings.set_strv('parked', []);
                global.settings.set_strv('disabled-extensions',
                    global.settings.get_strv('disabled-extensions').filter(u => !parked.includes(u)));
                Gio.Settings.sync();
            }
            return GLib.SOURCE_REMOVE;
        });
    }

    // Log in to the desktop, as Windows does, not to the overview. Extensions may
    // load before, during or after the shell opens it.
    _skipOverviewAtLogin() {
        if (loadedBefore)
            return;
        loadedBefore = true;
        const {layoutManager, overview, sessionMode} = Main;
        if (!layoutManager._startingUp) {
            overview.hide();
            return;
        }
        const {hasOverview} = sessionMode;
        sessionMode.hasOverview = false;
        const id = layoutManager.connect('startup-complete', () => {
            layoutManager.disconnect(id);
            sessionMode.hasOverview = hasOverview;
            overview.hide();
        });
    }
}
