// GNOME shows the bar for taking screenshots on the main display only. As in Windows it comes up where the pointer is, and
// what is selected at first is on that display too.
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {attempt} from './flyout.js';

export class Snip {
    constructor() {
        this._ui = Main.screenshotUI;
        this._bin = this._ui?._primaryMonitorBin;
        this._constraint = this._bin?.get_constraints().find(c => 'primary' in c && 'index' in c);
        if (this._constraint)
            this._ui.connectObject('notify::visible', () => this._ui.visible && attempt(() => this._bring()), this);
    }

    _bring() {
        const {monitors} = Main.layoutManager, index = global.display.get_current_monitor(), to = monitors[index];
        if (!to)
            return;
        this._constraint.index = index;
        this._ui._windowSelectors?.forEach((selector, i) => (i === index
            ? selector.add_style_pseudo_class('primary-monitor') : selector.remove_style_pseudo_class('primary-monitor')));
        const screen = this._ui._screenSelectors?.[index];
        if (screen)
            screen.checked = true;
        this._select(this._ui._areaSelector, monitors, to);
    }

    // The same part of the other display; a selection that is on this one already stays.
    _select(area, monitors, to) {
        const [x, y, width, height] = area.getGeometry(), cx = x + width / 2, cy = y + height / 2;
        const from = monitors.find(m => cx >= m.x && cx < m.x + m.width && cy >= m.y && cy < m.y + m.height);
        if (!from || from === to)
            return;
        const w = Math.round(width * to.width / from.width), h = Math.round(height * to.height / from.height);
        area._startX = Math.clamp(to.x + Math.round((x - from.x) * to.width / from.width), to.x, Math.max(to.x, to.x + to.width - w));
        area._startY = Math.clamp(to.y + Math.round((y - from.y) * to.height / from.height), to.y, Math.max(to.y, to.y + to.height - h));
        area._lastX = Math.min(area._startX + w, to.x + to.width) - 1;
        area._lastY = Math.min(area._startY + h, to.y + to.height) - 1;
        area._updateSelectionRect();
    }

    destroy() {
        if (!this._constraint)
            return;
        this._ui.disconnectObject(this);
        this._constraint.primary = true;
        this._ui._windowSelectors?.forEach((selector, i) => (i === Main.layoutManager.primaryIndex
            ? selector.add_style_pseudo_class('primary-monitor') : selector.remove_style_pseudo_class('primary-monitor')));
    }
}
