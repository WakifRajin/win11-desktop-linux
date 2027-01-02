// Puts the GNOME top bar and dash away while the taskbar is on, lends their
// indicators to the taskbar, and puts every piece back afterwards.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';

import {readVolumeKeysAgain} from './borrow.js';
import {attempt, isPressOutside, NAMED, NOT_BLURRED, onPressOutside, riseBehind, scaleFactor, slideIn} from './flyout.js';
import {QuickPanel} from './quickPanel.js';
import {VERTICAL} from './versions.js';

// These stay in the hidden top bar: Task view and the app icons replace them.
const LEFT_BEHIND = ['activities', 'appMenu'];

const blurMyShell = () => Main.extensionManager.lookup('blur-my-shell@aunetx')?.stateObj?._popup;

// A notification that was closed is still in GNOME's list, without its notification, until it has faded out.
const goingAway = () => !!Main.panel.statusArea.dateMenu?._messageList?._notificationSection?._messages?.some(m => m.notification === null);

export class Takeover {
    constructor(host) {
        this._host = host;
        this._injections = new InjectionManager();
        this._boxes = [Main.panel._leftBox, Main.panel._centerBox, Main.panel._rightBox];
        // The original place of every icon, to put them back. An icon can be
        // destroyed at any time, even before it was adopted, and putting a
        // destroyed one back crashes GNOME Shell: _watch() drops it from here.
        this._order = new Map(this._boxes.map(box => [box, box.get_children()]));
        this._watched = new Set();
        this._order.forEach(order => order.forEach(c => this._watch(c)));
        this._adopted = new Map();
        this._syncId = 0;

        try {
            this._begin();
        } catch (e) {
            attempt(() => this.destroy());
            throw e;
        }
    }

    _begin() {
        this._hidePanel();
        this._hideDash();
        // Windows has nothing in the top left corner. Ubuntu has this off, but not everyone does.
        const {borrowed} = this._host;
        borrowed.set('org.gnome.desktop.interface', 'enable-hot-corners', new GLib.Variant('b', false));
        // GNOME by itself puts nothing but a cross on windows. Ubuntu's have all three buttons, and stay as they are.
        const preferences = 'org.gnome.desktop.wm.preferences';
        const buttons = new Gio.Settings({schema_id: preferences}).get_string('button-layout');
        if (!/minimize/.test(buttons) || !/maximize/.test(buttons))
            borrowed.set(preferences, 'button-layout', new GLib.Variant('s', 'appmenu:minimize,maximize,close'));
        // Nor has it a key that shows the desktop.
        const keys = 'org.gnome.desktop.wm.keybindings', now = new Gio.Settings({schema_id: keys}).get_strv('show-desktop');
        if (!now.some(k => /^<Super>d$/i.test(k)))
            borrowed.set(keys, 'show-desktop', new GLib.Variant('as', [...now, '<Super>d']));
        this._quietVolumeKeys();
        this._setUpBanners();

        // Moving the pointer along the bar must not flip between open menus.
        this._injections.overrideMethod(Main.panel.menuManager, '_changeMenu', () => function () {});
        this._endPresses = onPressOutside(Main.panel.menuManager, (menu, event) => this._host.forwardPress(menu, event));

        this._boxes.forEach(box => box.connectObject('child-added', (_b, child) => {
            const order = this._order.get(box);
            if (!order.includes(child)) {
                for (const other of this._order.values()) {
                    if (other.includes(child))
                        other.splice(other.indexOf(child), 1);
                }
                order.splice(Math.min(box.get_children().indexOf(child), order.length), 0, child);
                this._watch(child);
            }
            this._queueSync();
        }, this));
        this.sync();
    }

    // -- top bar and dash ---------------------------------------------------

    _hidePanel() {
        const {panelBox} = Main.layoutManager;
        // Untracked, or leaving a fullscreen window would bring it back.
        Main.layoutManager._untrackActor(panelBox);
        panelBox.hide();
        panelBox.connectObject('notify::visible', () => {
            if (panelBox.visible)
                panelBox.hide();
        }, this);
        Main.layoutManager._destroyPanelBarrier();
    }

    _showPanel() {
        const {panelBox} = Main.layoutManager;
        panelBox.disconnectObject(this);
        panelBox.show();
        if (Main.layoutManager._findActor(panelBox) === -1)
            Main.layoutManager._trackActor(panelBox, {affectsStruts: true, trackFullscreen: true});
        Main.layoutManager._updateBoxes();
        Main.layoutManager._updatePanelBarrier();
    }

