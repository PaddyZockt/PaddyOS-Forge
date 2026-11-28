"""Zählen, Beschreiben und Restzeit des Assistenten."""
import tempfile
import unittest
from pathlib import Path
from full_setup import TemplateSetupWorkflow
from services import Target, Audit
from template_model import paddy
from test_layout_profiles import OldLayoutServer
from wizard_model import (ProgressQuery, describe_write, format_duration, plan_rows, remaining_seconds,
                          total_changes)


class WizardModelTests(unittest.TestCase):
    def test_announced_total_matches_the_real_run(self):
        q = OldLayoutServer()
        with tempfile.TemporaryDirectory() as folder:
            workflow = TemplateSetupWorkflow(q, Target('test', 10022, 1), Audit(Path(folder) / 'audit'), paddy(), ['6'])
            plan = workflow.preview()
            seen = []
            ProgressQuery(q, lambda command, fields, counts: seen.append((command, counts)))
            result = workflow.apply(plan, Path(folder) / 'backup.json', 'SETUP test:10022/1', False, True)
        counted = sum(counts for _, counts in seen)
        self.assertEqual(counted, result['applied'])
        # Neu angelegte Objekte koennen nachtraeglich wenige Rechte mehr oder weniger brauchen.
        self.assertLessEqual(abs(total_changes(plan) - counted), 3)
        self.assertIn(('ftinitupload', False), seen)

    def test_preview_rows_are_complete_and_non_negative(self):
        q = OldLayoutServer()
        with tempfile.TemporaryDirectory() as folder:
            plan = TemplateSetupWorkflow(q, Target('test', 10022, 1), Audit(Path(folder) / 'audit'), paddy(), ['6']).preview()
        rows = dict(plan_rows(plan))
        self.assertEqual(rows['Channels verschieben'] + rows['Channels umbenennen oder ändern'], len(plan['channel_edits']))
        self.assertTrue(all(count >= 0 for count in rows.values()))

    def test_log_lines_name_objects_but_no_user_ids(self):
        line = describe_write('channelclientaddperm', dict(cid='8', cldbid='4711', permsid='i_channel_join_power', permvalue=0))
        self.assertEqual(line, 'Benutzerzugang gesetzt: i_channel_join_power')
        self.assertNotIn('4711', line)
        self.assertEqual(describe_write('servergrouprename', dict(sgid='6', name='Owner')), 'Gruppe umbenannt: Owner')

    def test_remaining_time(self):
        self.assertIsNone(remaining_seconds(0, 10, 0, 60))
        self.assertEqual(remaining_seconds(5, 10, 10, 60), 70)
        self.assertEqual(format_duration(45), '45 Sekunden')
        self.assertEqual(format_duration(200), '3 Minuten')


if __name__ == '__main__':
    unittest.main()
