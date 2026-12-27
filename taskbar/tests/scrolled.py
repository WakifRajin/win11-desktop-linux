"""Runs one of the programs and writes down what scrolls: scrolled.py explorer|winsettings|taskman FOLDER LOG [ARGUMENT...]"""
import importlib
import sys

package, folder, log = sys.argv[1:4]
sys.path.insert(0, folder)
sys.argv = [folder + "/test"] + sys.argv[4:]
widgets, app = importlib.import_module(package + ".widgets"), importlib.import_module(package + ".app")
out, init = open(log, "w", buffering=1), widgets.SmoothScroller.init_scrolling


def init_scrolling(self):
    init(self)
    self.verticalScrollBar().valueChanged.connect(lambda v: out.write(f"{type(self).__name__} {v}\n"))


widgets.SmoothScroller.init_scrolling = init_scrolling
sys.exit(app.main())
