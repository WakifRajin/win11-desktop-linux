// GNOME's list of Wi-Fi networks as in Windows 11: the connected one on top with its state and Disconnect, and a click on
// another one opens it up, with Connect inside. The rows, the order and the connecting itself stay GNOME's.
import Clutter from 'gi://Clutter';
import NM from 'gi://NM';
import Pango from 'gi://Pango';
import St from 'gi://St';

import {attempt} from './flyout.js';
import {openApp} from './menus.js';
import {VERTICAL} from './versions.js';

import {ensureActorVisibleInScrollView} from 'resource:///org/gnome/shell/misc/animationUtils.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const {ActiveConnectionState: State, DeviceState} = NM;

export class WifiList {
    constructor(host, toggle) {
        this._host = host;
        this._toggle = toggle;
        this._rows = new Map();         // row: {network, draw, undo}
        this._watched = new Set();
        this._devices = new Set();
        this._sorters = new Map();      // GNOME's list of a device: its own order
        this.opened = null;             // the network that is opened up
        this._watch(toggle.menu.box);
        toggle.menu.connectObject('open-state-changed', () => this.open(null), this);
    }

    _watch(actor) {
        if (this._watched.has(actor))
            return;
        this._watched.add(actor);
        actor.connectObject('child-added', (_a, child) => this._look(child),
            'destroy', () => this._watched.delete(actor), this);
        actor.get_children().forEach(child => this._look(child));
    }

    _look(actor) {
        if (actor.has_style_class_name?.('nm-network-item')) {
            if (!this._rows.has(actor))
                attempt(() => this._dress(actor));
        } else if (!(actor instanceof St.Icon || actor instanceof St.Label)) {
            this._watch(actor);
        }
    }

    open(network) {
        this.opened = network;
        this.draw();
        const scroll = this._toggle.menu._win11Page, row = [...this._rows.keys()].find(r => r.network === network);
        if (!network || !row?.mapped || !scroll?.mapped)
            return;
        row.get_allocation_box();       // lays it out at its new height
        ensureActorVisibleInScrollView(scroll, row);
    }

    draw() {
        this._rows.forEach(row => row.draw());
    }

    _watchDevice(device) {
        if (this._devices.has(device))
            return;
        this._devices.add(device);
        const draw = () => this.draw();
        device.connectObject('notify::active-connection', draw, 'notify::available-connections', draw,
            'state-changed', (_d, state) => {
                if (state === DeviceState.FAILED)
                    this._failed = this._tried;
                if (state === DeviceState.FAILED || state === DeviceState.ACTIVATED)
                    this._tried = null;
                this.draw();
            }, this);
        device.client.connectObject('notify::connectivity', draw, 'notify::primary-connection', draw, this);
        // Windows has the connected one first, GNOME the ones it knows.
        const list = this._toggle._items?.get(device), sorter = list?._itemSorter;
        if (!sorter?._sortFunc || !list._resortItem)
            return;
        const before = sorter._sortFunc;
        const sort = by => {
            sorter._sortFunc = by;
            [...sorter].forEach(item => list._resortItem(item));
        };
        this._sorters.set(list, () => sort(before));
        list.connectObject('destroy', () => this._sorters.delete(list), this);
        sort((a, b) => b.network.is_active - a.network.is_active || before(a, b));
    }

    // What Windows writes below the name.
    _state(network, device) {
        const secured = network.secure ? 'secured' : 'open';
        const active = network.is_active ? device.active_connection : null;
        if (active?.state === State.ACTIVATED) {
            const {client} = device, online = client.primary_connection !== active || client.connectivity === NM.ConnectivityState.FULL;
            return `${online ? 'Connected' : 'No internet'}, ${secured}`;
        }
        if (active && active.state === State.DEACTIVATING)
            return 'Disconnecting';
        if (active || this._tried === network)
            return 'Connecting';
        return this._failed === network ? 'Can\'t connect to this network' : network.secure ? 'Secured' : 'Open';
    }

