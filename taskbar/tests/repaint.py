"""Finds pixels that were not redrawn. The test driver asks for looks at the real X screen: twice as it is, after a full
redraw, and after another. What was at rest, was changed by the first redraw and not by the second, was stale.
Commands on stdin: 0, 1, 2, 3 NAME."""
import json
import os
import sys

import numpy as np
from Xlib import X, display

screen = display.Display(sys.argv[1]).screen()
root, w, h = screen.root, screen.width_in_pixels, screen.height_in_pixels
seen, count = {}, 0
for line in sys.stdin:
    step, _, name = line.strip().partition(" ")
    raw = root.get_image(0, 0, w, h, X.ZPixmap, 0xffffffff).data
    seen[step] = np.frombuffer(raw, np.uint8).reshape(h, w, 4)[..., :3].astype(np.int16)
    out = {}
    if step == "3":
        bad = (np.abs(seen["1"] - seen["2"]).max(2) > 8) & (np.abs(seen["2"] - seen["3"]).max(2) <= 2) & (seen["0"] == seen["1"]).all(2)
        n = int(bad.sum())
        if n > 12:
            ys, xs = np.nonzero(bad)
            box = [int(v) for v in (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)]
            out = {"name": name, "pixels": n, "box": box}
            if count < 40:
                from PIL import Image
                x0, y0, x1, y1 = max(0, box[0] - 40), max(0, box[1] - 40), box[2] + 40, box[3] + 40
                Image.fromarray(np.hstack([seen[k][y0:y1, x0:x1, ::-1] for k in "12"]).astype(np.uint8)).save(
                    f"{os.environ['WIN11_TEST_SHOTS']}/stale-{count:02}.png")
                out["file"] = f"stale-{count:02}"
            count += 1
    print(json.dumps(out), flush=True)
