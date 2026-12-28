// Shows the shell's status icons in the Windows 11 style. The shell goes on
// asking for its own icons by name; each is swapped where it stands, every time
// it changes, and destroy() puts the shell's own ones back.
import Gio from 'gi://Gio';
import St from 'gi://St';

import {attempt} from './flyout.js';

const DRAWN = {
    'network-wireless-signal-none': 'wifi-1',
    'network-wireless-signal-weak': 'wifi-1',
    'network-wireless-signal-ok': 'wifi-2',
    'network-wireless-signal-good': 'wifi-3',
    'network-wireless-signal-excellent': 'wifi-4',
    'network-wireless': 'wifi-4',
    'network-wireless-acquiring': 'wifi-0',
    'network-wireless-offline': 'wifi-off',
    'network-wireless-disabled': 'wifi-off',
    'network-wireless-no-route': 'wifi-problem',
    'network-wired': 'wired',
    'network-wired-acquiring': 'wired',
    'network-wired-disconnected': 'wired-off',
    'network-wired-no-route': 'wired-problem',
    'network-error': 'wired-problem',
    'audio-volume-muted': 'volume-muted',
    'audio-volume-low': 'volume-1',
    'audio-volume-medium': 'volume-2',
    'audio-volume-high': 'volume-3',
    'audio-volume-overamplified': 'volume-3',
    'audio-headphones': 'headphones',
    'audio-input-microphone': 'mic',
    'microphone-sensitivity-muted': 'mic-off',
    'microphone-sensitivity-low': 'mic',
    'microphone-sensitivity-medium': 'mic',
    'microphone-sensitivity-high': 'mic',
    'display-brightness': 'brightness',
    'airplane-mode': 'airplane',
    'night-light': 'night-light',
    'dark-mode': 'dark-mode',
    'notifications-disabled': 'bell-off',
    'power-profile-performance': 'power-performance',
    'power-profile-balanced': 'power-balanced',
    'power-profile-power-saver': 'power-saver',
    'bluetooth': 'bluetooth',
    'bluetooth-active': 'bluetooth',
    'bluetooth-disabled': 'bluetooth',
    'bluetooth-acquiring': 'bluetooth',
    'location-services-active': 'location',
    'screenshooter': 'screenshot',
    'object-select': 'check',
    'go-next': 'chevron-right',
    'go-previous': 'chevron-left',
};

export class Redraw {
    constructor(host) {
        this._host = host;
        this._actors = new Set();
        this._originals = new Map();    // icon: what the shell had in it
        this._ours = new Map();         // file name: its icon
    }

    // Looks after every icon in here, also those that are added later.
    watch(actor) {
        if (this._actors.has(actor))
            return;
        this._actors.add(actor);
        actor.connectObject('destroy', () => {
            this._actors.delete(actor);
            this._originals.delete(actor);
        }, this);
        if (actor instanceof St.Icon) {
            actor.connectObject('notify::gicon', () => this._sync(actor), 'notify::icon-name', () => this._sync(actor), this);
            this._sync(actor);
        } else {
            actor.connectObject('child-added', (_a, child) => this.watch(child), this);
            actor.get_children().forEach(child => this.watch(child));
        }
    }

    _drawn(name) {
        if (!this._ours.has(name))
            this._ours.set(name, this._host.icon(`${name}-symbolic`));
        return this._ours.get(name);
    }

    _sync(icon) {
        const {gicon} = icon;
        if (!gicon || [...this._ours.values()].includes(gicon))
            return;
        const name = gicon instanceof Gio.ThemedIcon ? DRAWN[gicon.get_names()[0]?.replace(/-symbolic$/, '')] : null;
        if (name) {
            this._originals.set(icon, gicon);
            icon.gicon = this._drawn(name);
        } else {
            this._originals.delete(icon);
        }
    }

    destroy() {
        this._actors.forEach(actor => actor.disconnectObject(this));
        this._actors.clear();
        for (const [icon, gicon] of this._originals)
            attempt(() => (icon.gicon = gicon));
        this._originals.clear();
    }
}
