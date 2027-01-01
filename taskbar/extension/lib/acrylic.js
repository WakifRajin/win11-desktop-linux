// Acrylic: the frosted glass of Windows. A menu takes a small picture of the screen as it opens, blurs it and tints
// it, and has it for its background until it closes. So nothing is left to do while it is open, and nothing of it can
// lag or flicker. The taskbar has the wallpaper behind it, and gets a new picture only when that changes.
// Whatever goes wrong, a menu keeps the solid background it has in the style sheet.
import Clutter from 'gi://Clutter';
import Cogl from 'gi://Cogl';
import GdkPixbuf from 'gi://GdkPixbuf';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Mtk from 'gi://Mtk';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {scaleFactor} from './flyout.js';
import {withPicture} from './theme.js';
import {backend, Color, stagePicture} from './versions.js';

const SMALL = 4;                // the picture has a 4th of the size of the screen
const BLUR = 30;                // pixels
const SLOW = 60, OFTEN = 4;     // ms: a computer that takes longer than this so many times in a row goes without
const AROUND = 26;              // room for the shadow, on every side
// tint: colour, how much of it, how bright it is altogether, and how much of the brightness behind is evened out
const LOOKS = {
    dark: {tint: [0.172, 0.172, 0.172], much: 0.42, light: 0.165, even: 0.90},
    light: {tint: [0.976, 0.976, 0.976], much: 0.45, light: 0.945, even: 0.90},
    darkBar: {tint: [0.125, 0.125, 0.125], much: 0.35, light: 0.13, even: 0.86},
    lightBar: {tint: [0.933, 0.945, 0.965], much: 0.40, light: 0.93, even: 0.86},
};

const BLUR_CODE = `
vec4 sum = vec4(0.0); float all = 0.0;
for (int i = -9; i <= 9; i++) {
    float x = float(i) * 2.0, w = exp(-x * x / (2.0 * sigma * sigma));
    sum += w * texture2D(cogl_sampler, clamp(cogl_tex_coord.st + x * vec2(step_x, step_y), 0.0, 1.0)); all += w;
}
cogl_texel = vec4(sum.rgb / all, 1.0);`;

// Colours stay, brightness is evened out, as Windows does it: so texts can be read over anything. Around it is the
// shadow, because the one of the style sheet would lie on top of the glass.
const GLASS_CODE = `
vec2 at = (cogl_tex_coord0_in.st - vec2(left, top_)) / vec2(wide, high) * vec2(width, height);
vec3 c = cogl_color_out.rgb;
float bright = dot(c, vec3(0.299, 0.587, 0.114));
vec3 hue = c - vec3(bright);
float most = max(max(abs(hue.r), abs(hue.g)), max(abs(hue.b), 0.001));
hue *= min(1.35, 0.13 / most);
c = vec3(bright) + hue + (light - bright) * even;
c = mix(c, vec3(tint_r, tint_g, tint_b), much);
c += (fract(sin(dot(floor(at), vec2(12.9898, 78.233))) * 43758.5453) - 0.5) * 0.014;
vec2 half_ = vec2(width, height) / 2.0;
vec2 far = abs(at - half_) - half_ + radius;
float out_ = length(max(far, 0.0)) + min(max(far.x, far.y), 0.0) - radius;
float inside = radius > 0.0 ? clamp(0.5 - out_, 0.0, 1.0) : 1.0;
vec2 below = abs(at - half_ - vec2(0.0, 6.0 * unit)) - half_ + radius;
float away = (length(max(below, 0.0)) + min(max(below.x, below.y), 0.0) - radius) / (18.0 * unit);
float shade = radius > 0.0 ? 0.26 * pow(clamp(0.5 - away * 0.5, 0.0, 1.0), 2.0) * 1.6 : 0.0;
cogl_color_out = vec4(clamp(c, 0.0, 1.0) * inside, inside + shade * (1.0 - inside));`;

