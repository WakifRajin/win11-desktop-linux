// Light/dark following the system setting, plus the wallpaper tint of the bar.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GdkPixbuf from 'gi://GdkPixbuf';

// Same tokens and tint strength as the File Explorer's Mica.
const BASE = {dark: [32, 32, 32], light: [238, 241, 246]};
const TINT = {dark: 0.16, light: 0.14};

// Calls back with the file of a wallpaper. An .xml has one picture in several sizes, or a slide show: then it is the
// first one in there, in the shape that fits best.
export function withPicture(uri, cancellable, callback) {
    const file = Gio.File.new_for_uri(uri);
    if (!uri.endsWith('.xml')) {
        callback(file);
        return;
    }
    file.load_contents_async(cancellable, (_f, result) => {
        let first = null;
        try {
            const [, text] = file.load_contents_finish(result);
            const [, inside] = /<file>([\s\S]*?)<\/file>/.exec(new TextDecoder().decode(text));
            const sizes = [...inside.matchAll(/<size\s+width="(\d+)"\s+height="(\d+)"\s*>\s*([^<]+)/g)];
            const {width, height} = global.display.get_monitor_geometry(global.display.get_primary_monitor());
            const off = ([, w, h]) => Math.abs(Math.log(w / h * height / width));       // from the shape of the display
            first = sizes.sort((a, b) => off(a) - off(b))[0]?.[3].trim() ?? inside.trim();
        } catch {
            // Gone, or another one by now.
        }
        if (!cancellable.is_cancelled())
            callback(first ? Gio.File.new_for_path(first) : file);
    });
}

export class Theme {
    constructor() {
        this._interface = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'});
        this._background = new Gio.Settings({schema_id: 'org.gnome.desktop.background'});
        this._widgets = new Set();
        this._bars = new Set();
        this._average = null;
        this._ids = [
            [this._interface, this._interface.connect('changed::color-scheme', () => this._update())],
            [this._background, this._background.connect('changed', () => {
                this._loadTint();
                this._changed?.();
                this.onWallpaper?.();
            })],
        ];
        this._loadTint();
    }

    get dark() {
        return this._interface.get_string('color-scheme') === 'prefer-dark';
    }

    // fn is called after every change of the wallpaper or of light and dark.
    connectChanged(fn) {
        this._changed = fn;
    }

    get pictureUri() {
        return this._background.get_string(this.dark ? 'picture-uri-dark' : 'picture-uri') || this._background.get_string('picture-uri');
    }

    // Where the picture of the desktop is, or null if there is only a colour.
    get wallpaper() {
        const uri = this.pictureUri;
        const full = ['zoom', 'stretched', 'spanned'].includes(this._background.get_string('picture-options'));
        return uri && full ? {uri} : null;
    }

    get interfaceSettings() {
        return this._interface;
    }

    // Gives a widget the light or dark class and keeps it up to date.
    track(widget) {
        if (this._widgets.has(widget))
            return;
        this._widgets.add(widget);
        widget.connectObject('destroy', () => this._widgets.delete(widget), this);
        this._apply(widget);
    }

    untrack(widget) {
        if (!this._widgets.delete(widget))
            return;
        widget.disconnectObject(this);
        widget.remove_style_class_name('win11-dark');
        widget.remove_style_class_name('win11-light');
    }

    trackBar(bar) {
        this.track(bar);
        this._bars.add(bar);
        bar.connectObject('destroy', () => this._bars.delete(bar), this);
        this._paint(bar);
    }

    _apply(widget) {
        widget.remove_style_class_name(this.dark ? 'win11-light' : 'win11-dark');
        widget.add_style_class_name(this.dark ? 'win11-dark' : 'win11-light');
    }

    repaint(bar = null) {
        (bar ? [bar] : [...this._bars]).forEach(b => this._paint(b));
    }

    _paint(bar) {
        const mode = this.dark ? 'dark' : 'light';
        const own = this.dark ? this.barColour : null;      // see accent.js
        const t = this._average && !own ? TINT[mode] : 0;
        const rgb = (own ?? BASE[mode]).map((c, i) => Math.round(c * (1 - t) + (this._average?.[i] ?? 0) * t));
        bar.set_style(`background-color: rgba(${rgb.join(',')},${bar.has_style_class_name('acrylic') ? 0 : 0.97});`);
    }

    _update() {
        this._loadTint();
        this._widgets.forEach(w => this._apply(w));
        this._bars.forEach(b => this._paint(b));
        this._changed?.();
        this.onWallpaper?.();       // may be another one
    }

    // After the accent colour has changed.
    recolour() {
        this.repaint();
        this._changed?.();
    }

    _loadTint() {
        const uri = this.pictureUri;
        if (uri === this._tintUri)
            return;
        this._tintUri = uri;
        this._cancellable?.cancel();
        const cancellable = this._cancellable = new Gio.Cancellable();
        withPicture(uri, cancellable, file => file.read_async(GLib.PRIORITY_LOW, cancellable, (_f, res) => {
            try {
                const stream = file.read_finish(res);
                GdkPixbuf.Pixbuf.new_from_stream_at_scale_async(stream, 16, 9, false, cancellable, (_s, r) => {
                    try {
                        this._average = averageColour(GdkPixbuf.Pixbuf.new_from_stream_finish(r));
                        this._bars.forEach(b => this._paint(b));
                    } catch {
                        // Unreadable or replaced meanwhile: keep the plain colour.
                    }
                });
            } catch {
                this._average = null;
                if (!cancellable.is_cancelled())
                    this._bars.forEach(b => this._paint(b));
            }
        }));
    }

    destroy() {
        this._cancellable?.cancel();
        this._ids.forEach(([obj, id]) => obj.disconnect(id));
        [...this._widgets].forEach(w => this.untrack(w));
        this._bars.clear();
    }
}

function averageColour(pixbuf) {
    const bytes = pixbuf.get_pixels();
    const channels = pixbuf.get_n_channels();
    const stride = pixbuf.get_rowstride();
    const sum = [0, 0, 0];
    // The bar lies along the bottom, so only the lower part of the picture counts.
    const from = Math.floor(pixbuf.get_height() * 0.6);
    let n = 0;
    for (let y = from; y < pixbuf.get_height(); y++) {
        for (let x = 0; x < pixbuf.get_width(); x++, n++) {
            for (let c = 0; c < 3; c++)
                sum[c] += bytes[y * stride + x * channels + c];
        }
    }
    return n ? sum.map(s => s / n) : null;
}
