// Live pictures of windows with rounded corners, and rows of them that fill a
// space evenly, for Snap, Alt+Tab and Task View.
import Clutter from 'gi://Clutter';
import Cogl from 'gi://Cogl';
import GObject from 'gi://GObject';
import Meta from 'gi://Meta';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import {scaleFactor} from './flyout.js';
import {isPicker} from './pickers.js';
import {VERTICAL} from './versions.js';

const CORNERS_DECLARATIONS = `
uniform vec2 size;
uniform float radius;
float corners(vec2 p) {
    vec2 q = abs(p - size * 0.5) - size * 0.5 + radius;
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - radius;
}`;
// The picture is premultiplied, so everything fades together.
const CORNERS_CODE = 'cogl_color_out *= 1.0 - smoothstep(-0.5, 0.5, corners(cogl_tex_coord_in[0].xy * size));';

// Clones have square corners, and St cannot cut them. GNOME 51 has another class for programs of the graphics card, which
// wants the program in another way and calls the numbers it is given by name.
const Effect = Shell.GLSLEffect ?? Clutter.ShaderEffect;

class Win11RoundedCorners extends Effect {
    _init(radius) {
        super._init();
        this._radius = radius;
    }

    _give(name, ...numbers) {
        if (Shell.GLSLEffect)
            this.set_uniform_float((this._places ??= {})[name] ??= this.get_uniform_location(name), numbers.length, numbers);
        else
            this.set_uniform_float(name, numbers.length, numbers);
    }

    vfunc_set_actor(actor) {
        this._actor?.disconnectObject(this);
        super.vfunc_set_actor(actor);
        this._actor = actor;
        actor?.connectObject('notify::size', () => this._sync(), this);
        this._sync();
    }

    _sync() {
        if (!this._actor)
            return;
        this._give('size', Math.max(1, this._actor.width), Math.max(1, this._actor.height));
        this._give('radius', this._radius);
        this.queue_repaint();
    }
}

// Each class knows only its own way, and refuses the other. (Defined, because assigning would ask the class it comes from.)
const {FRAGMENT} = Shell.SnippetHook ?? Cogl.SnippetHook;
const [name, value] = Shell.GLSLEffect ? ['vfunc_build_pipeline', function () {
    this.add_glsl_snippet(FRAGMENT, CORNERS_DECLARATIONS, CORNERS_CODE, false);
}] : ['vfunc_get_static_snippet', () => Cogl.Snippet.new(FRAGMENT, CORNERS_DECLARATIONS, CORNERS_CODE)];
Object.defineProperty(Win11RoundedCorners.prototype, name, {value, writable: true, configurable: true});
export const RoundedCorners = GObject.registerClass(Win11RoundedCorners);

export const appOf = window => Shell.WindowTracker.get_default().get_window_app(window);

export function appIcon(window, size) {
    return appOf(window)?.create_icon_texture(size) ??
        new St.Icon({icon_name: 'application-x-executable', icon_size: size});
}

// The windows someone would pick from, the last used one first. Dialogs stand
// for the window they belong to. workspace: null for those of every desktop
export function usableWindows(workspace) {
    return global.display.get_tab_list(Meta.TabList.NORMAL_ALL, workspace)
        .map(w => w.is_attached_dialog() ? w.get_transient_for() : w)
        .filter((w, i, all) => w && !w.skip_taskbar && !isPicker(w) && all.indexOf(w) === i);
}

// The window without its shadow, in this size. It follows the window's own size.
export const WindowPicture = GObject.registerClass(
class Win11WindowPicture extends Clutter.Actor {
    _init(window, width, height, radius = 6) {
        super._init({clip_to_allocation: true, width, height});
        this.window = window;
        const source = window.get_compositor_private();
        if (source) {
            this._clone = new Clutter.Clone({source});
            this.add_child(this._clone);
            source.connectObject('destroy', () => {
                this._clone?.destroy();
                this._clone = null;
            }, this);
        }
        if (radius)
            this.add_effect(new RoundedCorners(radius * scaleFactor()));
        window.connectObject('size-changed', () => this._sync(), this);
        this.connect('notify::size', () => this._sync());
        this._sync();
    }

    _sync() {
        if (!this._clone)
            return;
        const frame = this.window.get_frame_rect(), buffer = this.window.get_buffer_rect();
        if (!frame.width || !frame.height)
            return;
        const x = this.width / frame.width, y = this.height / frame.height;
        this._clone.set_position((buffer.x - frame.x) * x, (buffer.y - frame.y) * y);
        this._clone.set_size(buffer.width * x, buffer.height * y);
    }
});