// The glass, with its shadow reaching out of the widget.
const Glass = GObject.registerClass({Implements: [Clutter.Content]}, class Win11Glass extends GObject.Object {
    _init(texture, around) {
        super._init();
        this._texture = texture;
        this._around = around;
    }

    vfunc_get_preferred_size() {
        return [false, 0, 0];
    }

    vfunc_paint_content(actor, node, _context) {
        const o = actor.get_paint_opacity(), n = this._around, {width, height} = actor;
        const picture = Clutter.TextureNode.new(this._texture, new Color({red: o, green: o, blue: o, alpha: o}),
            Clutter.ScalingFilter.LINEAR, Clutter.ScalingFilter.LINEAR);
        picture.add_rectangle(new Clutter.ActorBox({x1: -n, y1: -n, x2: width + n, y2: height + n}));
        node.add_child(picture);
    }
});

// On its way out: menus, panels and windows all go by fading.
const isLeaving = actor => actor.get_transition('opacity')?.get_interval()?.peek_final_value() === 0;

export class Acrylic {
    constructor(theme, settings) {
        this._theme = theme;
        this._settings = settings;
        this._glass = new Map();        // widget: {behind, radius}
        this._bars = new Set();
        this._slow = 0;
        settings.connectObject('changed::transparency', () => {
            this._tired = false;        // switched on by hand, it gets another chance
            this._slow = 0;
            this._refresh();
        }, this);
        St.Settings.get().connectObject('notify::high-contrast', () => this._refresh(), this);
        theme.connectChanged(() => this._refresh());
        this._refresh();
    }

    get on() {
        return !this._broken && !this._tired && this._settings.get_boolean('transparency') && !St.Settings.get().high_contrast;
    }

    _try(step) {
        try {
            return step();
        } catch (e) {
            this._broken = true;        // no use in failing at every menu
            logError(e, 'win11-taskbar: no acrylic');
            [...this._glass.keys(), ...this._bars].forEach(widget => {
                this._clear(widget);
                this._mark(widget);
            });
            this._theme.repaint();
            this.onChanged?.();
            return null;
        }
    }

    // -- menus --------------------------------------------------------------------------

    // Acrylic for a widget whenever it shows up.
    // away: how much lower it is now than it will be in the end.
    // within: what has to go for a look at what is behind it, if it is not only the widget itself.
    behind(widget, {radius = 8, within = widget, shadow = true, away = () => 0} = {}) {
        if (this._glass.has(widget))
            return;
        this._glass.set(widget, {radius, within, shadow, away, behind: null});
        this._mark(widget);
        widget.connectObject('destroy', () => this._forget(widget),
            'notify::mapped', () => widget.mapped ? this._appear(widget) : this._vanish(widget),
            'notify::size', () => this._queue(widget), this);
        if (widget.mapped)
            this._appear(widget);
    }

    release(widget) {
        if (!this._glass.has(widget))
            return;
        this._clear(widget);
        this._glass.delete(widget);
        widget.disconnectObject(this);
        widget.remove_style_class_name('acrylic');
    }

    // It is somewhere else than when it appeared.
    moved(widget) {
        this._queue(widget);
    }

    // Without it the style sheet gives a solid background. Not at every opening: all inside would get its style anew.
    _mark(widget) {
        if (this.on)
            widget.add_style_class_name('acrylic');
        else
            widget.remove_style_class_name('acrylic');
    }

    _forget(widget) {
        const glass = this._glass.get(widget);
        if (glass?.later)
            global.compositor.get_laters().remove(glass.later);
        this._glass.delete(widget);
        this._gone(widget);
    }

    _clear(widget) {
        const glass = this._glass.get(widget);
        if (glass) {
            glass.behind = glass.place = glass.seen = null;
            if (glass.later)
                global.compositor.get_laters().remove(glass.later);
            glass.later = 0;
        }
        widget.content = null;
    }

    _vanish(widget) {
        this._clear(widget);
        this._gone(widget);
    }

    // What is still open and had this one in its picture needs another.
    _gone(widget) {
        for (const [other, glass] of this._glass) {
            if (glass.seen?.delete(widget) && glass.shadow && other.mapped && !this._outermost(other, isLeaving)) {
                glass.behind = glass.place = null;
                glass.wait = 2;     // frames, for extensions that blur too: they still have the old picture in the next one
                this._queue(other);
            }
        }
    }

