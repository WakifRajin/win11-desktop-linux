// Keeps GNOME alive when the tray goes away, as it does each time the screen locks.
// Some apps have a tray icon that is an X11 window inside the bar. When GNOME drops such an icon it hands the
// window back to the app without asking whether it is still there. An app that closes it in that very moment, which
// many do because the tray went away, makes GNOME abort: the whole desktop is gone. So the tray is put aside
// instead, icons can still come and go there, and it is handed back when the extension that shows it returns.
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {attempt} from './flyout.js';

const EXTENSIONS = ['ubuntu-appindicators@ubuntu.com', 'appindicatorsupport@rgcjonas.gmail.com'];
const CALM = 10;            // seconds

// Outlives the taskbar, which is off too while the screen is locked.
let aside = null;           // {tray, icons, ids, timer}

function follow(tray, added, removed) {
    const ids = [tray.connect('tray-icon-added', (_t, icon) => added(icon)), tray.connect('tray-icon-removed', (_t, icon) => removed(icon))];
    return () => ids.forEach(id => tray.disconnect(id));
}

function putAside(tray, icons) {
    letGo();
    aside = {tray, icons: new Set(icons)};
    aside.unfollow = follow(tray, icon => aside.icons.add(icon), icon => {
        aside.icons.delete(icon);
        icon.destroy();
    });
    // Nobody wants it back: the tray was switched off, not the screen locked.
    aside.timer = GLib.timeout_add_seconds(GLib.PRIORITY_LOW, CALM, () => {
        if (Main.sessionMode.currentMode === 'unlock-dialog')
            return GLib.SOURCE_CONTINUE;
        aside.timer = 0;
        letGo();
        return GLib.SOURCE_REMOVE;
    });
}

function takeBack() {
    const {tray, icons, unfollow, timer} = aside;
    if (timer)
        GLib.source_remove(timer);
    unfollow();
    aside = null;
    return [tray, [...icons]];
}

function letGo() {
    if (!aside)
        return;
    const [tray, icons] = takeBack();
    tray.unmanage_screen();
    // By then the apps have closed them or moved on.
    GLib.timeout_add_seconds(GLib.PRIORITY_LOW, CALM, () => {
        icons.forEach(icon => attempt(() => icon.destroy()));
        return GLib.SOURCE_REMOVE;
    });
}

function takeOut(indicator) {
    const {icon} = indicator, {wm_class: name, pid} = icon;
    icon.get_parent()?.remove_child(icon);
    icon.clear_effects();
    // The indicator goes the usual way, with something harmless in the icon's place.
    indicator._icon = Object.assign(new St.Widget(), {wm_class: name, pid, disconnect() {}});
    indicator._monitorIconEffects = () => {};
    indicator.destroy();
    return icon;
}

function disable() {
    if (!this._tray)
        return;
    const tray = this._tray, icons = [];
    this._tray = null;
    this.emit('destroy');           // what listens to the tray stops at this
    for (const indicator of Object.values(Main.panel.statusArea)) {
        if (indicator?.icon instanceof Shell.TrayIcon)
            attempt(() => icons.push(takeOut(indicator)));
    }
    putAside(tray, icons);
}

function enable() {
    const [tray, icons] = takeBack();
    this._tray = tray;
    const unfollow = follow(tray, icon => this.onTrayIconAdded(tray, icon), icon => this.onTrayIconRemoved(tray, icon));
    const id = this.connect('destroy', () => {
        this.disconnect(id);
        unfollow();
    });
    icons.forEach(icon => attempt(() => this.onTrayIconAdded(tray, icon)));
}

export class OldIcons {
    constructor() {
        this._undo = [];
        EXTENSIONS.forEach(uuid => this._guard(uuid).catch(e => console.warn(`win11-taskbar: ${uuid}: ${e.message}`)));
    }

    async _guard(uuid) {
        const file = Main.extensionManager.lookup(uuid)?.dir.get_child('trayIconsManager.js');
        if (!file?.query_exists(null) || !Shell.TrayManager.prototype.unmanage_screen)
            return;
        const {prototype} = (await import(file.get_uri())).TrayIconsManager;
        const {_enable, _disable} = prototype;
        if (this._gone || ![_enable, _disable, prototype.onTrayIconAdded, prototype.onTrayIconRemoved].every(f => typeof f === 'function'))
            return;
        const ours = function () {
            return aside && !this._tray ? enable.call(this) : _enable.call(this);
        };
        prototype._enable = ours;
        prototype._disable = disable;
        this._undo.push(() => {
            if (prototype._enable === ours)
                Object.assign(prototype, {_enable, _disable});
        });
    }

    destroy() {
        this._gone = true;
        this._undo.forEach(undo => undo());
    }
}