    _dress(row) {
        const {network, _label: label, _selectedIcon: tick, _signalIcon: signal} = row, device = network?._device;
        if (!label || !device?.client || label.get_parent() !== row)
            return;
        const {CENTER, END} = Clutter.ActorAlign;
        const button = (text, clicked, params = {}) => {
            const b = new St.Button({style_class: 'win11-wifi-button', label: text, can_focus: true, ...params});
            b.connect('clicked', clicked);
            return b;
        };
        const column = new St.BoxLayout({...VERTICAL, x_expand: true, style_class: 'win11-wifi-column'});
        const state = new St.Label({style_class: 'win11-wifi-state'});
        const check = new St.Button({style_class: 'win11-wifi-check', can_focus: true, toggle_mode: true, x_align: Clutter.ActorAlign.START});
        const box = new St.Bin({style_class: 'win11-wifi-box', child: new St.Icon({gicon: this._host.icon('check-symbolic'), icon_size: 12}), y_align: CENTER});
        const words = new St.BoxLayout({style_class: 'win11-wifi-words'});
        words.add_child(box);
        words.add_child(new St.Label({text: 'Connect automatically', y_align: CENTER}));
        check.child = words;
        check.accessible_name = 'Connect automatically';
        const saved = () => network._connections?.[0]?.get_setting_connection?.();
        check.connect('clicked', () => {
            const [connection] = network._connections, setting = saved();
            if (!setting)
                return;
            setting.autoconnect = check.checked;
            connection.commit_changes_async(true, null, (_c, result) => {
                try {
                    connection.commit_changes_finish(result);
                } catch (e) {
                    setting.autoconnect = !setting.autoconnect;
                    logError(e, 'win11-taskbar: Wi-Fi');
                }
                this.draw();
            });
        });
        const connect = button('Connect', () => this._connect(row), {style_class: 'win11-wifi-button primary'});
        const leave = button('Disconnect', () => {
            const active = device.active_connection;
            if (active)
                device.client.deactivate_connection_async(active, null, (client, result) => attempt(() => client.deactivate_connection_finish(result)));
        });
        const more = button('', () => {
            Main.panel.closeQuickSettings();
            openApp('gnome-wifi-panel.desktop');
        }, {style_class: 'win11-wifi-button sign', child: new St.Icon({gicon: this._host.icon('info-symbolic'), icon_size: 16}), accessible_name: 'Properties'});
        this._host.tooltips.attach(more, () => 'Properties');
        const buttons = new St.BoxLayout({style_class: 'win11-wifi-buttons', x_align: END, x_expand: true});
        [more, leave, connect].forEach(b => buttons.add_child(b));

        const at = row.get_children().indexOf(label), {ellipsize} = label.clutter_text, {y_align: high} = signal.get_parent();
        row.remove_child(label);
        label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        [label, state, check, buttons].forEach(c => column.add_child(c));
        row.insert_child_at_index(column, at);
        signal.get_parent().y_align = Clutter.ActorAlign.START;
        tick?.get_parent()?.remove_child(tick);
        row.add_style_class_name('win11-wifi');

        const inside = () => [check, more, leave, connect].filter(b => b.mapped && b.can_focus);
        // A click opens it up. What GNOME does at a click is behind Connect.
        row.activate = event => {
            const key = event?.type?.() === Clutter.EventType.KEY_PRESS;
            if (!key && inside().some(b => b.hover))
                return;
            if (!network.is_active)
                this.open(this.opened === network ? null : network);
            if (key)
                (connect.mapped ? connect : inside()[0])?.grab_key_focus();
        };
        // GNOME does not look for more to focus inside a row.
        column.connect('key-press-event', (_c, pressed) => {
            const all = inside(), from = all.indexOf(global.stage.key_focus);
            const by = {
                [Clutter.KEY_Tab]: 1, [Clutter.KEY_Right]: 1, [Clutter.KEY_ISO_Left_Tab]: -1, [Clutter.KEY_Left]: -1,
            }[pressed.get_key_symbol()];
            if (from < 0 || !by || !all[from + by])
                return Clutter.EVENT_PROPAGATE;
            all[from + by].grab_key_focus();
            return Clutter.EVENT_STOP;
        });
        const draw = () => {
            const on = network.is_active, whole = on || this.opened === network;
            const connected = on && device.active_connection?.state === State.ACTIVATED, busy = !connected && (on || this._tried === network);
            state.text = this._state(network, device);
            state.visible = whole || busy;
            buttons.visible = whole;
            more.visible = connected;
            leave.visible = on;
            leave.label = connected ? 'Disconnect' : 'Cancel';
            connect.visible = !on;
            connect.reactive = connect.can_focus = !busy;
            check.visible = whole && !on && !!saved();
            check.checked = !!saved()?.autoconnect;
            row[whole ? 'add_style_class_name' : 'remove_style_class_name']('opened');
        };
        const undo = () => {
            network.disconnectObject(this);
            row.disconnectObject(this);
            this._host.tooltips.detach(more);
            delete row.activate;
            column.remove_child(label);
            label.clutter_text.ellipsize = ellipsize;
            row.insert_child_at_index(label, at);
            column.destroy();
            signal.get_parent().y_align = high;
            if (tick)
                row.add_child(tick);
            row.remove_style_class_name('win11-wifi');
            row.remove_style_class_name('opened');
        };
        this._rows.set(row, {draw, undo});
        network.connectObject('notify::is-active', () => this.draw(), 'notify::secure', draw, this);
        row.connectObject('destroy', () => {
            this._rows.delete(row);
            network.disconnectObject(this);
            this._host.tooltips.detach(more);
            if (tick && !tick.get_parent())
                tick.destroy();
            for (const key of ['opened', '_tried', '_failed']) {
                if (this[key] === network)
                    this[key] = null;
            }
        }, this);
        draw();
        this._watchDevice(device);
    }

    _connect(row) {
        const {network} = row;
        this._failed = null;
        // Something has to be asked first: GNOME does that in a window of its own, for which the menu closes.
        if (network.secure && !network.hasConnections()) {
            Main.panel.closeQuickSettings();
            network.activate();
            return;
        }
        this._tried = network;
        this.draw();
        network.activate();
    }

    destroy() {
        this._toggle.menu.disconnectObject(this);
        this._watched.forEach(actor => actor.disconnectObject(this));
        this._watched.clear();
        this._devices.forEach(device => {
            device.disconnectObject(this);
            device.client?.disconnectObject(this);
        });
        this._sorters.forEach((back, list) => {
            list.disconnectObject(this);
            attempt(back);
        });
        this._rows.forEach(({undo}) => attempt(undo));
        this._rows.clear();
    }
}
