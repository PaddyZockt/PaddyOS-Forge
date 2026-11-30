"""Opt-in GUI acceptance with an in-memory Query server, never real credentials."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import manager
from services import Target
from template_model import paddy
from test_full_setup import FullFake

@unittest.skipUnless(os.environ.get('TSFORGE_GUI_TESTS')=='1','Opt-in display test')
class DesktopWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.patch=patch.object(manager,'DATA',Path(self.tmp.name));self.patch.start()
        class Server(FullFake):
            def run(self,command,**fields):
                if command=='use':return [dict(sid='1')]
                return super().run(command,**fields)
            def close(self):pass
        self.q=Server(blank=True)
        self.query_patch=patch.object(manager,'Query',lambda *a,**kw:self.q);self.query_patch.start()
        self.app=manager.Manager();self.errors=[]
        self.app.report_callback_exception=lambda *args:self.errors.append(str(args))
        self.app.dialogs.showerror=lambda *a,**kw:self.errors.append(str(a))
        self.answer=True;self.app.dialogs.askyesno=lambda *a,**kw:self.answer
        self.app.update()
    def tearDown(self):
        for job in self.app.tk.call('after','info'):self.app.after_cancel(job)
        self.app.destroy();self.query_patch.stop();self.patch.stop();self.tmp.cleanup()
    def wait(self):
        end=time.monotonic()+10
        while self.app.running and time.monotonic()<end:self.app.update();time.sleep(.01)
        if getattr(self.app,'worker_thread',None):self.app.worker_thread.join(timeout=2)
        self.app.update();self.assertFalse(self.app.running);self.assertFalse(self.errors)
    def prepare(self):
        self.app.host.set('test');self.app.password.set('not-a-production-password')
        self.app.active_template=paddy();self.app.owner_target=Target('test',10022,1);self.app.protected_ids=('6',)
        self.app.show_setup_plan();self.wait()
        self.assertEqual(self.app.plan[1]['format'],'teamspeak-forge-full-setup/v1')
    def check_complete_paddy_setup_from_ui_including_dry_run(self):
        self.prepare();self.app.dry.set(True);self.app.apply_setup();self.wait();self.assertFalse(self.q.writes)
        self.app.dry.set(False);self.answer=False;self.app.apply_setup();self.wait();self.assertFalse(self.q.writes)
        self.answer=True;self.app.keep_sync.set(True);self.app.apply_setup();self.wait()
        self.assertIn('Fertig',self.app.progress_label.cget('text'));self.assertEqual(float(self.app.progress.cget('value')),100)
        self.assertEqual(self.q.server_name,paddy()['server_name']);self.assertTrue(self.app.sync_enabled.get())
        self.assertIsNotNone(self.app.sync_context)
        self.assertTrue(list(Path(self.tmp.name).glob('backups/pre_full_setup_*.json')))
    def check_language_theme_and_management_dialog_open(self):
        self.app.lang_choice.set('English');self.app.change_language()
        self.app.theme_choice.set('Light');self.app.change_theme();self.app.update()
        self.assertEqual((self.app.language,self.app.mode),('en','light'))
        self.app.manage();self.app.update();self.assertFalse(self.errors)
        self.assertFalse(self.app.sync_enabled.get())
        self.app.lang_choice.set('Deutsch');self.app.change_language()
    def check_connect_selects_owner_group(self):
        self.app.host.set('test');self.app.password.set('not-a-production-password')
        self.app.connect_server();self.wait()
        self.assertEqual(self.app.protected_ids,('6',));self.assertIn('Verbunden',self.app.connection_text.get())
        for page in self.app.pages:self.app.show_page(page);self.app.update()
        for step in range(4):self.app.show_step(step);self.app.update()
        self.assertNotIn('not-a-production-password',(Path(self.tmp.name)/'preferences.json').read_text(encoding='utf-8'))
    def check_dry_run_prevents_live_background_changes_after_setup(self):
        self.prepare();self.app.dry.set(False);self.app.keep_sync.set(True);self.app.apply_setup();self.wait()
        from rights import JOIN
        private=next(g['sgid'] for g in self.q.groups if g['name']=='Private Access')
        channel=next(c['cid'] for c in self.q.channels if c['channel_name']=='▸ Private Lobby')
        self.q.members[private].append('101');self.q.members['8'].remove('101')
        self.app.dry.set(True);before=len(self.q.writes)
        self.app.refresh_policy_sync();self.app.update();self.assertEqual(len(self.q.writes),before)
        self.app.dry.set(False);self.app.refresh_policy_sync();self.wait()
        self.assertEqual(self.q.ccp[(channel,'101')][JOIN]['value'],1)

    def check_update_button_asks_before_doing_anything(self):
        release=dict(version='99.0.0',notes='Neu',url='x',sha256='0'*64,size=1)
        self.app.on_update_event(('checked',release))
        self.assertIn('99.0.0',self.app.update_button.cget('text'))
        self.assertFalse(self.app.update_busy)
        with patch('update_ui.webbrowser.open') as browser,patch('update_ui.updater.download') as download:
            self.answer=False;self.app.update_click()
            browser.assert_not_called();download.assert_not_called()
            # Aus dem Quellcode gestartet: nur die Download-Seite, kein Selbstumbau.
            self.answer=True;self.app.update_click()
            browser.assert_called_once();download.assert_not_called()
            self.app.running=True;self.app.dialogs.showinfo=lambda *a,**kw:None
            self.app.update_click();browser.assert_called_once();self.app.running=False
        self.app.on_update_event(('checked',None))
        self.assertIsNone(self.app.update_release)

    def test_full_desktop_acceptance(self):
        self.check_update_button_asks_before_doing_anything()
        self.check_language_theme_and_management_dialog_open()
        self.check_connect_selects_owner_group()
        self.check_complete_paddy_setup_from_ui_including_dry_run()
        self.check_dry_run_prevents_live_background_changes_after_setup()