    // Many are made visible and hidden again at once, so it waits for the next picture of the screen. The first one of a
    // menu hardly shows yet, as they fade in.
    _appear(widget) {
        if (this.on)
            this._queue(widget);
    }

    _queue(widget) {
        const glass = this._glass.get(widget);
        if (!glass || glass.later || !widget.mapped || !this.on)
            return;
        glass.later = global.compositor.get_laters().add(3 /* BEFORE_REDRAW */, () => {
            if (glass.wait > 0 && widget.mapped) {
                glass.wait--;
                global.stage.queue_redraw();
                return GLib.SOURCE_CONTINUE;
            }
            glass.wait = 0;
            glass.later = 0;
            if (!widget.mapped || !this.on)
                return GLib.SOURCE_REMOVE;
            const fresh = !glass.behind;
            const began = GLib.get_monotonic_time();
            this._try(() => {
                glass.behind ??= this._beside(glass) ?? this._screen(glass, widget, glass.screens ??= []);
                this._put(widget, glass);
            });
            if (fresh)
                this._slow = GLib.get_monotonic_time() - began > SLOW * 1000 ? this._slow + 1 : 0;
            if (this._slow >= OFTEN && !this._tired) {
                this._tired = true;
                console.log('win11-taskbar: acrylic takes too long here, so it is off until the next login');
                this._refresh();
                return GLib.SOURCE_REMOVE;
            }
            if (fresh)
                this._queue(widget);        // it may only now have got its place
            return GLib.SOURCE_REMOVE;
        });
    }

    // The outermost of this actor and all it is in that is so.
    _outermost(actor, is) {
        let found = null;
        for (let a = actor; a && a !== Main.uiGroup; a = a.get_parent()) {
            if (is(a))
                found = a;
        }
        return found;
    }

    // What has no place in a picture that will be looked at for long: what is just leaving, and small tips.
    _passing() {
        const all = [...Main.uiGroup.get_children(), ...global.get_window_actors(), Main.messageTray._bannerBin]
            .filter(a => a?.visible && (isLeaving(a) || a.has_style_class_name?.('win11-tooltip')));
        return new Set([...all, ...[...this._glass.keys()].filter(w => w.mapped).map(w => this._outermost(w, isLeaving)).filter(Boolean)]);
    }

    // Two panels of one menu have the same behind them.
    _beside(glass) {
        const other = [...this._glass.values()].find(g => g !== glass && g.within === glass.within && g.behind);
        if (other)
            glass.seen = new Set(other.seen);
        return other?.behind;
    }

    // The screen without this widget. Clipped to nothing: setting its opacity would end the animation it appears with.
    _screen(glass, widget, again) {
        const {width, height} = global.stage, passing = this._passing();
        glass.seen = new Set([...this._glass.keys()].filter(w => w !== widget && w.mapped && ![...passing].some(a => a.contains(w))));
        const clips = [...passing.add(glass.within)].map(a => [a, a.has_clip ? a.get_clip() : null]);
        clips.forEach(([a]) => a.set_clip(0, 0, 0, 0));
        try {
            const all = new Mtk.Rectangle({x: 0, y: 0, width, height});
            const picture = stagePicture(all, 1 / SMALL, Clutter.PaintFlag.NO_CURSORS).get_texture();
            return {texture: this._blurred(picture, again), x: 0, y: 0, width, height};
        } finally {
            clips.forEach(([a, clip]) => clip ? a.set_clip(...clip) : a.remove_clip());
        }
    }

    // Where it will be once it stopped moving.
    _put(widget, glass) {
        const {width, height} = widget;
        if (width < 2 || height < 2)
            return;
        let [x, y] = widget.get_transformed_position();
        for (let a = widget; a; a = a.get_parent()) {
            x -= a.translation_x;
            y -= a.translation_y;
        }
        y -= glass.away();
        if (![x, y].every(Number.isFinite))
            return;
        const place = [x, y, width, height].join();
        if (glass.place === place)
            return;
        glass.place = place;
        glass.cut = this._cut(glass.behind, {x, y, width, height}, this._look(widget.has_style_class_name('win11-start')),
            glass.radius * scaleFactor(), glass.shadow, glass.cut);
        widget.set_content(new Glass(glass.cut, glass.shadow ? AROUND * scaleFactor() : 0));
    }

