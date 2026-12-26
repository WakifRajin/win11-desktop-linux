// Right-click menus: app jump lists, the Start button's quick links and the
// taskbar's own menu.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as AppFavorites from 'resource:///org/gnome/shell/ui/appFavorites.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as SystemActions from 'resource:///org/gnome/shell/misc/systemActions.js';

import {ContextMenu, pointerAnchor} from './flyout.js';
import {windowsOf} from './apps.js';

const TERMINALS = ['terminator.desktop', 'org.gnome.Ptyxis.desktop', 'org.gnome.Console.desktop', 'org.gnome.Terminal.desktop'];
// The Windows 11 style one when it is installed, else GNOME's System Monitor.
const TASK_MANAGERS = ['win11-task-manager.desktop', 'org.gnome.SystemMonitor.desktop'];

export const lookup = id => Shell.AppSystem.get_default().lookup_app(id);
export const taskManager = () => TASK_MANAGERS.find(id => lookup(id));

export function openApp(id) {
    lookup(id)?.activate();
    Main.overview.hide();
}

export function openFileManager() {
    const info = Gio.AppInfo.get_default_for_type('inode/directory', false);
    const app = info && lookup(info.get_id());
    if (app)
        app.state === Shell.AppState.RUNNING && app.can_open_new_window() ? app.open_new_window(-1) : app.activate();
}

// start: the Start menu, when the menu is opened from one of its tiles
export function showAppMenu(host, app, source, {fromTaskbar = false, start = null} = {}) {
    const menu = start
        ? new ContextMenu(host, pointerAnchor(), {alignment: 0, side: St.Side.TOP, manager: host.subFlyouts})
        : new ContextMenu(host, source, {alignment: 0.5});
    const act = fn => event => {
        start?.close();
        fn(event);
        Main.overview.hide();
    };
    const info = app.app_info;
    const isolate = host.settings.get_boolean('isolate-workspaces');
    const windows = windowsOf(app, isolate);

    if (windows.length > 1) {
        menu.addHeader('Windows');
        windows.slice(0, 12).forEach(w =>
            menu.add(w.title || app.get_name(), 'focus-windows-symbolic', act(() => Main.activateWindow(w))));
        menu.addSeparator();
    }
    const actions = info?.list_actions() ?? [];
    if (actions.length) {
        menu.addHeader('Tasks');
        actions.forEach(action => menu.add(info.get_action_name(action), 'go-next-symbolic',
            act(event => app.launch_action(action, event.get_time(), -1))));
        menu.addSeparator();
    }

    menu.add(app.get_name(), () => app.create_icon_texture(16), act(() => {
        if (app.state === Shell.AppState.RUNNING && app.can_open_new_window())
            app.open_new_window(-1);
        else
            app.activate();
    }));
    addGpuItem(menu, app, act);

    const id = app.get_id();
    if (!app.is_window_backed()) {
        const favorites = AppFavorites.getAppFavorites();
        if (start) {
            const pinned = start.isPinned(id);
            menu.add(pinned ? 'Unpin from Start' : 'Pin to Start', pinned ? 'list-remove-symbolic' : 'view-pin-symbolic',
                () => start.setPinned(id, !pinned));
        }
        const pinned = favorites.isFavorite(id);
        menu.add(pinned ? 'Unpin from taskbar' : 'Pin to taskbar', pinned ? 'list-remove-symbolic' : 'view-pin-symbolic',
            () => pinned ? favorites.removeFavorite(id) : favorites.addFavorite(id));
        if (lookup('org.gnome.Software.desktop'))
            menu.add('App details', 'help-about-symbolic', act(() => showDetails(id)));
    }
    if (windows.length) {
        if (fromTaskbar)
            menu.addSeparator();
        menu.add(windows.length > 1 ? 'Close all windows' : 'Close window', 'window-close-symbolic',
            act(() => windows.forEach(w => w.delete(global.get_current_time()))));
    }
    menu.popup();
}

