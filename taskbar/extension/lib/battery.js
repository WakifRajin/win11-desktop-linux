// The battery as Windows 11 draws it: lying down, filled to the exact level,
// green with a bolt while plugged in, orange when low or saving, red when nearly empty.
import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import St from 'gi://St';
import UPower from 'gi://UPowerGlib';

import {scaleFactor} from './flyout.js';

const WIDTH = 24, HEIGHT = 16;
const COLOURS = {
    dark: {charging: [0.42, 0.80, 0.37], low: [1, 0.72, 0.30], critical: [1, 0.42, 0.40]},
    light: {charging: [0.06, 0.49, 0.06], low: [0.79, 0.41, 0], critical: [0.77, 0.17, 0.11]},
};

export const BatteryIcon = GObject.registerClass(
class Win11BatteryIcon extends St.DrawingArea {
    // toggle: the shell's battery button, which already follows the battery
    _init(host, toggle, saver) {
        super._init({style_class: 'win11-battery', y_align: Clutter.ActorAlign.CENTER});
        this._host = host;
        this._toggle = toggle;
        this._saver = saver;
        this.level = 0;
        this.plugged = false;
        this.saving = false;
        this.set_size(WIDTH * scaleFactor(), HEIGHT * scaleFactor());
        const theme = St.ThemeContext.get_for_stage(global.stage);
        theme.connectObject('notify::scale-factor', () =>
            this.set_size(WIDTH * scaleFactor(), HEIGHT * scaleFactor()), this);
        toggle.connectObject('notify::title', () => this.sync(), 'notify::gicon', () => this.sync(), this);
        saver?.connectObject('notify::icon-name', () => this.sync(), this);
        this.sync();
    }

    sync() {
        const {Percentage: level, State: state} = this._toggle._proxy ?? {}, {DeviceState} = UPower;
        this.level = Math.clamp((level ?? 0) / 100, 0, 1);
        this.plugged = [DeviceState.CHARGING, DeviceState.FULLY_CHARGED, DeviceState.PENDING_CHARGE].includes(state);
        this.saving = this._saver?.icon_name === 'power-profile-power-saver-symbolic';
        this.queue_repaint();
    }

    get kind() {
        return this.plugged ? 'charging' : this.level <= 0.06 ? 'critical' : this.level <= 0.2 || this.saving ? 'low' : null;
    }

    vfunc_repaint() {
        const cr = this.get_context(), scale = this.get_surface_size()[0] / WIDTH;
        const {red, green, blue} = this.get_theme_node().get_foreground_color();
        const plain = [red / 255, green / 255, blue / 255];
        const fill = COLOURS[this._host.theme.dark ? 'dark' : 'light'][this.kind] ?? plain;
        const box = (x, y, w, h, r) => {
            cr.newSubPath();
            cr.arc(x + w - r, y + r, r, -Math.PI / 2, 0);
            cr.arc(x + w - r, y + h - r, r, 0, Math.PI / 2);
            cr.arc(x + r, y + h - r, r, Math.PI / 2, Math.PI);
            cr.arc(x + r, y + r, r, Math.PI, Math.PI * 1.5);
            cr.closePath();
        };
        cr.scale(scale, scale);
        cr.setSourceRGBA(...plain, 1);
        cr.setLineWidth(1);
        box(1.5, 3.5, 18, 9, 2.5);
        cr.stroke();
        box(20.7, 6.2, 1.5, 3.6, 0.7);
        cr.fill();
        cr.setSourceRGBA(...fill, 1);
        if (this.level > 0) {
            // Clipped, so that a nearly empty one keeps the rounded corners.
            cr.save();
            cr.rectangle(3, 5, Math.max(1.5, 15 * this.level), 6);
            cr.clip();
            box(3, 5, 15, 6, 1.2);
            cr.fill();
            cr.restore();
        }
        if (this.plugged) {
            const bolt = () => {
                [[11.6, 1.6], [6.9, 8.7], [10, 8.7], [9, 14.4], [14.1, 6.9], [10.9, 6.9]]
                    .forEach(([x, y], i) => i ? cr.lineTo(x, y) : cr.moveTo(x, y));
                cr.closePath();
            };
            cr.setOperator(0);      // cut a gap around the bolt
            cr.setLineWidth(2.4);
            bolt();
            cr.stroke();
            cr.setOperator(2);
            cr.setSourceRGBA(...plain, 1);
            bolt();
            cr.fill();
        }
        cr.$dispose();
    }
});
