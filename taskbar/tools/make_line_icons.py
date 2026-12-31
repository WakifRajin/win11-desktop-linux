#!/usr/bin/env python3
"""Writes line icons as filled shapes, because GNOME gives only those the colour of the text."""
from pathlib import Path

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QPainterPath, QPainterPathStroker

OUT = Path(__file__).resolve().parent.parent / "extension/icons"


def line(*points, closed=False):
    p = QPainterPath(QPointF(*points[0]))
    for q in points[1:]:
        p.lineTo(*q) if len(q) == 2 else p.cubicTo(*q)
    if closed:
        p.closeSubpath()
    return p


def circle(x, y, r):
    p = QPainterPath()
    p.addEllipse(QPointF(x, y), r, r)
    return p


def rect(x, y, w, h, r):
    p = QPainterPath()
    p.addRoundedRect(QRectF(x, y, w, h), r, r)
    return p


ICONS = {   # name: (lines, filled)
    "recent": ([circle(8, 8, 6.2), line((8, 4.4), (8, 8.2), (11, 8.2))], []),
    "emoji": ([circle(8, 8, 6.2), line((5.2, 9.6), (6.4, 11.4, 9.6, 11.4, 10.8, 9.6))], [circle(6, 6.4, .9), circle(10, 6.4, .9)]),
    "kaomoji": ([line((4.4, 10), (4.4, 10.8), (3.8, 11.8)), line((6.6, 8.2), (8.8, 8.2)), line((11, 4.2), (13.2, 6.4, 13.2, 9.8, 11, 12))], [circle(4.3, 5.6, .95), circle(4.3, 10, .95)]),
    "symbols": ([line((2, 13.2), (5.9, 13.2), (5.9, 11.7), (4, 10.8, 2.8, 9.2, 2.8, 7.2), (2.8, 4.4, 5.1, 2.4, 8, 2.4), (10.9, 2.4, 13.2, 4.4, 13.2, 7.2),
                      (13.2, 9.2, 12, 10.8, 10.1, 11.7), (10.1, 13.2), (14, 13.2))], []),
    "clipboard": ([rect(3, 3, 10, 11.2, 1.6), line((5.6, 7.6), (10.4, 7.6)), line((5.6, 10.4), (9, 10.4))], [rect(5.4, 1.4, 5.2, 3, 1.2)]),
    "delete": ([line((2.6, 4.2), (13.4, 4.2)), line((6.2, 4), (6.2, 2.6, 6.8, 2, 8, 2), (9.2, 2, 9.8, 2.6, 9.8, 4)),
                line((3.9, 4.4), (4.6, 12.7), (4.7, 13.6, 5.2, 14, 6, 14), (10, 14), (10.8, 14, 11.3, 13.6, 11.4, 12.7), (12.1, 4.4)), line((6.7, 7), (6.7, 11.2)), line((9.3, 7), (9.3, 11.2))], []),
    "pin": ([line((9.7, 1.9), (14.1, 6.3), (10.9, 7.9), (9.7, 11.7), (4.3, 6.3), (8.1, 5.1), closed=True), line((6.8, 9.2), (2.3, 13.7))], []),
}


def shape(path):
    out, i = [], 0
    while i < path.elementCount():
        e = path.elementAt(i)
        if e.type == QPainterPath.CurveToElement:
            b, c = path.elementAt(i + 1), path.elementAt(i + 2)
            out.append(f"C{e.x:.2f} {e.y:.2f} {b.x:.2f} {b.y:.2f} {c.x:.2f} {c.y:.2f}")
            i += 3
            continue
        out.append(("M" if e.type == QPainterPath.MoveToElement else "L") + f"{e.x:.2f} {e.y:.2f}")
        i += 1
    return "".join(out) + "z"


LOCK = OUT.parent.parent.parent / "lockscreen/extension/icons"
ICONS["arrow-right"] = ([line((2.6, 8), (13.4, 8)), line((9.2, 3.8), (13.4, 8), (9.2, 12.2))], [])

for name, (lines, filled) in ICONS.items():
    pen, whole = QPainterPathStroker(), QPainterPath()
    pen.setWidth(1.05)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    pen.setCurveThreshold(.05)
    for p in [pen.createStroke(p) for p in lines] + filled:
        whole = whole.united(p)
    rule = "evenodd" if whole.fillRule() == Qt.OddEvenFill else "nonzero"
    ((LOCK if name == "arrow-right" else OUT) / f"{name}-symbolic.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16"><path fill="#222" fill-rule="{rule}" d="{shape(whole)}"/></svg>\n')
