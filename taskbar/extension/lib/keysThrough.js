// Shortcuts while Start or another menu of the desktop is open. GNOME leaves most of them out then; in Windows
// the menu closes and the shortcut does what it always does.
import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import Shell from 'gi://Shell';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const {NORMAL, POPUP} = Shell.ActionMode;

export class KeysThrough {
    constructor(host) {
        this._host = host;
        const wm = global.window_manager;
        // Whichever handler refuses a key has the last word, so GNOME's own has to rest.
        this._blocked = GObject.signal_handler_find(wm, {signalId: 'filter-keybinding'});
        if (!this._blocked)
            return;
        GObject.signal_handler_block(wm, this._blocked);
        this._id = wm.connect('filter-keybinding', (_wm, binding) => {
            // Since 50 this is asked once more when the key is let go, by which time its own menu may be open.
            if (Clutter.get_current_event()?.type() === Clutter.EventType.KEY_RELEASE)
                return Main.wm._filterKeybinding(global.window_manager, binding);
            const refused = this._refuse(binding);
            if (!refused)
                host.appGlass?.closeMenus();
            return refused;
        });
    }

    _refuse(binding) {
        const refused = () => Main.wm._filterKeybinding(global.window_manager, binding);
        if (Main.actionMode !== POPUP || !refused())
            return refused();
        const name = binding.get_name();
        if (!binding.is_builtin() && !(Main.wm._allowedKeybindings[name] & NORMAL))
            return true;
        const open = this._open();
        if (!open.length)       // something else, such as Alt+Tab, which has keys of its own
            return true;
        open.forEach(menu => menu.close());
        // Alt+F4 is meant for the menu then, not for the window under it.
        return name === 'close' || refused();
    }

    // Start opens with the Windows key whatever else is open, which goes, as with a click on its button.
    makeWay() {
        this._open().filter(menu => menu !== this._host.start).forEach(menu => menu.close());
        this._host.appGlass?.closeMenus();
    }

    _open() {
        const {flyouts, subFlyouts} = this._host;
        return [subFlyouts, flyouts, Main.panel.menuManager, Main.wm._windowMenuManager?._manager]
            .map(manager => manager?.activeMenu).filter(menu => menu?.isOpen);
    }

    destroy() {
        if (!this._blocked)
            return;
        global.window_manager.disconnect(this._id);
        GObject.signal_handler_unblock(global.window_manager, this._blocked);
        this._blocked = 0;
    }
}