    // -- the taskbar --------------------------------------------------------------------

    bar(bar) {
        this._bars.add(bar);
        bar.connectObject('destroy', () => this._bars.delete(bar), 'notify::size', () => this._paintBar(bar), this);
        this._paintBar(bar);
    }

    _paintBar(bar) {
        if (!this.on || !this._wallpaper) {
            this._clear(bar);
            bar.remove_style_class_name('acrylic');
            this._theme.repaint(bar);
            return;
        }
        this._try(() => {
            const {monitor} = bar, {texture, width: w, height: h} = this._wallpaper;
            // As large as it takes to fill the display, and centred.
            const f = Math.max(monitor.width / w, monitor.height / h);
            const behind = {texture, width: w * f, height: h * f, x: (monitor.width - w * f) / 2, y: (monitor.height - h * f) / 2};
            const at = {x: 0, y: monitor.height - bar.height, width: bar.width, height: bar.height};
            bar.set_content(new Glass(this._cut(behind, at, this._look(true, true), 0), 0));
            bar.add_style_class_name('acrylic');
            this._theme.repaint(bar);
        });
    }

    _refresh() {
        const file = this.on ? this._theme.wallpaper : null;
        this._cancellable?.cancel();
        this.onChanged?.();
        this._glass.forEach((_g, widget) => {
            this._clear(widget);
            this._mark(widget);
            this._queue(widget);
        });
        this._wallpaper = file && file.uri === this._wallpaper?.uri ? this._wallpaper : null;
        this._bars.forEach(bar => this._paintBar(bar));
        if (!file || this._wallpaper)
            return;
        const cancellable = this._cancellable = new Gio.Cancellable();
        const give = (source, result, finish) => {
            try {
                return finish(result);
            } catch {
                return null;        // no picture, or another one by now
            }
        };
        withPicture(file.uri, cancellable, from => from.read_async(GLib.PRIORITY_LOW, cancellable, (_f, r) => {
            const stream = give(from, r, x => from.read_finish(x));
            if (!stream)
                return;
            GdkPixbuf.Pixbuf.new_from_stream_at_scale_async(stream, 480, -1, true, cancellable, (_s, r2) => {
                const pixbuf = give(null, r2, x => GdkPixbuf.Pixbuf.new_from_stream_finish(x));
                if (!pixbuf || cancellable.is_cancelled())
                    return;
                this._try(() => {
                    const [width, height] = [pixbuf.get_width(), pixbuf.get_height()];
                    const picture = Cogl.Texture2D.new_from_data(this._context(), width, height,
                        pixbuf.get_has_alpha() ? Cogl.PixelFormat.RGBA_8888 : Cogl.PixelFormat.RGB_888, pixbuf.get_rowstride(), pixbuf.get_pixels());
                    this._wallpaper = {uri: file.uri, texture: this._blurred(picture), width, height};
                });
                this._bars.forEach(bar => this._paintBar(bar));
            });
        }));
    }

    // -- drawing ------------------------------------------------------------------------

    _context() {
        return backend().get_cogl_context();
    }

    // again: a picture that is no longer needed. Drawn on anew if it has the right size, because it would keep its
    // memory until GNOME cleans up, which can take hundreds of others.
    _draw(width, height, pipeline, [s1, t1, s2, t2], again = null) {
        const texture = again?.get_width() === width && again.get_height() === height ? again
            : Cogl.Texture2D.new_with_size(this._context(), width, height);
        const target = Cogl.Offscreen.new_with_texture(texture);
        target.orthographic(0, 0, width, height, 0, 1);
        target.clear4f(Cogl.BufferBit.COLOR, 0, 0, 0, 0);
        target.draw_textured_rectangle(pipeline, 0, 0, width, height, s1, t1, s2, t2);
        target.flush();
        return texture;
    }