// Icon and title over a picture, as in Alt+Tab, Task View and the snap suggestions.
export const WindowCard = GObject.registerClass({
    Signals: {'close-window': {}},
}, class Win11Card extends St.Button {
    _init(host, window, width, height, {close = true} = {}) {
        super._init({style_class: 'win11-card', reactive: true, track_hover: true, can_focus: true,
            button_mask: St.ButtonMask.ONE | St.ButtonMask.TWO | St.ButtonMask.THREE,
            accessible_name: window.title ?? ''});
        this.window = window;
        const box = new St.BoxLayout({...VERTICAL});
        this.child = box;
        const header = new St.BoxLayout({style_class: 'win11-card-header'});
        header.width = width;
        header.add_child(appIcon(window, 16));
        this._title = new St.Label({text: window.title ?? '', x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        this._title.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        header.add_child(this._title);
        if (close && window.can_close()) {
            const button = this._close = new St.Button({style_class: 'win11-window-close', reactive: true, track_hover: true,
                accessible_name: 'Close', y_align: Clutter.ActorAlign.CENTER, opacity: 0,
                child: new St.Icon({gicon: host.icon('close-symbolic'), style_class: 'win11-small-icon'})});
            button.connect('clicked', () => this.emit('close-window'));
            header.add_child(button);
            const sync = () => (button.opacity = this.hover || button.hover ? 255 : 0);
            this.connect('notify::hover', sync);
            button.connect('notify::hover', sync);
        }
        this.header = header;
        box.add_child(header);
        this.picture = new WindowPicture(window, width, height);
        box.add_child(this.picture);
        window.connectObject('notify::title', () => (this._title.text = window.title ?? ''), this);
    }
});

export const HEADER = 34;
export const PADDING = 8;

// Lays window sizes out in centred rows, each as high as fits. Returns the row
// height and a place for every item, all in real pixels.
//   frame: what a card adds around its picture: [width, height]
export function rows(sizes, width, height, {gap, tallest, frame}) {
    const s = scaleFactor();
    const aspect = sizes.map(r => Math.clamp(r.width / Math.max(1, r.height), 0.5, 3.2));
    const attempt = high => {
        const lines = [];
        let line = null;
        aspect.forEach((a, i) => {
            // Never so narrow that no title fits.
            const w = Math.round(Math.max(a * high, 112 * s)) + frame[0];
            if (!line || line.width + gap + w > width) {
                line = {width: -gap, items: []};
                lines.push(line);
            }
            line.width += gap + w;
            line.items.push({i, w});
        });
        return lines;
    };
    const total = (lines, high) => lines.length * (high + frame[1] + gap) - gap;
    let high = tallest, lines = attempt(high);
    const least = 48 * s;
    while (high > least && (total(lines, high) > height || lines.some(l => l.width > width))) {
        high = Math.max(least, Math.floor(high * 0.95));
        lines = attempt(high);
    }
    const places = [];
    const full = {width: Math.max(0, ...lines.map(l => l.width)), height: Math.max(0, total(lines, high))};
    lines.forEach((l, row) => {
        let x = Math.round((full.width - l.width) / 2);
        for (const {i, w} of l.items) {
            places[i] = {x, y: row * (high + frame[1] + gap), width: w - frame[0], height: high, row};
            x += w + gap;
        }
    });
    return {places, height: high, ...{total: full, count: lines.length}};
}

// The item next to this one in a direction, for the arrow keys.
export function neighbour(places, from, key) {
    const at = places[from];
    if (!at)
        return 0;
    const n = places.length;
    if (key === Clutter.KEY_Left || key === Clutter.KEY_Right)
        return (from + (key === Clutter.KEY_Left ? n - 1 : 1)) % n;
    const count = Math.max(...places.map(p => p.row)) + 1;
    const row = (at.row + (key === Clutter.KEY_Up ? count - 1 : 1)) % count;
    const middle = p => p.x + p.width / 2;
    let best = from;
    places.forEach((p, i) => {
        if (p.row === row && (places[best].row !== row || Math.abs(middle(p) - middle(at)) < Math.abs(middle(places[best]) - middle(at))))
            best = i;
    });
    return best;
}
