// One bar along the bottom of a display.
import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {AppRow, Preview} from './apps.js';
import {BarButton, StartButton} from './buttons.js';
import {SideClock} from './clock.js';
import {scaleFactor} from './flyout.js';
import {showStartContextMenu, showTaskbarMenu} from './menus.js';

const HEIGHT = 48;

export const Taskbar = GObject.registerClass(
class Win11Taskbar extends St.Widget {
    // tray: only the main display's bar has one
    _init(host, monitor, tray = null) {
        super._init({name: 'win11Taskbar', style_class: 'win11-taskbar', reactive: true,
            accessible_name: 'Taskbar'});
        this.host = host;
        this.monitor = monitor;
        this.tray = tray;
        this.preview = new Preview(this);

        this._center = new St.BoxLayout({style_class: 'win11-center', y_expand: true});
        this._buildCenter();
        this.apps = new AppRow(this);
        this._center.add_child(this.apps);
        this.add_child(this._center);
        if (tray) {
            this.add_child(tray.left);
            this.add_child(tray.actor);
        } else {
            this.clock = new SideClock(host);
            this.add_child(this.clock);
        }

        this.connect('button-release-event', (_a, event) => {
            if (event.get_button() !== Clutter.BUTTON_SECONDARY || global.stage.get_event_actor(event) !== this)
                return Clutter.EVENT_PROPAGATE;
            showTaskbarMenu(host);
            return Clutter.EVENT_STOP;
        });
        this.connect('destroy', () => this.preview.destroy());

        host.theme.trackBar(this);
        Main.layoutManager.addChrome(this, {affectsStruts: true, trackFullscreen: true});
        Main.ctrlAltTabManager.addGroup(this, 'Taskbar', 'shell-focus-top-bar-symbolic');
        this.setMonitor(monitor);
        host.acrylic?.bar(this);
    }

    setMonitor(monitor) {
        this.monitor = monitor;
        const height = HEIGHT * scaleFactor();
        this.set_position(monitor.x, monitor.y + monitor.height - height);
        this.set_size(monitor.width, height);
    }

    // With a bar on every display, each shows all windows, as Windows does.
    get windowMonitor() {
        return -1;
    }

    _buildCenter() {
        const {host} = this;
        this.startButton = new StartButton('Start');
        this.startButton.setIcon(new St.Icon({gicon: host.icon('start', '.svg'), icon_size: 24}));
        this.startButton.connect('clicked', (_b, button) => {
            this.preview.hide();
            if (button === Clutter.BUTTON_SECONDARY)
                showStartContextMenu(host, this.startButton, host.start);
            else
                host.start.toggleFrom(this);
        });
        host.start.connectObject('open-state-changed', (_m, open) => {
            if (open && host.start._bar === this)
                this.startButton.add_style_class_name('active');
            else
                this.startButton.remove_style_class_name('active');
        }, this);
        host.tooltips.attach(this.startButton, () => host.start.isOpen ? '' : 'Start');
        this._center.add_child(this.startButton);

        const search = this.searchButton = new BarButton('Search');
        search.setIcon(new St.Icon({gicon: host.icon('search-symbolic'), icon_size: 22, style_class: 'win11-glyph'}));
        search.connect('clicked', () => host.start.toggleFrom(this, {search: true}));
        host.tooltips.attach(search, 'Search');
        this._center.add_child(search);

        const taskView = this.taskViewButton = new BarButton('Task view');
        const setIcon = () => taskView.setIcon(new St.Icon({
            gicon: host.icon(host.theme.dark ? 'taskview-dark' : 'taskview-light', '.svg'), icon_size: 24}));
        setIcon();
        host.theme.interfaceSettings.connectObject('changed::color-scheme', setIcon, taskView);
        taskView.connect('clicked', () => {
            if (host.settings.get_boolean('task-view') && host.switching)
                host.switching.taskView.toggle();
            else
                Main.overview.toggle();
        });
        taskView.connect('scroll-event', (_a, event) => Main.wm.handleWorkspaceScroll(event));
        Main.overview.connectObject(
            'showing', () => taskView.add_style_class_name('active'),
            'hiding', () => taskView.remove_style_class_name('active'), taskView);
        host.tooltips.attach(taskView, 'Task view');
        this._center.add_child(taskView);

        const sync = () => {
            search.visible = host.settings.get_boolean('show-search');
            taskView.visible = host.settings.get_boolean('show-task-view');
            this.startButton.setCorner(host.settings.get_string('alignment') === 'left');
            this.queue_relayout();
        };
        host.settings.connectObject('changed::show-search', sync, 'changed::show-task-view', sync,
            'changed::alignment', sync, this);
        sync();
    }

    // Icons centred on the display unless the ends leave no room for that.
    vfunc_allocate(box) {
        this.set_allocation(box);
        const width = box.get_width(), height = box.get_height();
        const s = scaleFactor();
        const rtl = this.get_text_direction() === Clutter.TextDirection.RTL;
        const natural = actor => actor ? actor.get_preferred_width(height)[1] : 0;
        const put = (actor, x, w) => {
            if (!actor)
                return;
            const child = new Clutter.ActorBox();
            child.set_origin(Math.round(rtl ? width - x - w : x), 0);
            child.set_size(Math.round(w), height);
            actor.allocate(child);
        };
        const left = natural(this.tray?.left), right = natural(this.tray?.actor ?? this.clock);
        // Aligned left, Start has the very corner, and what else is at the left moves over to the tray.
        const atLeft = this.host.settings.get_string('alignment') === 'left';
        const from = atLeft ? 0 : left + 4 * s, to = width - right - (atLeft ? left : 0) - 4 * s;
        const center = Math.max(0, Math.min(natural(this._center), to - from));
        const wanted = atLeft ? from : (width - center) / 2;
        put(this.tray?.left, atLeft ? width - right - left : 0, left);
        put(this._center, Math.max(from, Math.min(wanted, to - center)), center);
        put(this.tray?.actor ?? this.clock, width - right, right);
    }

    vfunc_key_press_event(event) {
        if (event.get_key_symbol() === Clutter.KEY_Escape) {
            global.display.focus_default_window(event.get_time());
            return Clutter.EVENT_STOP;
        }
        return super.vfunc_key_press_event(event);
    }

    // The tray outlives the bar when displays change.
    releaseTray() {
        if (this.tray) {
            this.remove_child(this.tray.left);
            this.remove_child(this.tray.actor);
        }
        this.tray = null;
    }
});
