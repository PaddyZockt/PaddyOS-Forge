"""Safety behavior of the desktop scheduler, without requiring a display."""
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from manager import Manager
from services import Target
from template_model import example

class Value:
    def __init__(self,value):self.value=value
    def get(self):return self.value
    def set(self,value):self.value=value

class SyncControls(unittest.TestCase):
    def harness(self):
        t=example();target=Target('test',10022,1)
        return SimpleNamespace(after=Mock(),refresh_policy_sync=Mock(),sync_context=dict(target=target,template=t,protected=['6'],uid='uid'),
            sync_enabled=Value(True),dry=Value(False),running=False,closing=threading.Event(),
            connection=lambda:(None,None,target),active_template=t,launch=Mock())
    def test_dry_run_prevents_automatic_live_work(self):
        app=self.harness();app.dry.set(True)
        Manager.refresh_policy_sync(app)
        app.launch.assert_not_called()
    def test_unapproved_context_never_schedules_work(self):
        app=self.harness();app.sync_context=None
        Manager.refresh_policy_sync(app)
        app.launch.assert_not_called()
    def test_different_target_disables_approved_sync(self):
        app=self.harness();app.connection=lambda:(None,None,Target('other',10022,1))
        Manager.refresh_policy_sync(app)
        app.launch.assert_not_called();self.assertFalse(app.sync_enabled.get())
    def test_changed_template_disables_approved_sync(self):
        app=self.harness();app.active_template=dict(app.active_template,name='Changed policy')
        Manager.refresh_policy_sync(app)
        app.launch.assert_not_called();self.assertFalse(app.sync_enabled.get())
    def test_busy_ui_does_not_start_second_connection(self):
        app=self.harness();app.running=True
        Manager.refresh_policy_sync(app)
        app.launch.assert_not_called()
    def test_closing_application_does_not_schedule_mutations(self):
        app=self.harness();app.closing.set()
        Manager.refresh_policy_sync(app)
        app.launch.assert_not_called()