    // GNOME makes a sound at every press of the volume keys, Windows only when its slider is let go. GNOME has a second set
    // of the same shortcuts, without the sound.
    _quietVolumeKeys() {
        const id = 'org.gnome.settings-daemon.plugins.media-keys';
        const schema = Gio.SettingsSchemaSource.get_default().lookup(id, true);
        let changed = false;
        for (const what of ['up', 'down', 'mute']) {
            const loud = `volume-${what}-static`, quiet = `volume-${what}-quiet-static`;
            if (!schema?.has_key(loud) || !schema.has_key(quiet))
                continue;
            const settings = new Gio.Settings({schema_id: id}), keys = settings.get_strv(loud).filter(k => k);
            if (!keys.length)
                continue;
            this._host.borrowed.set(id, loud, new GLib.Variant('as', []));
            this._host.borrowed.set(id, quiet, new GLib.Variant('as', [...new Set([...settings.get_strv(quiet).filter(k => k), ...keys])]));
            changed = true;
        }
        if (changed)
            readVolumeKeysAgain();
    }

    _hideDash() {
        const {dash} = Main.overview;
        dash.hide();
        dash.set_height(0);
        dash.connectObject('notify::visible', () => {
            if (dash.visible)
                dash.hide();
        }, this);
    }

    _showDash() {
        const {dash} = Main.overview;
        dash.disconnectObject(this);
        dash.set_height(-1);
        dash.show();
    }

    // -- notifications ------------------------------------------------------

    _setUpBanners() {
        const tray = Main.messageTray;
        this._bannerState = [tray.bannerAlignment, tray._bannerBin.y_align];
        const apply = () => {
            const corner = this._host.settings.get_boolean('banners-bottom-right');
            tray.bannerAlignment = corner ? Clutter.ActorAlign.END : this._bannerState[0];
            tray._bannerBin.y_align = corner ? Clutter.ActorAlign.END : Clutter.ActorAlign.START;
            // Follows the hidden top bar otherwise, and would cover the taskbar.
            tray.get_constraints().forEach(c => {
                if ('work_area' in c)
                    c.work_area = true;
            });
        };
        this._host.settings.connectObject('changed::banners-bottom-right', apply, this);
        Main.sessionMode.connectObject('updated', apply, this);
        this._host.theme.track(tray._bannerBin);
        tray._bannerBin.add_style_class_name('win11-banners');
        // They come in from the edge of the display.
        tray._bannerBin.connectObject('child-added', (bin, banner) =>
            this._host.acrylic?.behind(banner, {away: () => bin.y}), this);
        apply();
    }

    _restoreBanners() {
        const tray = Main.messageTray;
        this._host.settings.disconnectObject(this);
        Main.sessionMode.disconnectObject(this);
        this._host.theme.untrack(tray._bannerBin);
        tray._bannerBin.disconnectObject(this);
        tray._bannerBin.remove_style_class_name('win11-banners');
        [tray.bannerAlignment, tray._bannerBin.y_align] = this._bannerState;
        tray.bannerBlocked = false;
    }

    // -- indicators ---------------------------------------------------------

