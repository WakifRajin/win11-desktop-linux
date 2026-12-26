"""Which cell of which display every desktop icon is in. Only arithmetic, no windows.

A place is (display, column, row). Columns and rows are whole numbers unless the user switched
"Align icons to grid" off. The places the user chose are kept apart from the ones in use, so that icons
return when a display, a resolution or the space above the taskbar comes back.
"""


def cells(grids):
    """Every cell in the order Windows fills them: down the first column, then the next."""
    for name, cols, rows in grids:
        for c in range(cols):
            for r in range(rows):
                yield name, c, r


def fits(place, grids):
    return any(place[0] == name and 0 <= place[1] <= cols - 1 and 0 <= place[2] <= rows - 1 for name, cols, rows in grids)


def whole(place):
    return place[0], round(place[1]), round(place[2])


def arrange(ids, chosen, grids, auto=False, aligned=True):
    """{id: place} for all ids. grids: (display, columns, rows), the main display first."""
    if not grids:
        return {}
    if auto:
        return _pack(ids, chosen, grids)
    out, taken, rest = {}, set(), []
    for i in ids:
        at = chosen.get(i)
        if at and aligned:
            at = whole(at)
        if at and fits(at, grids) and (not aligned or at not in taken):
            out[i] = tuple(at)
            taken.add(whole(at))
        else:
            rest.append(i)
    free = (c for c in cells(grids) if c not in taken)
    last = (grids[0][0], grids[0][1] - 1, grids[0][2] - 1)
    for i in rest:
        out[i] = next(free, last)
    return out


def _pack(ids, chosen, grids):
    names = [g[0] for g in grids]
    lines = {n: [] for n in names}
    for i in ids:
        at = chosen.get(i)
        known = at and at[0] in lines
        # New ones go to the end of the main display.
        lines[at[0] if known else names[0]].append((at[1], at[2]) + (i,) if known else (float("inf"), 0, i))
    out, spill = {}, []
    order = {i: n for n, i in enumerate(ids)}
    for grid in grids:
        line = spill + [t[2] for t in sorted(lines[grid[0]], key=lambda t: (t[0], t[1], order[t[2]]))]
        room = list(cells([grid]))
        out.update(zip(line, room))
        spill = line[len(room):]
    for i in spill:
        out[i] = (grids[0][0], grids[0][1] - 1, grids[0][2] - 1)
    return out


def nearest_free(place, taken, grids):
    """The closest empty cell to a place on the same display, or the place itself when it is full."""
    name, c, r = whole(place)
    grid = [g for g in grids if g[0] == name]
    free = [p for p in cells(grid) if p not in taken]
    return min(free, key=lambda p: ((p[1] - c) ** 2 + (p[2] - r) ** 2, p[1], p[2]), default=(name, c, r))


def neighbour(places, current, dx, dy):
    """The item an arrow key goes to: the closest one in that direction, preferring the same row or column."""
    if current not in places:
        return next(iter(sorted(places, key=lambda i: places[i][1:])), None)
    name, c, r = places[current]
    best = None
    for i, (n, c2, r2) in places.items():
        ahead = (c2 - c) * dx + (r2 - r) * dy
        if n != name or i == current or ahead <= 0:
            continue
        aside = abs((c2 - c) * dy) + abs((r2 - r) * dx)
        score = (aside >= .5) * 1000 + aside * 4 + ahead
        if best is None or score < best[0]:
            best = score, i
    return best[1] if best else current
