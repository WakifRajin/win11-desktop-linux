// Every icon that is taken from the system is there (shell-… are inside of GNOME Shell). GNOME drops some now and then, and then there is a hole.
const dir = T.ext('win11-taskbar@azwad.local').dir, theme = new St.IconTheme();
const names = new Map(), own = name => dir.get_child('icons').get_child(`${name}.svg`).query_exists(null);
const files = dir.get_child('lib').enumerate_children('standard::name', 0, null);
for (let i; (i = files.next_file(null));) {
    const text = new TextDecoder().decode(dir.get_child('lib').get_child(i.get_name()).load_contents(null)[1]);
    for (const [, name] of text.matchAll(/'([a-z0-9-]+-symbolic)'/g))
        names.set(name, i.get_name());
}
const missing = [...names].filter(([name]) => !own(name) && !name.startsWith('shell-') && !theme.has_icon(name)).map(([name, file]) => `${name} (${file})`);
return names.size > 40 && !missing.length || [names.size, missing];