function addGpuItem(menu, app, act) {
    const dual = global.get_switcheroo_control()?.get_cached_property('HasDualGpu')?.unpack();
    if (!dual || app.state !== Shell.AppState.STOPPED || !app.app_info)
        return;
    const other = app.app_info.get_boolean('PrefersNonDefaultGPU')
        ? Shell.AppLaunchGpu.DEFAULT : Shell.AppLaunchGpu.DISCRETE;
    menu.add(other === Shell.AppLaunchGpu.DEFAULT ? 'Open with integrated graphics' : 'Open with the graphics card',
        'video-display-symbolic', act(() => app.launch(0, -1, other)));
}

function showDetails(id) {
    const args = new GLib.Variant('(ss)', [id, '']);
    Gio.DBus.session.call('org.gnome.Software', '/org/gnome/Software', 'org.gtk.Actions', 'Activate',
        new GLib.Variant('(sava{sv})', ['details', [args], null]), null, 0, -1, null, null);
}

export function addPowerItems(menu, before = () => {}) {
    const actions = SystemActions.getDefault();
    actions.forceUpdate();
    const items = [
        ['canLockScreen', 'Lock', 'system-lock-screen-symbolic', 'activateLockScreen'],
        ['canSuspend', 'Sleep', 'weather-clear-night-symbolic', 'activateSuspend'],
        ['canPowerOff', 'Shut down', 'system-shutdown-symbolic', 'activatePowerOff'],
        ['canRestart', 'Restart', 'system-reboot-symbolic', 'activateRestart'],
        ['canLogout', 'Sign out', 'system-log-out-symbolic', 'activateLogout'],
        ['canSwitchUser', 'Switch user', 'system-users-symbolic', 'activateSwitchUser'],
    ];
    for (const [can, label, icon, method] of items) {
        if (actions[can]) {
            menu.add(label, icon, () => {
                before();
                actions[method]();
            });
        }
    }
}

// What Windows shows on Win+X.
export function showStartContextMenu(host, source, start) {
    const menu = new ContextMenu(host, source, {alignment: 0.5});
    const entry = (label, icon, id) => {
        if (lookup(id))
            menu.add(label, icon, () => openApp(id));
    };
    entry('Installed apps', 'view-grid-symbolic', 'gnome-applications-panel.desktop');
    entry('Power options', 'battery-good-symbolic', 'gnome-power-panel.desktop');
    entry('System', 'computer-symbolic', 'gnome-about-panel.desktop');
    entry('Network connections', 'network-wireless-symbolic', 'gnome-network-panel.desktop');
    entry('Disk management', 'drive-harddisk-symbolic', 'org.gnome.DiskUtility.desktop');
    const terminal = TERMINALS.find(id => lookup(id));
    if (terminal)
        entry('Terminal', 'utilities-terminal-symbolic', terminal);
    menu.addSeparator();
    entry('Task Manager', 'utilities-system-monitor-symbolic', taskManager() ?? '');
    entry('Settings', 'emblem-system-symbolic', 'org.gnome.Settings.desktop');
    menu.add('File Explorer', 'folder-symbolic', () => openFileManager());
    menu.add('Search', host.icon('search-symbolic'), () => start.open({search: true}));
    menu.add('Run', 'system-run-symbolic', () => Main.openRunDialog());
    menu.addSeparator();
    addPowerItems(menu.addSubMenu('Shut down or sign out', 'system-shutdown-symbolic'), () => menu.close());
    menu.add('Desktop', 'user-desktop-symbolic', () => host.desktop.toggle());
    menu.popup();
}

export function showTaskbarMenu(host) {
    const menu = new ContextMenu(host, pointerAnchor(), {alignment: 0});
    menu.add('Show the desktop', 'user-desktop-symbolic', () => host.desktop.toggle());
    const manager = taskManager();
    if (manager)
        menu.add('Task Manager', 'utilities-system-monitor-symbolic', () => openApp(manager));
    menu.addSeparator();
    menu.add('Taskbar settings', 'emblem-system-symbolic', () => host.openPreferences());
    menu.popup();
}
