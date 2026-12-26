// Quick settings tiles that Windows has and GNOME does not: mobile hotspot,
// project, cast and accessibility. Each one works with what GNOME offers.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import NM from 'gi://NM';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {QuickMenuToggle} from 'resource:///org/gnome/shell/ui/quickSettings.js';

import {lookup, openApp} from './menus.js';

const CAST_APP = 'org.gnome.NetworkDisplays.desktop';

class ExtraTile {
    constructor(host, id, title, icon, settings, settingsLabel) {
        this.host = host;
        this.id = id;
        this.settings = settings;
        this.item = new QuickMenuToggle({title, gicon: host.icon(`${icon}-symbolic`), toggleMode: false});
        this.item._win11Id = id;
        this.item._win11Settings = settings;
        const {menu} = this.item;
        menu.setHeader(host.icon(`${icon}-symbolic`), title);
        this.section = new PopupMenu.PopupMenuSection();
        menu.addMenuItem(this.section);
        menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        menu.addAction(settingsLabel, () => {
            Main.panel.closeQuickSettings();
            openApp(settings);
        });
        this.item.connect('clicked', () => this.onClicked());
        menu.connect('open-state-changed', (_m, open) => open && this.fill());
    }

    onClicked() {
        this.item.menu.open();
    }

    fill() {}

    note(text) {
        const item = new PopupMenu.PopupMenuItem(text, {reactive: false, can_focus: false, style_class: 'win11-quick-note'});
        item.label.clutter_text.set({line_wrap: true});
        this.section.addMenuItem(item);
    }

    destroy() {
        this.item.menu.destroy();
        this.item.destroy();
    }
}

// -- project: which displays to use ------------------------------------------

class Project extends ExtraTile {
    constructor(host) {
        super(host, 'project', 'Project', 'project', 'gnome-display-panel.desktop', 'Display settings');
        this.item.menuEnabled = false;
        this.manager = global.backend.get_monitor_manager();
    }

    fill() {
        this.section.removeAll();
        const {manager} = this, Type = Meta.MonitorSwitchConfigType;
        if (!manager.can_switch_config()) {
            this.note('Connect a second display, then choose here how to use it.');
            return;
        }
        const choices = [['Duplicate', Type.ALL_MIRROR], ['Extend', Type.ALL_LINEAR]];
        if (manager.has_builtin_panel) {
            choices.unshift(['PC screen only', Type.BUILTIN]);
            choices.push(['Second screen only', Type.EXTERNAL]);
        }
        const current = manager.get_switch_config();
        for (const [label, type] of choices) {
            const item = this.section.addAction(label, () => {
                Main.panel.closeQuickSettings();
                manager.switch_config(type);
            });
            item.setOrnament(type === current ? PopupMenu.Ornament.CHECK : PopupMenu.Ornament.NONE);
        }
    }
}

// -- cast: to a wireless display ---------------------------------------------

class Cast extends ExtraTile {
    constructor(host) {
        super(host, 'cast', 'Cast', 'cast', 'gnome-display-panel.desktop', 'Display settings');
        this.item.menuEnabled = false;
    }

    onClicked() {
        if (!lookup(CAST_APP)) {
            this.item.menu.open();
            return;
        }
        Main.panel.closeQuickSettings();
        openApp(CAST_APP);
    }

    fill() {
        this.section.removeAll();
        this.note('Casting to a TV or wireless display needs the free app Network Displays, which is not installed.');
        this.section.addAction('Show it in the app store', () => {
            Main.panel.closeQuickSettings();
            Gio.AppInfo.launch_default_for_uri_async('appstream://org.gnome.NetworkDisplays',
                global.create_app_launch_context(0, -1), null, (_o, result) => {
                    try {
                        Gio.AppInfo.launch_default_for_uri_finish(result);
                    } catch (e) {
                        Main.notifyError('The app store could not be opened', e.message);
                    }
                });
        });
    }
}

// -- accessibility -----------------------------------------------------------

class Accessibility extends ExtraTile {
    constructor(host) {
        super(host, 'accessibility', 'Accessibility', 'accessibility', 'gnome-universal-access-panel.desktop', 'Accessibility settings');
        this.item.menuEnabled = false;
        const apps = new Gio.Settings({schema_id: 'org.gnome.desktop.a11y.applications'});
        for (const [label, key] of [['Magnifier', 'screen-magnifier-enabled'], ['Narrator (screen reader)', 'screen-reader-enabled'],
            ['On-screen keyboard', 'screen-keyboard-enabled']]) {
            const item = new PopupMenu.PopupSwitchMenuItem(label, apps.get_boolean(key));
            item.connect('toggled', (_i, on) => apps.set_boolean(key, on));
            apps.connectObject(`changed::${key}`, () => {
                item.setToggleState(apps.get_boolean(key));
                this._sync();
            }, item);
            this.section.addMenuItem(item);
        }
        this._apps = apps;
        this._sync();
    }

    _sync() {
        this.item.checked = ['screen-magnifier-enabled', 'screen-reader-enabled', 'screen-keyboard-enabled']
            .some(key => this._apps.get_boolean(key));
    }
}

// -- mobile hotspot ----------------------------------------------------------

export function hotspotConnection(name, password) {
    const connection = NM.SimpleConnection.new();
    const add = (Type, values) => connection.add_setting(new Type(values));
    add(NM.SettingConnection, {id: 'Mobile hotspot', uuid: NM.utils_uuid_generate(), type: '802-11-wireless', autoconnect: false});
    add(NM.SettingWireless, {ssid: new GLib.Bytes(new TextEncoder().encode(name)), mode: 'ap'});
    const security = new NM.SettingWirelessSecurity({'key-mgmt': 'wpa-psk', psk: password});
    security.add_proto('rsn');
    security.add_pairwise('ccmp');
    security.add_group('ccmp');
    connection.add_setting(security);
    add(NM.SettingIP4Config, {method: 'shared'});
    add(NM.SettingIP6Config, {method: 'auto'});
    return connection;
}

