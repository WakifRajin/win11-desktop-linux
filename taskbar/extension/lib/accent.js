// The accent colour: one colour of the user in place of the blue of Windows, in the taskbar and in our apps.
// The shades are worked out here only. The apps read them from the setting accent-now.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GdkPixbuf from 'gi://GdkPixbuf';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {withPicture} from './theme.js';

export const BLUE = '#0078d4';
const KEYS = ['accent-everywhere', 'accent-color', 'accent-auto', 'accent-on-bar'];

// What the style sheet and the pictures of the switches are written with, for BLUE.
const DARK = '#4cc2ff', LIGHT = '#0067c0';
const BLACK = [0, 0, 0], WHITE = [255, 255, 255];

const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
export const parse = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
export const toHex = rgb => `#${rgb.map(c => Math.round(clamp(c, 0, 255)).toString(16).padStart(2, '0')).join('')}`;
export const mix = (a, b, much) => a.map((c, i) => c + (b[i] - c) * much);

const linear = c => (c /= 255) <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
const curved = c => 255 * (c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055);
const luminance = rgb => { const [r, g, b] = rgb.map(linear); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
export const contrast = (a, b) => { const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };

// Oklab: lighter and darker there looks lighter and darker, and the hue stays.
function toLab(rgb) {
    const [r, g, b] = rgb.map(linear);
    const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b), m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
    const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
    return [0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s, 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
        0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s];
}

function fromLab([L, a, b]) {
    const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3, m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3, s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3;
    return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s];
}

// The colour at another lightness, with as much of its colour as a screen can show there.
function at(L, [, a, b]) {
    for (let much = 1; much > 0; much -= 0.04) {
        const out = fromLab([L, a * much, b * much]);
        if (out.every(c => c > -0.002 && c < 1.002))
            return out.map(c => curved(clamp(c, 0, 1)));
    }
    return fromLab([L, 0, 0]).map(c => curved(clamp(c, 0, 1)));
}

// [the colour, what dark surfaces show of it, what light ones show]: black must be readable on the second, white on the third.
export function shades(colour) {
    if (colour.toLowerCase() === BLUE)
        return [BLUE, DARK, LIGHT];
    const lab = toLab(parse(colour));
    let up = clamp(lab[0] + 0.19, 0.72, 0.9), down = clamp(lab[0] - 0.055, 0.2, 0.62);
    let dark = at(up, lab), light = at(down, lab);
    while (contrast(dark, BLACK) < 7 && up < 0.95)
        dark = at(up += 0.01, lab);
    while (contrast(light, WHITE) < 5 && down > 0.1)
        light = at(down -= 0.01, lab);
    return [colour.toLowerCase(), toHex(dark), toHex(light)];
}

// The colour of a picture: that of which there is most, and strong colours count more.
export function colourOf(pixbuf) {
    const bytes = pixbuf.get_pixels(), channels = pixbuf.get_n_channels(), stride = pixbuf.get_rowstride();
    const bins = Array.from({length: 24}, () => [0, 0, 0, 0]);
    for (let y = 0; y < pixbuf.get_height(); y++) {
        for (let x = 0; x < pixbuf.get_width(); x++) {
            const i = y * stride + x * channels, lab = toLab([bytes[i], bytes[i + 1], bytes[i + 2]]);
            const strong = Math.hypot(lab[1], lab[2]);
            if (strong < 0.03 || lab[0] < 0.15)
                continue;
            const bin = bins[Math.floor((Math.atan2(lab[2], lab[1]) / (2 * Math.PI) + 1) * 24) % 24], weight = strong * strong;
            bin[0] += weight;
            lab.forEach((v, k) => (bin[k + 1] += v * weight));
        }
    }
    const [weight, L, a, b] = bins.reduce((p, q) => (q[0] > p[0] ? q : p));
    if (weight < 0.02)
        return '#5d5a58';       // a grey picture gets the grey of Windows
    const lab = [L, a, b].map(v => v / weight), strong = Math.hypot(lab[1], lab[2]), wanted = clamp(strong * 1.3, 0.09, 0.19) / strong;
    return toHex(at(clamp(lab[0], 0.42, 0.68), [0, lab[1] * wanted, lab[2] * wanted]));
}

export class Accent {
    // theme: of ours. changed is called after every change but the first.
    constructor(extension, theme, changed) {
        this._extension = extension;
        this._settings = extension.settings;
        this._theme = theme;
        this._changed = changed;
        this._folder = GLib.build_filenamev([GLib.get_user_cache_dir(), 'win11-taskbar']);
        KEYS.forEach(key => this._settings.connectObject(`changed::${key}`, () => this._update(), this));
        theme.onWallpaper = () => this._settings.get_boolean('accent-auto') && this._update();
        this._update(true);
    }

    get on() {
        return this._settings.get_boolean('accent-everywhere');
    }