    _pipeline(name, make) {
        this._pipelines ??= {};
        // A copy, so that the picture it draws is not kept.
        const pipeline = (this._pipelines[name] ??= make(Cogl.Pipeline.new(this._context()))).copy();
        pipeline.set = values => Object.entries(values).forEach(([key, v]) =>
            pipeline.set_uniform_1f(pipeline.get_uniform_location(key), v));
        return pipeline;
    }

    // again: a list that keeps the pictures for the next time.
    _blurred(picture, again = []) {
        const [width, height] = [picture.get_width(), picture.get_height()];
        const pipeline = this._pipeline('blur', p => {
            const snippet = Cogl.Snippet.new(Cogl.SnippetHook.TEXTURE_LOOKUP, 'uniform float step_x, step_y, sigma;', null);
            snippet.set_replace(BLUR_CODE);
            p.add_layer_snippet(0, snippet);
            p.set_layer_wrap_mode(0, Cogl.PipelineWrapMode.CLAMP_TO_EDGE);
            return p;
        });
        for (const [i, [step_x, step_y]] of [[1 / width, 0], [0, 1 / height]].entries()) {
            pipeline.set_layer_texture(0, picture);
            pipeline.set({step_x, step_y, sigma: BLUR / SMALL});
            picture = again[i] = this._draw(width, height, pipeline, [0, 0, 1, 1], again[i]);
        }
        return picture;
    }

    // own: may have the accent colour, as Start and the taskbar.
    _look(own, bar = false) {
        const {dark, barColour} = this._theme;
        if (own && dark && barColour) {
            const tint = barColour.map(c => c / 255);
            return {tint, much: 0.8, light: 0.299 * tint[0] + 0.587 * tint[1] + 0.114 * tint[2], even: 0.9};
        }
        return dark ? bar ? LOOKS.darkBar : LOOKS.dark : bar ? LOOKS.lightBar : LOOKS.light;
    }

    // The part of a blurred picture that lies behind a place, as glass.
    _cut(behind, at, look, radius, shadow = true, again = null) {
        const scale = Math.max(1, ...global.stage.peek_stage_views().map(v => v.get_scale()));
        const [width, height] = [at.width * scale, at.height * scale];
        const pipeline = this._pipeline('glass', p => {
            p.add_snippet(Cogl.Snippet.new(Cogl.SnippetHook.FRAGMENT,
                'uniform float tint_r, tint_g, tint_b, much, light, even, width, height, radius, unit, left, top_, wide, high;', GLASS_CODE));
            p.set_layer_wrap_mode(0, Cogl.PipelineWrapMode.CLAMP_TO_EDGE);
            p.set_blend('RGBA = ADD(SRC_COLOR, 0)');
            return p;
        });
        const [left, top] = [(at.x - behind.x) / behind.width, (at.y - behind.y) / behind.height];
        const [wide, high] = [at.width / behind.width, at.height / behind.height];
        pipeline.set_layer_texture(0, behind.texture);
        pipeline.set({tint_r: look.tint[0], tint_g: look.tint[1], tint_b: look.tint[2], much: look.much, light: look.light, even: look.even,
            width, height, radius: radius * scale, unit: scale * scaleFactor(), left, top_: top, wide, high});
        const n = radius && shadow ? AROUND * scaleFactor() : 0, [nx, ny] = [n / at.width * wide, n / at.height * high];
        return this._draw(Math.ceil((at.width + 2 * n) * scale), Math.ceil((at.height + 2 * n) * scale), pipeline,
            [left - nx, top - ny, left + wide + nx, top + high + ny], again);
    }

    destroy() {
        this._cancellable?.cancel();
        this._theme.connectChanged(null);
        this._settings.disconnectObject(this);
        St.Settings.get().disconnectObject(this);
        [...this._glass.keys()].forEach(widget => {
            widget.disconnectObject(this);
            this._clear(widget);
            widget.remove_style_class_name('acrylic');
        });
        this._glass.clear();
        this._bars.forEach(bar => bar.disconnectObject(this));
        this._bars.clear();
        this._pipelines = this._wallpaper = null;
    }
}
