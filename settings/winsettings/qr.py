"""QR codes, byte mode with medium error correction: enough for the sign-in text of a Wi-Fi network."""
# version: (error correction words per block, [(blocks, data words in each)])
SIZES = {1: (10, [(1, 16)]), 2: (16, [(1, 28)]), 3: (26, [(1, 44)]), 4: (18, [(2, 32)]), 5: (24, [(2, 43)]), 6: (16, [(4, 27)]),
         7: (18, [(4, 31)]), 8: (22, [(2, 38), (2, 39)]), 9: (22, [(3, 36), (2, 37)]), 10: (26, [(4, 43), (1, 44)])}
SPOTS = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50]}

EXP, LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
    EXP[_i], LOG[_x] = _x, _i
    _x = _x << 1 ^ (0x11D if _x & 128 else 0)
for _i in range(255, 512):
    EXP[_i] = EXP[_i - 255]


def _times(a, b):
    return EXP[LOG[a] + LOG[b]] if a and b else 0


def _check_words(data, n):
    poly = [1]
    for i in range(n):
        poly = [a ^ b for a, b in zip(poly + [0], [0] + [_times(c, EXP[i]) for c in poly])]
    rest = list(data) + [0] * n
    for i in range(len(data)):
        k = rest[i]
        for j, c in enumerate(poly):
            rest[i + j] ^= _times(c, k)
    return rest[-n:]


def _words(raw):
    for version, (n, groups) in SIZES.items():
        room = sum(b * d for b, d in groups)
        count = 8 if version < 10 else 16
        if len(raw) * 8 + 4 + count <= room * 8:
            break
    else:
        raise ValueError("too long for a QR code")
    bits = "0100" + f"{len(raw):0{count}b}" + "".join(f"{b:08b}" for b in raw)
    bits += "0" * min(4, room * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [0xEC, 0x11] * room
    blocks, at = [], 0
    for b, d in groups:
        for _ in range(b):
            blocks.append(data[at:at + d])
            at += d
    checks = [_check_words(b, n) for b in blocks]
    longest = max(map(len, blocks))
    out = [b[i] for i in range(longest) for b in blocks if i < len(b)] + [c[i] for i in range(n) for c in checks]
    return version, out


def _bch(value, poly, bits):
    v = value << bits
    while v.bit_length() > bits:
        v ^= poly << (v.bit_length() - bits - 1)
    return value << bits | v


MASKS = (lambda r, c: (r + c) % 2, lambda r, c: r % 2, lambda r, c: c % 3, lambda r, c: (r + c) % 3, lambda r, c: (r // 2 + c // 3) % 2,
         lambda r, c: r * c % 2 + r * c % 3, lambda r, c: (r * c % 2 + r * c % 3) % 2, lambda r, c: ((r + c) % 2 + r * c % 3) % 2)


def _frame(version):
    """The fixed patterns; None where data goes."""
    n = 17 + 4 * version
    g = [[None] * n for _ in range(n)]
    for top, left in ((0, 0), (0, n - 7), (n - 7, 0)):
        for r in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= top + r < n and 0 <= left + c < n:
                    g[top + r][left + c] = int(max(abs(r - 3), abs(c - 3)) in (0, 1, 3))
    for r in SPOTS[version]:
        for c in SPOTS[version]:
            if g[r][c] is None:
                for y in range(-2, 3):
                    for x in range(-2, 3):
                        g[r + y][c + x] = int(max(abs(x), abs(y)) != 1)
    for i in range(8, n - 8):
        g[6][i] = g[i][6] = 1 - i % 2
    if version >= 7:
        v = _bch(version, 0x1F25, 12)
        for i in range(18):
            g[i // 3][n - 11 + i % 3] = g[n - 11 + i % 3][i // 3] = v >> i & 1
    _format(g, 0)
    return g


def _format(g, mask):
    n, v = len(g), _bch(mask, 0x537, 10) ^ 0x5412        # medium correction is 00
    for i in range(15):
        bit = v >> i & 1
        g[i if i < 6 else i + 1 if i < 8 else n - 15 + i][8] = bit
        g[8][n - 1 - i if i < 8 else 7 if i == 8 else 14 - i] = bit
    g[n - 8][8] = 1


def _penalty(g):
    n, bad = len(g), 0
    for lines in (g, list(zip(*g))):
        for line in lines:
            text = "".join(map(str, line))
            run = 1
            for a, b in zip(text, text[1:] + "2"):
                if a == b:
                    run += 1
                else:
                    bad += run - 2 if run >= 5 else 0
                    run = 1
            for look in ("10111010000", "00001011101"):
                bad += 40 * sum(text.startswith(look, i) for i in range(n - 10))
    bad += 3 * sum(g[r][c] == g[r + 1][c] == g[r][c + 1] == g[r + 1][c + 1] for r in range(n - 1) for c in range(n - 1))
    return bad + 10 * int(abs(sum(map(sum, g)) * 20 / (n * n) - 10))


def matrix(text):
    """Rows of 0 and 1, without the quiet edge."""
    version, words = _words(text.encode())
    frame = _frame(version)
    n = len(frame)
    bits = iter("".join(f"{w:08b}" for w in words))
    places, up, right = [], True, n - 1
    while right > 0:
        if right == 6:
            right -= 1
        for r in (range(n - 1, -1, -1) if up else range(n)):
            for c in (right, right - 1):
                if frame[r][c] is None:
                    places.append((r, c, int(next(bits, "0"))))
        up, right = not up, right - 2
    best = None
    for i, m in enumerate(MASKS):
        g = [list(row) for row in frame]
        for r, c, bit in places:
            g[r][c] = bit ^ (m(r, c) == 0)
        _format(g, i)
        score = _penalty(g)
        if best is None or score < best[0]:
            best = (score, g)
    return best[1]
