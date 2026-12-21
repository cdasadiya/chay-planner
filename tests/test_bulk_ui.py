from unittest.mock import patch

from gtk_case import DashboardCase
from tasks import Task, now


class TrashActions(DashboardCase):
    def test_cancel_restore_and_empty(self):
        tasks = [Task(str(i), now(), deleted_at=now()) for i in range(4)]
        self.store.save(tasks)
        self.ui.change_scope("Trash")
        self.assertTrue(self.ui.trash_actions.get_visible())
        for task in tasks[:2]:
            self.ui.select_trash(task.id, True)
        with patch("chay_planner.confirm", return_value=False):
            self.ui.bulk(True)
        self.assertEqual(self.store.tasks, tasks)
        self.ui.bulk(False)
        self.assertEqual({t.id for t in self.ui.ws.visible()}, {t.id for t in tasks[:2]})
        with patch("chay_planner.confirm", return_value=True):
            self.ui.bulk(True, True)
        self.assertEqual(len(self.store.tasks), 2)
        self.assertFalse(self.ui.ws.visible(trash=True))
