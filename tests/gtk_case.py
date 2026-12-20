"""One registered GTK application for all GUI tests, with a new store per test."""
from functools import lru_cache
import tempfile
import unittest
from pathlib import Path

from chay_planner import Dashboard, Gtk, Store


@lru_cache(maxsize=1)
def application():
    app = Gtk.Application()
    app.register(None)
    return app


@unittest.skipUnless(Gtk.init_check()[0], "A GTK display is required")
class DashboardCase(unittest.TestCase):
    def setUp(self):
        self.app = application()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "tasks.json"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.ui = Dashboard(self.app, self.store)
        self.addCleanup(self.ui.destroy)
        self.ui.show_all()
