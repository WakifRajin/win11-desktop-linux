// Windows 11 Taskbar - one bar in place of the Ubuntu dock and the top bar.
// SPDX-License-Identifier: GPL-3.0-or-later
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Clutter from 'gi://Clutter';
import Shell from 'gi://Shell';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import {ExtensionState} from 'resource:///org/gnome/shell/misc/extensionUtils.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

import {Accent} from './lib/accent.js';
import {Acrylic} from './lib/acrylic.js';
import {AppGlass} from './lib/appGlass.js';
import {Borrowed} from './lib/borrow.js';
import {BORROWS as CHARACTER_KEYS, Characters} from './lib/characters.js';
import {ContextMenu, FlyoutManager, attempt} from './lib/flyout.js';
import {LauncherEntries} from './lib/launcherEntries.js';
import {isNative, NativeWindows, wantsNative} from './lib/nativeWindows.js';
import {Pickers} from './lib/pickers.js';
import {OldApps} from './lib/oldApps.js';
import {OldIcons} from './lib/oldIcons.js';
import {Osd} from './lib/osd.js';
import {BORROWS, Snap} from './lib/snap.js';
import {StartMenu} from './lib/startMenu.js';
import {Switching} from './lib/switching.js';
import {KeysThrough} from './lib/keysThrough.js';
import {SuperKey, Takeover} from './lib/takeover.js';
import {Taskbar} from './lib/taskbar.js';
import {Theme} from './lib/theme.js';
import {Tooltips} from './lib/tooltip.js';
import {Run} from './lib/run.js';
import {Touches} from './lib/touches.js';
import {Snip} from './lib/snip.js';
import {ShowDesktop, Tray} from './lib/tray.js';
import {WarmUp} from './lib/warmUp.js';
import {onWayland} from './lib/versions.js';