    _queueSync() {
        if (this._syncId)
            return;
        this._syncId = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE - 50, () => {
            this._syncId = 0;
            this.sync();
            return GLib.SOURCE_REMOVE;
        });
    }

    sync() {
        for (const box of this._boxes) {
            for (const container of box.get_children()) {
                const role = this._roleOf(container);
                if (role === null || LEFT_BEHIND.includes(role))
                    continue;
                this._adopt(role, container);
            }
        }
        this._host.tray.queueLayout();
    }

    _roleOf(container) {
        const {statusArea} = Main.panel;
        return Object.keys(statusArea).find(r => statusArea[r]?.container === container) ?? null;
    }

    _adopt(role, container) {
        const indicator = Main.panel.statusArea[role];
        if (!this._adopted.has(container)) {
            this._adopted.set(container, {role, indicator});
            this._watch(container);
            indicator.connectObject(
                'notify::visible', () => this._host.tray.queueLayout(),
                'menu-set', () => this._adoptMenu(indicator),
                this);
            this._adoptMenu(indicator);
        }
        container.get_parent()?.remove_child(container);
        this._host.tray.place(role, indicator, container);
    }

    _watch(container) {
        if (this._watched.has(container))
            return;
        this._watched.add(container);
        container.connectObject('destroy', () => this._forget(container), this);
    }

    _forget(container) {
        this._watched.delete(container);
        for (const order of this._order.values()) {
            if (order.includes(container))
                order.splice(order.indexOf(container), 1);
        }
        const entry = this._adopted.get(container);
        this._adopted.delete(container);
        if (entry)
            this._host.tray.remove(entry.role, container);
    }

    _adoptMenu(indicator) {
        const {menu} = indicator;
        if (!menu?.actor || menu._win11)
            return;
        menu._win11 = true;
        const {actor} = menu;
        // Made to drop down from the top; here they always go up.
        const pointer = menu._boxPointer;
        if (pointer) {
            menu._win11Side = pointer._userArrowSide;
            pointer._userArrowSide = St.Side.BOTTOM;
        }
        if (menu instanceof PopupMenu.PopupMenu) {
            menu.box.connectObject('notify::height', () => this._fit(menu), this);
            menu.connectObject('menu-closed', () => this._unfit(menu), this);
        }
        this._host.theme.track(actor);
        actor.add_style_class_name('win11-native');
        [actor, menu.box].forEach(a => a?.add_style_class_name(NOT_BLURRED));
        // It may have been there first, and looks at the mark only once.
        attempt(() => menu.box && blurMyShell()?.destroy_blur?.(menu.box));
        // GNOME keeps a picture of a whole menu, in which the glass leaves specks along its edges.
        const pictured = pointer ?? actor;
        menu._win11Redirect = pictured.offscreen_redirect;
        pictured.set_offscreen_redirect(Clutter.OffscreenRedirect.AUTOMATIC_FOR_OPACITY);
        const inside = [menu.box, menu._boxPointer?.bin.get_child()].find(a => a?.has_style_class_name('popup-menu-content'));
        // The calendar is two panels, which have their own.
        if (inside && indicator !== Main.panel.statusArea.dateMenu)
            this._host.acrylic?.behind(inside);
        if (indicator === Main.panel.statusArea.quickSettings && menu._grid)
            attempt(() => (menu._win11Quick = new QuickPanel(this._host, indicator)));
        actor.connectObject('captured-event', (_a, event) => {
            if (isPressOutside(actor, event))
                this._host.forwardPress(menu, event);
            return Clutter.EVENT_PROPAGATE;
        }, this);
        const arrange = () => {
            // Opened from a keyboard shortcut while tucked away: use the arrow.
            if (!indicator.mapped)
                menu._boxPointer?.setPosition(this._host.tray.anchor, 0.5);
            else if (this._host.tray.isHidden(indicator))
                menu._boxPointer?.setPosition(this._host.tray.above(indicator), 0.5);
            this._fit(menu);
            riseBehind(this._host.currentBar(), menu.actor);
            if (menu.box)
                slideIn(menu.box);
        };
        // Since 51 a menu tells that it is open before it is put in its place.
        if (NAMED) {
            this._injections.overrideMethod(menu, 'open', open => function (...args) {
                const opened = open.apply(this, args);
                if (opened)
                    arrange();
                return opened;
            });
        }
        menu.connectObject('open-state-changed', (_m, open) => {
            if (open && !NAMED)
                arrange();
            Main.messageTray.bannerBlocked = open;
            this._host.tray.onMenuToggled(indicator, open);
        }, this);
    }

    // A menu with no room to open upwards gets a scrollbar.
    _fit(menu) {
        if (!menu.isOpen || menu._win11Scroll || menu.box.get_parent() !== menu._boxPointer?.bin)
            return;
        const pointer = menu._boxPointer;
        if (!pointer._sourceActor)      // being opened for the first time; this is called again at the end
            return;
        const [, top] = pointer._sourceActor.get_transformed_position();
        const area = Main.layoutManager.getWorkAreaForMonitor(Main.layoutManager.findIndexForActor(pointer._sourceActor));
        const room = top - area.y - pointer.getArrowHeight() - 4 * scaleFactor();
        const [least, natural] = menu.box.get_preferred_height(-1);
        if (natural <= room)
            return;
        const limit = `max-height: ${Math.floor(room / scaleFactor())}px;`, calendar = menu === Main.panel.statusArea.dateMenu?.menu;
        // In the calendar the notifications scroll by themselves, and only have to be told how much room there is. Giving it
        // another parent while one of them is going away makes GNOME fail, and that ends the whole session.
        if (calendar && least <= room) {
            menu.box.style = limit;
            menu._win11Limited = true;
            return;
        }
        if (calendar && goingAway())        // called again once it is gone
            return;
        const scroll = menu._win11Scroll = new St.ScrollView({
            hscrollbar_policy: St.PolicyType.NEVER, overlay_scrollbars: true,
            style: limit,
        });
        // Not in the middle of its own layout.
        this._fitId = GLib.idle_add(GLib.PRIORITY_HIGH_IDLE, () => {
            this._fitId = 0;
            if (menu._win11Scroll !== scroll)
                return GLib.SOURCE_REMOVE;
            if (calendar && goingAway()) {
                delete menu._win11Scroll;
                return GLib.SOURCE_REMOVE;
            }
            pointer.bin.child = null;
            // GNOME does not redraw the padding of what scrolls, so the menu goes in a box without any.
            scroll.child = new St.BoxLayout({...VERTICAL, x_expand: true});
            scroll.child.add_child(menu.box);
            pointer.bin.child = scroll;
            // Moving it ended the animation it came with, where that was.
            if (menu.box.translation_y)
                slideIn(menu.box);
            return GLib.SOURCE_REMOVE;
        });
    }

    _unfit(menu) {
        if (menu._win11Limited) {
            delete menu._win11Limited;
            menu.box.style = null;
        }
        const scroll = menu._win11Scroll;
        if (!scroll)
            return;
        delete menu._win11Scroll;
        if (scroll.child && menu.box.get_parent() === scroll.child) {
            scroll.child.remove_child(menu.box);
            menu._boxPointer.bin.child = menu.box;
        }
        scroll.destroy();
    }

    _releaseMenu(menu) {
        if (!menu?._win11)
            return;
        delete menu._win11;
        menu.close();
        this._unfit(menu);
        attempt(() => menu._win11Quick?.destroy());
        delete menu._win11Quick;
        if (menu._boxPointer)
            menu._boxPointer._userArrowSide = menu._win11Side;
        delete menu._win11Side;
        menu.disconnectObject(this);
        menu.box?.disconnectObject(this);       // not every menu has one
        menu.actor.disconnectObject(this);
        menu.actor.remove_style_class_name('win11-native');
        [menu.actor, menu.box].forEach(a => a?.remove_style_class_name(NOT_BLURRED));
        (menu._boxPointer ?? menu.actor).set_offscreen_redirect(menu._win11Redirect);
        delete menu._win11Redirect;
        attempt(() => blurMyShell()?.queue_try_blur?.(menu.actor));
        this._host.theme.untrack(menu.actor);
        if (menu.box) {
            menu.box.remove_all_transitions();
            menu.box.translation_y = 0;
        }
    }

    destroy() {
        if (this._syncId)
            GLib.source_remove(this._syncId);
        this._syncId = 0;
        if (this._fitId)
            GLib.source_remove(this._fitId);
        this._fitId = 0;
        this._boxes.forEach(box => box.disconnectObject(this));

        for (const [container, {indicator}] of this._adopted) {
            attempt(() => {
                indicator.disconnectObject(this);
                this._releaseMenu(indicator.menu);
            });
            container.get_parent()?.remove_child(container);
        }
        for (const box of this._boxes) {
            [...this._order.get(box)].forEach((container, i) => {
                if (!this._watched.has(container))
                    return;
                if (container.get_parent() === box)
                    box.set_child_at_index(container, Math.min(i, box.get_n_children() - 1));
                else if (!container.get_parent())
                    box.insert_child_at_index(container, Math.min(i, box.get_n_children()));
            });
        }
        this._watched.forEach(container => container.disconnectObject(this));
        this._watched.clear();
        this._order.clear();
        this._adopted.clear();

        attempt(() => this._injections.clear());
        attempt(() => this._endPresses?.());
        attempt(() => this._bannerState && this._restoreBanners());
        attempt(() => this._showDash());
        this._showPanel();
    }
}

// The Super key opens Start instead of the overview.
export class SuperKey {
    constructor(callback) {
        this._blocked = GObject.signal_handler_find(global.display, {signalId: 'overlay-key'});
        if (this._blocked)
            GObject.signal_handler_block(global.display, this._blocked);
        this._id = global.display.connect('overlay-key', callback);
    }

    destroy() {
        global.display.disconnect(this._id);
        if (this._blocked)
            GObject.signal_handler_unblock(global.display, this._blocked);
    }
}
