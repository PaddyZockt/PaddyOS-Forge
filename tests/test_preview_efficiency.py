"""Read reuse is scoped to one preview; later previews must see live changes."""
import collections
import unittest
import test_full_setup as fixtures


class PreviewEfficiency(unittest.TestCase):
    setUp=fixtures.FullSetupTests.setUp
    tearDown=fixtures.FullSetupTests.tearDown
    workflow=fixtures.FullSetupTests.workflow
    # Reuse fixtures, not the inherited workflow tests.
    def test_one_channel_info_read_per_existing_template_channel(self):
        self.workflow().preview()
        reads=collections.Counter(str(fields['cid']) for cmd,fields in self.q.calls if cmd=='channelinfo')
        for channel in self.template['channels']:
            cid=next(c['cid'] for c in self.q.channels if c['channel_name']==channel['name'])
            self.assertEqual(reads[cid],1)
        self.assertEqual(sum(cmd=='permissionlist' for cmd,_ in self.q.calls),1)

    def test_next_preview_reads_changed_description(self):
        self.template['channels'][1]['description']='Wanted description'
        workflow=self.workflow();first=workflow.preview()
        self.assertTrue(first['channel_edits'])
        self.q.info['2']['channel_description']='Wanted description'
        self.q.calls.clear()
        second=workflow.preview()
        self.assertFalse(second['channel_edits'])
        self.assertTrue(any(cmd=='channelinfo' for cmd,_ in self.q.calls))