    _update(first = false) {
        const s = this._settings;
        this._cancellable?.cancel();
        if (!this.on) {
            this._take(shades(BLUE), first);
            return;
        }
        if (!s.get_boolean('accent-auto')) {
            this._take(shades(/^#[0-9a-f]{6}$/i.test(s.get_string('accent-color')) ? s.get_string('accent-color') : BLUE), first);
            return;
        }
        // The one from before, until the picture has been looked at.
        const before = s.get_strv('accent-now');
        this._take(before.length === 3 ? before : shades(BLUE), first);
        const uri = this._theme.pictureUri, cancellable = this._cancellable = new Gio.Cancellable();
        if (!uri)
            return;
        withPicture(uri, cancellable, file => file.read_async(GLib.PRIORITY_LOW, cancellable, (_f, result) => {
            try {
                GdkPixbuf.Pixbuf.new_from_stream_at_scale_async(file.read_finish(result), 64, 36, false, cancellable, (_s, r) => {
                    try {
                        const colour = colourOf(GdkPixbuf.Pixbuf.new_from_stream_finish(r));
                        if (!cancellable.is_cancelled())
                            this._take(shades(colour));
                    } catch {
                        // Unreadable, or replaced meanwhile: the colour stays.
                    }
                });
            } catch {
                // The same.
            }
        }));
    }

    _take(now, first = false) {
        const bar = this.on && this._settings.get_boolean('accent-on-bar');
        const [base, dark, light] = now, same = `${now}` === `${this.now}`;
        if (same && bar === this._bar)
            return;
        this.now = now;
        this._bar = bar;
        Object.assign(this, {base, dark, light});
        // Only dark surfaces take the colour, as in Windows.
        this._theme.barColour = bar ? parse(light) : null;
        if (`${this._settings.get_strv('accent-now')}` !== `${now}`)
            this._settings.set_strv('accent-now', now);
        this._style();
        if (!first)
            this._changed();
    }

    // The style sheet with the other colours in place of its own.
    _style() {
        try {
            if (this.dark === DARK && this.light === LIGHT && !this._bar) {
                this._swap(null);
                return;
            }
            const {dir} = this._extension, dark = parse(this.dark), light = parse(this.light);
            const colours = {
                [DARK]: dark, '#47b1e8': mix(dark, [32, 32, 32], 0.1), '#42a1d2': mix(dark, [32, 32, 32], 0.2), '#7dd3ff': mix(dark, WHITE, 0.27),
                '#5ac7ff': mix(dark, WHITE, 0.08), '#327ec5': mix(light, WHITE, 0.2),
                [LIGHT]: light, '#1975c5': mix(light, WHITE, 0.1), '#3183ca': mix(light, WHITE, 0.2), '#2a80cc': mix(light, WHITE, 0.17),
            };
            const recolour = text => text.replace(/#[0-9a-f]{6}\b/gi, c => (colours[c.toLowerCase()] ? toHex(colours[c.toLowerCase()]) : c));
            GLib.mkdir_with_parents(this._folder, 0o700);
            const name = `accent-${this.dark.slice(1)}${this.light.slice(1)}${this._bar ? '-bar' : ''}`;
            for (const kind of ['dark', 'light'])
                write(`${this._folder}/${name}-${kind}.svg`, recolour(read(dir.get_child('icons').get_child(`switch-on-${kind}.svg`))));
            const css = recolour(read(dir.get_child('stylesheet.css')))
                .replace(/url\("icons\/switch-on-(dark|light)\.svg"\)/g, (_a, kind) => `url("${this._folder}/${name}-${kind}.svg")`)
                .replace(/url\("icons\//g, `url("${dir.get_path()}/icons/`)
                .concat(this._bar ? `\n.win11-dark.win11-flyout.win11-start { background-color: ${this.light}; }\n.win11-dark.win11-flyout.win11-start.acrylic { background-color: transparent; }\n` +
                    '.win11-dark.win11-start .win11-start-footer { background-color: rgba(0,0,0,0.18); border-color: rgba(255,255,255,0.10); }\n' +
                    '.win11-dark.win11-start .win11-pill-button { background-color: rgba(255,255,255,0.10); border-color: rgba(255,255,255,0.10); }\n' : '');
            const file = Gio.File.new_for_path(`${this._folder}/${name}.css`);
            write(file.get_path(), css);
            this._swap(file);
            this._tidy(name);
        } catch (e) {
            logError(e, 'win11-taskbar: accent');
            this._swap(null);
        }
    }

    // GNOME takes a style sheet away again by what it has noted here.
    _swap(file) {
        const known = Main.extensionManager.lookup(this._extension.uuid), theme = St.ThemeContext.get_for_stage(global.stage).get_theme();
        const wanted = file ?? this._extension.dir.get_child('stylesheet.css');
        if (!known?.stylesheet || known.stylesheet.equal(wanted))
            return;
        theme.load_stylesheet(wanted);
        theme.unload_stylesheet(known.stylesheet);
        known.stylesheet = wanted;
    }

    // Not the files of colours from before.
    _tidy(name) {
        const folder = Gio.File.new_for_path(this._folder), all = folder.enumerate_children('standard::name', Gio.FileQueryInfoFlags.NONE, null);
        for (let info = all.next_file(null); info; info = all.next_file(null)) {
            if (info.get_name().startsWith('accent-') && !info.get_name().startsWith(name))
                all.get_child(info).delete(null);
        }
        all.close(null);
    }

    destroy() {
        this._cancellable?.cancel();
        this._settings.disconnectObject(this);
        this._theme.onWallpaper = null;
        this._swap(null);
    }
}

const read = file => new TextDecoder().decode(file.load_contents(null)[1]);

function write(path, text) {
    try {
        if (read(Gio.File.new_for_path(path)) === text)
            return;
    } catch {
        // Not there yet.
    }
    GLib.file_set_contents(path, text);
}
