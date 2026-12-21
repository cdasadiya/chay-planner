import base64
from unittest.mock import patch

from editor import Editor
from gtk_case import DashboardCase
from tasks import Store


class VoiceFlowTests(DashboardCase):
    def test_dictate_save_attach_and_reopen(self):
        with patch("chay_planner.record", return_value="Buy milk") as capture:
            self.ui.dictate()
            capture.assert_called_once_with(self.ui, True)
        self.assertEqual(self.ui.entry.get_text(), "Buy milk")
        self.ui.entry.emit("activate")
        task, = self.store.tasks
        editor = Editor(self.ui, task)
        try:
            with patch("editor.record", return_value=b"voice data") as capture:
                editor.voice()
                capture.assert_called_once_with(editor.window)
            self.ui.ws.apply(task, editor.result())
        finally:
            editor.window.destroy()
        self.store.close()
        reopened = Store(self.path)
        self.addCleanup(reopened.close)
        saved, = reopened.tasks
        self.assertEqual(saved.title, "Buy milk")
        self.assertEqual(base64.b64decode(saved.files[0][1]), b"voice data")
