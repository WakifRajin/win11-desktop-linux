// Which keys lead to Alt+Tab, Task View and the virtual desktops. GNOME keeps
// its own answer for whatever is switched off.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {showSwitcher} from './altTab.js';
import {TaskView} from './taskView.js';

const TAB_KEYS = ['switch-windows', 'switch-windows-backward', 'switch-applications', 'switch-applications-backward'];
const SUPER = Clutter.ModifierType.SUPER_MASK | Clutter.ModifierType.MOD4_MASK;
export const WINDOW_KEYS = ['org.gnome.mutter dynamic-workspaces', 'org.gnome.mutter workspaces-only-on-primary',
    'org.gnome.desktop.wm.preferences num-workspaces'];

export class Switching {
    constructor(host) {
        this._host = host;
        const {settings} = host;
        this.taskView = new TaskView(host);
        for (const name of TAB_KEYS) {
            Main.wm.setCustomKeybindingHandler(name, Shell.ActionMode.NORMAL, (...args) => {
                const binding = args.at(-1);        // since 48 the event comes before it
                if (binding.get_mask() & SUPER && settings.get_boolean('task-view'))
                    this.taskView.toggle();
                else if (!(binding.get_mask() & SUPER) && settings.get_boolean('alt-tab'))
                    this._switchWindows(binding);
                else
                    Main.wm._startSwitcher(...args);
            });
        }
        this._keys = {
            'desktop-new': () => this.taskView.addDesktop(true),
            'desktop-close': () => this.taskView.removeDesktop(global.workspace_manager.get_active_workspace()),
            'desktop-left': () => this._go(Meta.MotionDirection.LEFT),
            'desktop-right': () => this._go(Meta.MotionDirection.RIGHT),
        };
        for (const [name, fn] of Object.entries(this._keys)) {
            Main.wm.addKeybinding(name, settings, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT, Shell.ActionMode.NORMAL,
                () => settings.get_boolean('task-view') && fn());
        }
        settings.connectObject('changed::task-view', () => this._syncDesktops(), this);
        this._syncDesktops();
    }

    // Whether this is one of the keys that move on in Alt+Tab.
    isTab(action) {
        return [Meta.KeyBindingAction.SWITCH_WINDOWS, Meta.KeyBindingAction.SWITCH_WINDOWS_BACKWARD,
            Meta.KeyBindingAction.SWITCH_APPLICATIONS, Meta.KeyBindingAction.SWITCH_APPLICATIONS_BACKWARD].includes(action);
    }

    _switchWindows(binding) {
        this.taskView.close(null, {animate: false});
        showSwitcher(this._host, binding);
    }

    _go(direction) {
        const to = global.workspace_manager.get_active_workspace().get_neighbor(direction);
        if (to)
            Main.wm.actionMoveWorkspace(to);
    }

    // In Windows a desktop stays until it is closed, also when it is empty.
    _syncDesktops() {
        const {borrowed, settings} = this._host;
        if (!settings.get_boolean('task-view')) {
            this.taskView.close(null, {animate: false});
            borrowed.giveBack(name => WINDOW_KEYS.includes(name));
            return;
        }
        if (Meta.prefs_get_dynamic_workspaces()) {
            const manager = global.workspace_manager;
            let count = manager.n_workspaces;
            const empty = i => i !== manager.get_active_workspace_index() &&
                !manager.get_workspace_by_index(i).list_windows().some(w => !w.is_on_all_workspaces());
            while (count > 1 && empty(count - 1))
                count--;
            borrowed.set('org.gnome.desktop.wm.preferences', 'num-workspaces', new GLib.Variant('i', count));
            borrowed.set('org.gnome.mutter', 'dynamic-workspaces', new GLib.Variant('b', false));
        }
        borrowed.set('org.gnome.mutter', 'workspaces-only-on-primary', new GLib.Variant('b', false));
        Gio.Settings.sync();
    }

    destroy() {
        this._host.settings.disconnectObject(this);
        this.taskView.destroy();
        TAB_KEYS.forEach(name =>
            Main.wm.setCustomKeybindingHandler(name, Shell.ActionMode.NORMAL, Main.wm._startSwitcher.bind(Main.wm)));
        Object.keys(this._keys).forEach(name => Main.wm.removeKeybinding(name));
    }
}