// Ten letters and digits, without those that look alike.
function newPassword() {
    const letters = 'abcdefghjkmnpqrstuvwxyz23456789';
    const stream = Gio.File.new_for_path('/dev/urandom').read(null);
    const bytes = stream.read_bytes(10, null).toArray();
    stream.close(null);
    return [...bytes].map(b => letters[b % letters.length]).join('');
}

const isHotspot = connection => connection?.get_setting_wireless()?.mode === 'ap';

class Hotspot extends ExtraTile {
    constructor(host) {
        super(host, 'hotspot', 'Mobile hotspot', 'hotspot', 'gnome-wifi-panel.desktop', 'Wi-Fi settings');
        this.item.visible = false;      // until a Wi-Fi card that can do it is found
        this.item._win11Switch = () => this.active ? this.stop() : this.start();
        this._cancellable = new Gio.Cancellable();
        NM.Client.new_async(this._cancellable, (_o, result) => {
            try {
                this.client = NM.Client.new_finish(result);
            } catch {
                return;     // no NetworkManager, no hotspot
            }
            if (this._cancellable.is_cancelled())
                return;
            this.client.connectObject('notify::active-connections', () => this.sync(), 'notify::wireless-enabled', () => this.sync(),
                'device-added', () => this.sync(), 'device-removed', () => this.sync(), this.item);
            this.sync();
        });
    }

    get device() {
        return this.client?.get_devices().find(d => d instanceof NM.DeviceWifi &&
            d.wireless_capabilities & NM.DeviceWifiCapabilities.AP) ?? null;
    }

    get active() {
        return this.client?.get_active_connections().find(a => isHotspot(a.connection)) ?? null;
    }

    // One card cannot be on a Wi-Fi network and share a network of its own.
    get cutsWifi() {
        const current = this.device?.active_connection;
        return !!current && !isHotspot(current.connection);
    }

    sync() {
        this.item.visible = !!this.device;
        this.item.checked = !!this.active;
        if (this.item.menu.isOpen)
            this.fill();
    }

    onClicked() {
        if (this.active)
            this.stop();
        else if (this.cutsWifi || !this.client?.wireless_enabled)
            this.item.menu.open();      // which says what will happen
        else
            this.start();
    }

    start() {
        const {client, device} = this;
        if (!device || !client.wireless_enabled) {
            this.item.notify('checked');
            return;
        }
        this._before = this.cutsWifi ? device.active_connection.connection : null;
        const done = finish => (_c, result) => {
            try {
                client[finish](result);
            } catch (e) {
                if (!this._cancellable.is_cancelled())
                    Main.notifyError('The mobile hotspot could not be started', e.message);
            }
        };
        const saved = client.get_connections().find(isHotspot);
        if (saved) {
            client.activate_connection_async(saved, device, null, this._cancellable, done('activate_connection_finish'));
        } else {
            client.add_and_activate_connection_async(hotspotConnection(GLib.get_host_name(), newPassword()), device, null,
                this._cancellable, done('add_and_activate_connection_finish'));
        }
    }

    stop() {
        const {client, active, device} = this;
        client.deactivate_connection_async(active, this._cancellable, (_c, result) => {
            try {
                client.deactivate_connection_finish(result);
                // Back to the network from before.
                if (this._before && client.get_connections().some(c => c.get_uuid() === this._before.get_uuid()))
                    client.activate_connection_async(this._before, device, null, this._cancellable, null);
                this._before = null;
            } catch (e) {
                if (!this._cancellable.is_cancelled())
                    Main.notifyError('The mobile hotspot could not be stopped', e.message);
            }
        });
    }

    fill() {
        const {section, client, active} = this;
        section.removeAll();
        if (!client?.wireless_enabled) {
            this.note('Turn on Wi-Fi first.');
            return;
        }
        if (!active && this.cutsWifi)
            this.note(`Turning this on disconnects you from ${this.device.active_connection.id}, because this computer can only do one of the two at a time. To share an internet connection, use a network cable.`);
        else if (!active)
            this.note('Other devices can connect to this computer and use its internet connection.');
        const connection = active?.connection ?? client.get_connections().find(isHotspot);
        const ssid = connection?.get_setting_wireless().get_ssid();
        this.note(`Name: ${ssid ? NM.utils_ssid_to_utf8(ssid.get_data()) : GLib.get_host_name()}`);
        if (!connection) {
            this.note('A password is made when you turn it on, and shown here.');
            return;
        }
        const password = section.addAction('Show the password', () => {});
        // Shown in place, so the page has to stay open.
        password.activate = () => connection.get_secrets_async('802-11-wireless-security', this._cancellable, (_c, result) => {
            try {
                const psk = connection.get_secrets_finish(result).deepUnpack()['802-11-wireless-security']?.psk?.deepUnpack();
                password.label.text = psk ? `Password: ${psk}` : 'It has no password';
                if (psk)
                    password.activate = () => St.Clipboard.get_default().set_text(St.ClipboardType.CLIPBOARD, psk);
            } catch (e) {
                if (!this._cancellable.is_cancelled())
                    password.label.text = 'The password could not be read';
            }
        });
    }

    destroy() {
        this._cancellable.cancel();
        this.client?.disconnectObject(this.item);
        super.destroy();
    }
}

export const createExtraTiles = host => [Hotspot, Project, Cast, Accessibility].map(Tile => new Tile(host));
