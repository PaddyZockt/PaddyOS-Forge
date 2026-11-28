import unittest
import test_safety
from query import response_rows
from test_rights import RightsFake,policy
from rights import collect

class QueryContextTests(unittest.TestCase):
    def test_context_echo_not_member(self):
        self.assertEqual(response_rows('sgid=6\ncldbid=42','servergroupclientlist',dict(sgid='6')),[dict(cldbid='42')])
    def test_context_echo_for_empty_group(self):
        self.assertEqual(response_rows('sgid=9','servergroupclientlist',dict(sgid='9')),[])
    def test_malformed_extra_fields_not_dropped(self):
        out=response_rows('sgid=6 unexpected=1','servergroupclientlist',dict(sgid='6'))
        self.assertEqual(len(out),1)
    def test_wrong_group_not_dropped(self):
        self.assertEqual(response_rows('sgid=99','servergroupclientlist',dict(sgid='6')),[dict(sgid='99')])
    def test_permission_context_only_is_not_permission(self):
        self.assertEqual(response_rows('cid=4 cldbid=42\npermid=1 permvalue=0','channelclientpermlist',dict(cid='4',cldbid='42')),
                         [dict(permid='1',permvalue='0')])
    def test_valid_permission_target_fields_kept(self):
        out=response_rows('cid=4 cldbid=42 permid=1 permvalue=1','channelclientpermlist',dict(cid='4',cldbid='42'))
        self.assertEqual(out[0]['permvalue'],'1')
    def test_joined_echo_and_members(self):
        q=test_safety.Transport().make([b'serveradmin@9987(1):online>servergroupclientlist sgid=6 cldbid=42|cldbid=43\nerror id=0 msg=ok\n'])
        self.assertEqual(q.run('servergroupclientlist',sgid='6'),[dict(cldbid='42'),dict(cldbid='43')])
    def test_isolated_context_end_to_end(self):
        q=test_safety.Transport().make([b'sgid=6\ncldbid=42\nerror id=0 msg=ok\n'])
        self.assertEqual(q.run('servergroupclientlist',sgid='6'),[dict(cldbid='42')])
    def test_invalid_membership_still_aborts_with_group_context(self):
        q=RightsFake();original=q.run
        def run(cmd,**fields):
            if cmd=='servergroupclientlist' and str(fields['sgid'])=='6':return [dict(sgid='6',unexpected='1')]
            return original(cmd,**fields)
        q.run=run
        with self.assertRaisesRegex(ValueError,'SGID 6; Antwortfelder: sgid, unexpected'):collect(q,policy(),['6'])
        self.assertFalse(q.writes)
    def test_client_database_echo_removed(self):
        q=test_safety.Transport().make([b'start=0 duration=100\ncldbid=42 client_unique_identifier=abc\nerror id=0 msg=ok\n'])
        self.assertEqual(q.run('clientdblist',start=0,duration=100),[dict(cldbid='42',client_unique_identifier='abc')])
    def test_invalid_client_row_not_silently_discarded(self):
        self.assertEqual(response_rows('start=0 duration=100 unknown=1','clientdblist',dict(start=0,duration=100)),[dict(start='0',duration='100',unknown='1')])
    def test_read_trace_has_field_names_only(self):
        q=test_safety.Transport().make([b'cldbid=42 client_unique_identifier=PRIVATE_UID client_nickname=PRIVATE_NAME\nerror id=0 msg=ok\n'])
        q.run('clientdblist',start=0,duration=100)
        import json
        text=json.dumps(q.diagnostic_trace)
        self.assertNotIn('PRIVATE_UID',text);self.assertNotIn('PRIVATE_NAME',text)
        self.assertIn('client_unique_identifier',text)
    def test_protocol_error_trace_has_code_but_no_remote_message(self):
        q=test_safety.Transport().make([b'error id=2568 msg=PRIVATE_ERROR\n'])
        from query import QueryError
        with self.assertRaises(QueryError):q.run('clientdblist',start=0,duration=100)
        import json
        self.assertEqual(q.diagnostic_trace[-1]['error_code'],2568)
        self.assertNotIn('PRIVATE_ERROR',json.dumps(q.diagnostic_trace))

    def test_channel_group_context_from_report_is_removed(self):
        raw='cgid=5\ncgid=5 permid=86 permvalue=100 permnegated=0 permskip=0|cgid=5 permid=133 permvalue=100 permnegated=0 permskip=0'
        out=response_rows(raw,'channelgrouppermlist',dict(cgid='5'))
        self.assertEqual(len(out),2)
        self.assertTrue(all('permid' in row for row in out))
    def test_channel_group_malformed_record_is_not_hidden(self):
        out=response_rows('cgid=5 unknown=1','channelgrouppermlist',dict(cgid='5'))
        self.assertEqual(out,[dict(cgid='5',unknown='1')])
    def test_channel_group_other_context_is_not_hidden(self):
        self.assertEqual(response_rows('cgid=9','channelgrouppermlist',dict(cgid='5')),[dict(cgid='9')])