const OURS = ['File Explorer', 'win11-settings', 'Task Manager', 'Windows 11 Desktop'];     // classes of windows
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
        this._mutter = new Gio.Settings({schema_id: 'org.gnome.mutter'});
        this._mutter.connectObject('changed::experimental-features', () => this._syncNative(), this);
        this._syncNative();
        attempt(() => (this.oldIcons ??= new OldIcons()));
        if (this._conflicts().length === 0)
            this._start();
        else
            this._parkConflicts();
    }

    // GNOME does not switch off what failed to start, and that must not leave anyone without a bar.
    _start() {
        try {
            this._setUp();
        } catch (e) {
            attempt(() => this._tearDown());
            attempt(() => this.borrowed.giveBack());
            this._bringBack(this.settings, () => true);
            throw e;
        }
    }

    _setUp() {
        this._icons = new Map();
        this.theme = new Theme();
        attempt(() => (this.accent = new Accent(this, this.theme, () => this.theme.recolour())));
        attempt(() => (this.acrylic = new Acrylic(this.theme, this.settings)));
        attempt(() => (this.pickers = new Pickers()));
        attempt(() => (this.appGlass = this.acrylic && new AppGlass(this.acrylic)));
        this.tooltips = new Tooltips(this.theme);
        this.flyouts = new FlyoutManager(this);
        this.subFlyouts = new FlyoutManager(this);
        this.launchers = new LauncherEntries();
        this.desktop = new ShowDesktop(this);
        this.tray = new Tray(this);
        attempt(() => (this.oldApps = new OldApps(this)));
        this.start = new StartMenu(this);
        this.run = new Run(this);
        attempt(() => (this.touches = new Touches(this)));
        attempt(() => (this.snip = new Snip()));
        attempt(() => (this.osd = new Osd(this)));
        attempt(() => (this.keysThrough = new KeysThrough(this)));
        this._bars = [];
        this._buildBars();
        this._takeover = new Takeover(this);
        attempt(() => (this.switching = new Switching(this)));
        this._syncSnap();
        this._syncCharacters();

        this._syncSuperKey();
        this.settings.connectObject(
            'changed::super-opens-start', () => this._syncSuperKey(),
            'changed::hide-replaced-apps', () => this.start.refresh(),
            'changed::snap-windows', () => this._syncSnap(),
            'changed::clipboard-panel', () => this._syncCharacters(),
            'changed::all-displays', () => this._buildBars(), this);
        Main.layoutManager.connectObject('monitors-changed', () => this._buildBars(), this);
        this._warmUp = new WarmUp(() => Main.panel.statusArea.dateMenu?.menu.actor);
        // In a Wayland session X11 programs cannot tell where the pointer is, so ours would
        // always open on the main display.
        if (onWayland())
            global.window_manager.connectObject('map', (_w, actor) => this._toCurrentDisplay(actor.meta_window), this);
    }

    disable() {
        if (this._parkId)
            GLib.source_remove(this._parkId);
        this._parkId = 0;
        this._mutter.disconnectObject(this);
        this._mutter = null;
        attempt(() => this.native?.destroy());
        this.native = null;
        if (this._icons)
            this._tearDown();
        // The lock screen switches extensions off too, and so does GNOME for a moment when another one is
        // switched off, the tray for one. The guard is for exactly that, so it goes only when this one does.
        if (Main.sessionMode.currentMode !== 'unlock-dialog' && !this._staysOn()) {
            attempt(() => this.oldIcons?.destroy());
            this.oldIcons = null;
        }
        this._unparkConflicts();
        this.settings = this.borrowed = null;
    }

    _staysOn() {
        const has = key => global.settings.get_strv(key).includes(this.uuid);
        return has('enabled-extensions') && !has('disabled-extensions') && !global.settings.get_boolean('disable-user-extensions');
    }

    _tearDown() {
        this._warmUp?.destroy();
        this._warmUp = null;
        Main.layoutManager.disconnectObject(this);
        global.window_manager.disconnectObject(this);
        this.settings.disconnectObject(this);
        if (this._forwardId)
            GLib.source_remove(this._forwardId);
        this._forwardId = 0;
        this._superKey?.destroy();
        this._superKey = null;

        attempt(() => Main.wm.allowKeybinding('overlay-key', Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW));
        // They would lie over the lock screen.
        for (const menus of [this.flyouts, this.subFlyouts])
            [...menus?._menus ?? []].filter(m => m instanceof ContextMenu).forEach(m => attempt(() => m.destroy()));

        [
            () => this.start.close(0),
            () => this.touches?.destroy(),
            () => this.run?.destroy(),
            () => this.snip?.destroy(),
            () => this.osd?.destroy(),
            () => this.keysThrough?.destroy(),
            () => this.characters?.destroy(Main.sessionMode.currentMode !== 'unlock-dialog'),
            () => this.snap?.destroy(),
            () => this.switching?.destroy(),
            () => this.oldApps?.destroy(),
            () => this.tray.release(),
            () => this._takeover?.destroy(),
            () => this._destroyBars(),
            () => this.start.destroy(),
            () => this.tray.destroy(),
            () => this.desktop.destroy(),
            () => this.launchers.destroy(),
            () => this.tooltips.destroy(),
            () => this.pickers?.destroy(),
            () => this.appGlass?.destroy(),
            () => this.acrylic?.destroy(),
            () => this.accent?.destroy(),
            () => this.theme.destroy(),
        ].forEach(attempt);
        this.accent = this.run = this.characters = this._takeover = this.osd = this.acrylic = this.appGlass = this.pickers = this.touches = this.keysThrough = this.snap = this.switching = this.oldApps = null;
        this.start = this.tray = this.desktop = this.launchers = this.tooltips = this.theme = null;
        this.flyouts = this.subFlyouts = null;
        this._icons = null;
    }

    _syncNative() {
        const on = wantsNative(this._mutter);
        if (on && !this.native) {
            attempt(() => (this.native = new NativeWindows()));
        } else if (!on && this.native) {
            this.native.destroy();
            this.native = null;
        }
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
        this._bars.forEach(bar => this.touches?.keepWhole(bar));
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

    _toCurrentDisplay(window) {
        const monitor = global.display.get_current_monitor();
        if (OURS.includes(window.get_wm_class()) && !isNative(window) && window.window_type === Meta.WindowType.NORMAL &&
            !window.get_transient_for() && window.get_monitor() !== monitor)
            window.move_to_monitor(monitor);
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
            this.borrowed.giveBack(name => BORROWS.includes(name));
            this._unpark(this.settings.get_strv('parked').filter(uuid => TILERS.includes(uuid)));
        }
    }

    _syncCharacters() {
        const on = this.settings.get_boolean('clipboard-panel');
        if (on && !this.characters) {
            attempt(() => (this.characters = new Characters(this)));
        } else if (!on && this.characters) {
            this.characters.destroy(true);
            this.characters = null;
            this.borrowed.giveBack(name => CHARACTER_KEYS.includes(name));
            this.touches?.syncKeys();       // may want one of these as well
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
                this.keysThrough?.makeWay();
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
        // The clocks of the other bars lend themselves to the calendar only while it is open.
        const [x, y] = event.get_coords(), source = menu?.sourceActor;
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
                    if (source !== actor && !(menu && menu === this.start && actor === menu._bar?.startButton))
                        actor.pressFromFlyout(button);
                    break;
                }
                if (actor instanceof PanelMenu.Button) {
                    if (actor.menu !== menu) {
                        actor.menu?.toggle();
                    } else if (source !== actor) {
                        menu.sourceActor = actor;
                        menu.open();
                    }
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
        const {ACTIVE, INITIALIZED, ACTIVATING, DEACTIVATING} = ExtensionState;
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
                else if (conflicts.every(uuid => extensionManager.lookup(uuid).state === ACTIVE))
                    this._remindGnome();
                return this._parkId ? GLib.SOURCE_CONTINUE : GLib.SOURCE_REMOVE;
            }
            this._parkId = 0;
            this._start();
            return GLib.SOURCE_REMOVE;
        });
    }

    _park(uuids) {
        this.settings.set_strv('parked', [...new Set([...this.settings.get_strv('parked'), ...uuids])]);
        Gio.Settings.sync();
        global.settings.set_strv('disabled-extensions',
            [...global.settings.get_strv('disabled-extensions'), ...uuids]);
    }

    // While it is still switching extensions on after login, newer versions do that from a list that is out of date by the
    // time it is through, and one that was just parked is back. It compares again when the list changes, be it in its order.
    _remindGnome() {
        const list = global.settings.get_strv('disabled-extensions'), once = [...new Set(list)];
        global.settings.set_strv('disabled-extensions',
            once.length < list.length ? once : once.length > 1 ? [...once.slice(1), once[0]] : [...once, ...once]);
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
            global.settings.get_strv('disabled-extensions').includes(uuid) || global.settings.get_boolean('disable-user-extensions');
        if (!off())
            return;
        attempt(() => borrowed.giveBack());
        if (settings.get_strv('parked').length === 0)
            return;
        this._bringBack(settings, off);
    }

    _bringBack(settings, sure) {
        // Not while the shell is still busy switching this one off.
        GLib.timeout_add(GLib.PRIORITY_DEFAULT, PARK_INTERVAL, () => {
            const parked = settings.get_strv('parked');
            if (sure() && parked.length > 0) {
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
