import unittest
from copy import deepcopy
from ui_base import analyze, export_report

class DiagnosisTests(unittest.TestCase):
    def report(self, flag='0'):
        return dict(groups=dict(ok=True,data=[dict(sgid='6',name='Server Admin',type='1')]),
                    channels=dict(ok=True,data=[dict(cid='4',channel_name='» Gateway «')]),
                    channel_details={'4':dict(name='» Gateway «',info=dict(ok=True,data=[dict(channel_flag_default=flag)]),permissions=dict(ok=True,data=[]))})
    def test_gateway_not_default(self):
        self.assertTrue(any(a=='ABWEICHUNG' and b=='Gateway' for a,b,c in analyze(self.report())))
    def test_gateway_default(self):
        self.assertTrue(any(a=='OK' and b=='Gateway' for a,b,c in analyze(self.report('1'))))
    def test_missing_details_not_safe(self):
        p=self.report();p.pop('channel_details')
        self.assertTrue(any(a=='UNGEPRÜFT' and b=='Gateway' for a,b,c in analyze(p)))
    def test_export_matches_and_preserves(self):
        p=self.report();before=deepcopy(p);out=export_report(p)
        self.assertEqual(before,p)
        self.assertEqual(len(out['findings']),out['summary']['total'])
        self.assertEqual(sum(r['status'] in ('FEHLER','ABWEICHUNG') for r in out['findings']),out['summary']['errors_and_deviations'])
        self.assertFalse(out['summary']['effective_permissions_verified'])
    def test_template_admin_not_regular(self):
        p=self.report();p['groups']['data'][0]['type']='0'
        self.assertIn(('FEHLER','Gruppe','Server Admin fehlt.'),analyze(p))
    def test_catalog_numeric_resolution_only(self):
        p=self.report();p['channel_details']['4']['permissions']['data']=[dict(permid='999',permvalue='75')]
        self.assertFalse(any(b=='Konfigurierte Rechte' for a,b,c in analyze(p)))
        p['permission_catalog']=dict(ok=True,data=[dict(permid='999',permname='i_channel_needed_join_power')])
        self.assertTrue(any(b=='Konfigurierte Rechte' and '75' in c for a,b,c in analyze(p)))
