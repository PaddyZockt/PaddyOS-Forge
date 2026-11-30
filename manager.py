"""Windows desktop entrypoint. All network work runs on one background worker."""
import json
import os
import queue
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from ui_base import Manager as Base
from desktop_ui import Desktop, Preferences, DialogProxy, localize_window, ASSETS
from wizard_ui import Wizard
from update_ui import Updates
import updater
from wizard_model import ProgressQuery, describe_write, total_changes, format_duration
from version import APP_NAME, VERSION
import theme
from error_report import report as failure_diagnostics
from native_policy import analyze_native
from full_setup import TemplateSetupWorkflow
from copy import deepcopy
from management import ManagementWorkflow, GROUP_PERMISSIONS, CHANNEL_PERMISSIONS
from diagnostics import fetch_live
from template_model import example, paddy, loads, dumps, AI_PROMPT
from rights import RightsWorkflow
from services import digest
from query import Query
from host_trust import HostTrust
from services import Target, Audit, Workflows, SetupFailure, inventory
from backup_core import load_snapshot

DATA=Path(os.environ.get('LOCALAPPDATA',str(Path.home()))) / 'PaddyZocktNetworkManager'

class Manager(Updates,Wizard,Desktop,Base):
    def __init__(self):
        DATA.mkdir(parents=True,exist_ok=True)
        self.audit=Audit(DATA/'audit.jsonl')
        self.host_trust=HostTrust(DATA/'trusted_hosts.json')
        self.closing=threading.Event()
        self.preferences=Preferences(DATA/'preferences.json')
        self.active_template=example()
        saved=self.preferences.data.get('template')
        if saved:
            try:
                from template_model import validate
                self.active_template=validate(saved)
            except (ValueError,TypeError,KeyError):pass
        self.plan=None;self.rights_plan=None;self.owner_target=None;self.protected_ids=();self.sync_context=None
        super().__init__()
        self.title(f'{APP_NAME} · {VERSION} · Entwicklungsfassung')
        width=min(1180,self.winfo_screenwidth()-48);height=min(860,self.winfo_screenheight()-100)
        self.geometry(f'{width}x{height}')
        self.minsize(min(980,width),min(700,height))
        try:self.iconbitmap(str(ASSETS/'paddyos.ico'))
        except tk.TclError:pass
        self.protocol('WM_DELETE_WINDOW',self.close_application)
        self.failure_report=None
        self.after(15000,self.refresh_dashboard)
        self.after(60000,self.refresh_policy_sync)
        self.status.set('Bereit. Verbinde dich zuerst mit deinem Server.')
        theme.style_titlebar(self,theme.palette(self.mode))
        self.init_updates()

    def _ui(self):
        self.build_desktop()
        self.dialogs=DialogProxy(self,messagebox)
        self.input_dialogs=DialogProxy(self,simpledialog)

    def check_native(self):
        result=analyze_native(self.active_template)
        if self.language=='de':
            title='Native Rechte · Kompatibilitätsprüfung'
            message=('Die Zugangsgruppen passen in eine native Join-Power-Rangfolge.' if result['compatible_join_ladder'] else
                     'Diese Vorlage passt nicht exakt in eine einzelne Join-Power-Rangfolge. Die Zugänge werden nicht automatisch erweitert.')
        else:
            title='Native permissions · compatibility review'
            message=('Access sets fit a native join-power ladder.' if result['compatible_join_ladder'] else
                     'This template does not fit a single join-power ladder. Access will not be broadened automatically.')
        self.text_window(title,message+'\n\n'+json.dumps(result,ensure_ascii=False,indent=2))

    def connection(self):
        args=self.credentials()
        pin=self.fingerprint.get().strip()
        return args,pin,Target(args[0],args[1],args[2])

    def launch(self,job,done):
        if self.running: return
        try: args,pin,target=self.connection()
        except Exception as exc:
            self.dialogs.showerror('Verbindung',str(exc)); return
        from copy import deepcopy
        selected_template=deepcopy(self.active_template)
        self.running=True
        self.dry_control.configure(state='disabled');self.connect_button.configure(state='disabled')
        self.status.set('Arbeite …')
        def worker():
            q=None;outcome=[]
            try:
                q=Query(args[0],args[1],args[3],args[4],fingerprint=pin or None,
                        trust_handler=lambda h,p,k,f:self.host_trust.verify(h,p,k,f,self.confirm_host))
                q.run('use',sid=args[2])
                q.tune_throttle()
                result=job(q,Workflows(q,target,self.audit,selected_template))
                outcome.append(('callback',(done,result)))
            except SetupFailure as exc:
                outcome.append(('diagnostic_report',failure_diagnostics(exc,q,VERSION)))
                outcome.append(('setup_failed',(str(exc.backup),exc.describe())))
            except Exception as exc:
                outcome.append(('diagnostic_report',failure_diagnostics(exc,q,VERSION)))
                outcome.append(('failure',f'{type(exc).__name__}: {exc}'))
            finally:
                if q:
                    try:q.close()
                    except Exception as exc:
                        outcome=[('diagnostic_report',failure_diagnostics(exc,q,VERSION)),('failure','Connection close failed after operation; reconnect and verify the result.')]
            for event in outcome:self.events.put(event)
        self.worker_thread=threading.Thread(target=worker,daemon=True)
        self.worker_thread.start()

    def updates_folder(self):return DATA/'updates'

    def close_application(self):
        if self.running or (getattr(self,'worker_thread',None) is not None and self.worker_thread.is_alive()):
            self.dialogs.showinfo('Vorgang läuft','Please wait for the operation to finish.' if self.language=='en' else 'Bitte den laufenden Vorgang zuerst abschließen lassen.');return
        self.closing.set()
        self.destroy()

    def confirm_host(self,host,port,key_type,fingerprint):
        reply={'event':threading.Event(),'accepted':False}
        self.events.put(('host_confirmation',(host,port,key_type,fingerprint,reply)))
        deadline=time.monotonic()+300
        while not self.closing.is_set() and time.monotonic()<deadline:
            if reply['event'].wait(.2): return reply['accepted']
        return False

    def poll(self):
        try:
            while True:
                kind,payload=self.events.get_nowait()
                if kind=='host_confirmation':
                    host,port,key_type,fingerprint,reply=payload
                    try:
                        reply['accepted']=self.dialogs.askyesno('Unbekannter SSH-Server',
                            f'Erste Verbindung zu {host}:{port}\nSchlüsseltyp: {key_type}\n\nFingerprint:\n{fingerprint}\n\n'
                            'Dieser Server ist noch nicht gespeichert. Beim ersten Verbinden ist seine Identität noch nicht unabhängig bestätigt.\n'
                            'Vergleiche den Fingerprint nach Möglichkeit mit deinem Server.\n\n'
                            'Verbindung zulassen und diesen Schlüssel für künftige Verbindungen merken?',
                            default='no',parent=self)
                    finally:
                        reply['event'].set()
                elif kind=='callback':
                    self.running=False
                    self.dry_control.configure(state='normal');self.connect_button.configure(state='normal')
                    fn,result=payload
                    try: fn(result)
                    except Exception as exc: self.dialogs.showerror('Anzeige',str(exc))
                elif kind=='progress':
                    if self.running:self.status.set(payload);self.on_reading(payload)
                elif kind=='change':
                    self.on_change(*payload)
                elif kind=='update':
                    self.on_update_event(payload)
                    if self.closing.is_set():return
                elif kind=='diagnostic_report':
                    self.failure_report=payload
                elif kind=='failure':
                    self.sync_enabled.set(False)
                    self.running=False; self.dry_control.configure(state='normal'); self.connect_button.configure(state='normal'); self.status.set('Vorgang fehlgeschlagen')
                    self.finish_progress(False,'Vorgang fehlgeschlagen')
                    self.dialogs.showerror('Fehler',payload)
                elif kind=='setup_failed':
                    self.sync_enabled.set(False)
                    self.running=False
                    self.dry_control.configure(state='normal');self.connect_button.configure(state='normal')
                    self.status.set('Setup fehlgeschlagen · Teiländerungen möglich')
                    self.finish_progress(False,'Setup fehlgeschlagen · Teiländerungen möglich')
                    backup,details=payload
                    if self.dialogs.askyesno('Konfigurationsänderung fehlgeschlagen','Teiländerungen können vorhanden sein.\n'+details+'\nBackup: '+backup+'\n\nWiederherstellung vorbereiten? Es folgt eine gesonderte Bestätigung.'):
                        self.restore(backup)
        except queue.Empty: pass
        self.after(150,self.poll)

    def text_window(self,title,text):
        win=tk.Toplevel(self); win.title(self.tr(title)); win.geometry('940x580')
        box=tk.Text(win,wrap='word'); box.pack(fill='both',expand=True)
        box.insert('1.0',self.tr(text)); box.configure(state='disabled')
        localize_window(self,win)

    def full_diagnosis(self):
        def job(q,w):
            # Reuse the already verified connection; preserve all v0.2 detail reads.
            return fetch_live(None,None,w.target.sid,None,None,lambda msg:self.events.put(('progress',msg)),connection=q)
        self.launch(job,self.display)

    def start_live(self):
        # Fast read-only dashboard; full legacy security diagnosis remains available below.
        def job(q,w):
            def block(cmd):
                try: return dict(ok=True,data=q.run(cmd))
                except Exception as exc: return dict(ok=False,error=type(exc).__name__)
            return dict(serverinfo=block('serverinfo'),groups=block('servergrouplist'),channels=block('channellist'),
                        clients=block('clientlist'),read_only=True,generated_at=datetime.now().isoformat())
        self.launch(job,self.display)

    def refresh_dashboard(self):
        if self.auto.get() and not self.running and self.password.get(): self.start_live()
        self.after(15000,self.refresh_dashboard)

    def start_backup(self):
        if self.running: return
        path=filedialog.asksaveasfilename(title='Snapshot sichern (sensible Daten)',defaultextension='.json',
                 initialfile='snapshot_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.json')
        if path: self.launch(lambda q,w:w.backup(path),lambda r:self.status.set('Backup gespeichert und Rücklesen geprüft.'))

    def with_owner_groups(self,callback):
        if self.running:return
        try:_,_,target=self.connection()
        except Exception as exc:self.dialogs.showerror('Verbindung',str(exc));return
        if self.owner_target==target and self.protected_ids:callback();return
        def select(state):
            choices='\n'.join(str(g['sgid'])+' — '+g['name'] for g in state['groups'] if str(g['type'])=='1')
            raw=self.input_dialogs.askstring('Bestehende Ownergruppen schützen',
                'Welche regulären Gruppen-IDs gehören den bestehenden Ownern?\nMindestens eine ID, mehrere mit Komma trennen.\n\n'+choices,parent=self)
            if raw is None:return
            ids=[i.strip() for i in raw.split(',')]
            if not ids or any(not i.isdigit() or int(i)<1 for i in ids):self.dialogs.showerror('Ownergruppen','Ungültige IDs.');return
            self.owner_target=target;self.protected_ids=tuple(sorted(set(ids),key=int));callback()
        self.launch(lambda q,w:inventory(q),select)

    def show_setup_plan(self):
        self.with_owner_groups(self._preview_full_setup)

    def _preview_full_setup(self):
        protected=self.protected_ids
        def done(result):
            target,plan=result;self.plan=(target,plan)
            self.preview_seconds=time.monotonic()-getattr(self,'preview_started',time.monotonic())
            self.finish_progress(True,f'Vorschau fertig: {total_changes(plan)} Änderungen, {len(plan["blockers"])} Blocker.')
            self.refresh_wizard()
            self.status.set('Vorschau erstellt. Vor Ausführung wird erneut validiert.')
        self.launch(lambda q,w:(w.target,TemplateSetupWorkflow(q,w.target,self.audit,w.template,protected,lambda msg:self.events.put(('progress',msg))).preview()),done)

    def apply_setup(self):
        if self.running:return
        if not self.plan:self.dialogs.showinfo('Setup','Zuerst eine Vorschau erstellen.');return
        try:_,_,target=self.connection()
        except Exception as exc:self.dialogs.showerror('Verbindung',str(exc));return
        plan=self.plan[1]
        if target!=self.plan[0] or plan.get('template_sha256')!=digest(self.active_template):
            self.dialogs.showerror('Ziel geändert','Neue Vorschau erstellen.');return
        if plan['blockers']:self.dialogs.showerror('Setup','\n'.join(plan['blockers']));return
        dry=self.dry.get();confirmation='';ack=False;keep_sync=bool(self.keep_sync.get())
        total=total_changes(plan)
        if not dry:
            needs_sync=plan['requires_continuous_sync']
            english=self.language=='en'
            message=(f'{target.host}:{target.port} · Server {target.sid}\n\n'
                +(f'{total} changes will be applied after a verified backup. Existing channels and groups are not deleted.'
                  if english else f'{total} Änderungen werden nach einem geprüften Backup angewendet. Vorhandene Channels und Gruppen werden nicht gelöscht.'))
            if needs_sync:
                message+='\n\n'+(('Role changes are synced while Forge stays open.' if english else 'Rollenwechsel werden abgeglichen, solange Forge geöffnet bleibt.') if keep_sync else
                    ('Later role changes only take effect after another sync. No server service is installed.' if english else
                     'Spätere Rollenwechsel wirken erst nach einem erneuten Abgleich. Es wird kein Serverdienst installiert.'))
            if not self.dialogs.askyesno('Setup bestätigen',message+'\n\n'+self.tr('Jetzt wirklich einrichten?'),default='no',parent=self):return
            ack=needs_sync;confirmation=f'SETUP {target.host}:{target.port}/{target.sid}'
        backup=DATA/'backups'/('pre_full_setup_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.json');backup.parent.mkdir(exist_ok=True)
        template=deepcopy(self.active_template);protected=tuple(plan['protected_ids']);started=time.monotonic()
        def done(result):
            if dry:
                self.finish_progress(True,'Testlauf erfolgreich: nichts wurde geändert.')
                self.result_label.configure(text=self.tr('Testlauf erfolgreich: nichts wurde geändert.'))
                self.status.set('Dry-Run erfolgreich.');return
            self.plan=None;self.rights_plan=(target,result['plan']['projected_rights'],protected,template)
            if result['requires_continuous_sync'] and keep_sync:
                self.sync_context=dict(target=target,template=template,protected=protected,uid=result['plan']['server_uid'])
                self.sync_enabled_snapshot=True;self.sync_enabled.set(True)
            text=f'Fertig: {result["applied"]} Änderungen in {format_duration(time.monotonic()-started)}, eingestellte Werte geprüft.'
            self.finish_progress(True,text,complete=True);self.finished=True;self.refresh_wizard()
            self.result_label.configure(text=self.tr(text+' Bitte kurz im TeamSpeak ansehen.'))
            self.status.set('Setup erfolgreich, Soll-Ist-Abschlussprüfung bestanden.')
        self.result_label.configure(text='')
        def job(q,w):
            ProgressQuery(q,lambda command,fields,counts:self.events.put(('change',(describe_write(command,fields),counts))))
            return TemplateSetupWorkflow(q,w.target,self.audit,w.template,protected,lambda msg:self.events.put(('progress',msg))).apply(plan,backup,confirmation,dry,ack)
        self.progress_state=None if dry else dict(done=0,total=total,started=time.monotonic())
        self.busy(True,'Server wird gelesen')
        self.log_line('Testlauf …' if dry else 'Einrichtung gestartet …')
        self.launch(job,done)

    def toggle_policy_sync(self):
        self.sync_enabled_snapshot=self.sync_enabled.get()
        if not self.sync_enabled_snapshot:return
        if self.sync_context is not None:return
        self.sync_enabled.set(False);self.sync_enabled_snapshot=False
        def prepare():
            protected=self.protected_ids
            def done(result):
                target,template,plan=result
                if plan['blockers']:self.dialogs.showerror('Setup','\n'.join(plan['blockers']));return
                message=('Reconcile this template while Forge is open and connected. Closing Forge stops reconciliation. A verified backup is created before each changing reconciliation. Type SYNC to approve.' if self.language=='en' else
                    'Diese Vorlage wird abgeglichen, solange Forge geöffnet und verbunden ist. Schließen stoppt den Abgleich. Vor jedem ändernden Abgleich wird ein geprüftes Backup erstellt. Zur Bestätigung SYNC eingeben.')
                self.text_window('Rechte-Vorschau · keine Serveränderung',json.dumps(plan,ensure_ascii=False,indent=2))
                answer=self.input_dialogs.askstring('Setup bestätigen',f'{target.host}:{target.port} · Server {target.sid}\n\n'+message,parent=self)
                if answer!='SYNC':return
                self.sync_context=dict(target=target,template=template,protected=protected,uid=plan['server_uid'])
                self.sync_enabled_snapshot=True;self.sync_enabled.set(True)
                self.rights_plan=(target,plan,protected,template)
            self.launch(lambda q,w:(w.target,w.template,RightsWorkflow(q,w.target,self.audit,w.template,protected).preview()),done)
        self.with_owner_groups(prepare)

    def refresh_policy_sync(self):
        self.after(60000,self.refresh_policy_sync)
        context=self.sync_context
        if not self.sync_enabled.get() or not context or self.running or self.closing.is_set() or self.dry.get():return
        try:
            _,_,target=self.connection()
            if target!=context['target'] or digest(self.active_template)!=digest(context['template']):
                self.sync_enabled.set(False);return
        except Exception:
            self.sync_enabled.set(False);return
        backup=DATA/'backups'/('pre_sync_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.json');backup.parent.mkdir(exist_ok=True)
        def job(q,w):
            rw=RightsWorkflow(q,w.target,self.audit,context['template'],context['protected'])
            plan=rw.preview()
            if plan['server_uid']!=context['uid']:raise ValueError('Server identity changed; reconciliation stopped.')
            if not plan['operations']:return dict(applied=0)
            if not self.sync_enabled_snapshot or self.closing.is_set():return dict(applied=0)
            return rw.apply(plan,backup,f'RIGHTS {target.host}:{target.port}/{target.sid}',False)
        self.sync_enabled_snapshot=True
        self.launch(job,lambda result:self.status.set(('Sync: '+str(result.get('applied',0))+' changes') if self.language=='en' else 'Abgleich: '+str(result.get('applied',0))+' Änderungen'))

    def restore(self,path=None):
        if self.running: return
        if self.dry.get():
            self.dialogs.showinfo('Dry-Run','Restore gesperrt. Backup mit „Backup prüfen“ prüfen.'); return
        path=path or filedialog.askopenfilename(title='Snapshot wiederherstellen',filetypes=[('JSON','*.json')])
        if not path: return
        try:
            load_snapshot(path); _,_,t=self.connection()
        except Exception as exc: self.dialogs.showerror('Backup',str(exc)); return
        self.sync_enabled.set(False);self.sync_enabled_snapshot=False;self.sync_context=None
        phrase=f'RESTORE {t.host}:{t.port}/{t.sid}'
        text=self.input_dialogs.askstring('Backup wiederherstellen',
            f'Ziel: {t.host}:{t.port} · Server {t.sid}\n'
            'Ersetzt die Serverkonfiguration und kann Clients trennen.\n'
            'Dateien/Icons sind nicht enthalten. Rettungs-Backup wird erstellt.\n\n'
            'Zur Bestätigung RESTORE eingeben:',parent=self)
        if text!='RESTORE': return
        self.launch(lambda q,w:w.restore(path,phrase),lambda r:self.status.set('Restore beantwortet, Identität geprüft. Vollständige Diagnose erneut ausführen.'))

    def show_inventory(self):
        def job(q,w):
            state=inventory(q)
            state['online_clients']=q.run('clientlist')
            state['database_clients_first_100']=q.run('clientdblist',start=0,duration=100)
            return state
        self.launch(job,lambda r:self.text_window('Verwaltung · Bestandsansicht',json.dumps(r,ensure_ascii=False,indent=2)))

    def manage(self):
        if self.running:return
        win=tk.Toplevel(self);win.title(self.tr('Verwaltung …'));win.geometry('800x620')
        operations={self.tr(k):v for k,v in {
            'Gruppe anlegen':'group_create','Gruppe löschen':'group_delete',
            'Channel anlegen':'channel_create','Channel bearbeiten':'channel_edit','Channel löschen':'channel_delete',
            'Gruppenrecht setzen':'group_permission','Channelrecht setzen':'channel_permission'}.items()}
        choice=tk.StringVar(value=next(iter(operations)));values={key:tk.StringVar(value='0' if key in ('parent','value') else '') for key in ('name','id','parent','description','permission','value')}
        state={'plan':None}
        frame=ttk.Frame(win,padding=20);frame.pack(fill='both',expand=True)
        ttk.Label(frame,text=self.tr('Änderungen zuerst prüfen. Löschen nur leerer Objekte; Backup vor jeder Live-Änderung.'),wraplength=720).pack(anchor='w',pady=(0,12))
        select=ttk.Combobox(frame,textvariable=choice,values=list(operations),state='readonly');select.pack(fill='x',pady=8)
        fields=ttk.Frame(frame);fields.pack(fill='x');widgets={}
        for index,(key,label) in enumerate([('name','Name'),('id','Objekt-ID'),('parent','Eltern-Channel-ID (0 = oberste Ebene)'),('description','Beschreibung'),('permission','Berechtigung'),('value','Wert')]):
            ttk.Label(fields,text=self.tr(label)).grid(row=index,column=0,sticky='w',padx=(0,12),pady=5)
            widget=ttk.Combobox(fields,textvariable=values[key],state='readonly') if key=='permission' else ttk.Entry(fields,textvariable=values[key])
            widget.grid(row=index,column=1,sticky='ew',pady=5);widgets[key]=widget
        fields.columnconfigure(1,weight=1)
        result=tk.Text(frame,height=9,wrap='word');result.pack(fill='both',expand=True,pady=12);result.configure(state='disabled')
        def message(value):
            result.configure(state='normal');result.delete('1.0','end');result.insert('1.0',value);result.configure(state='disabled')
        def request():
            operation=operations[choice.get()]
            active={'group_create':('name',),'group_delete':('id',),'channel_create':('name','parent','description'),
                    'channel_edit':('id','name','description'),'channel_delete':('id',),
                    'group_permission':('id','permission','value'),'channel_permission':('id','permission','value')}[operation]
            fields={key:values[key].get() for key in active}
            if 'value' in fields:fields['value']=int(fields['value'])
            return operation,fields
        def invalidate(*args):
            state['plan']=None;apply.configure(state='disabled')
        def update(event=None):
            invalidate()
            operation=operations[choice.get()]
            active={'group_create':('name',),'group_delete':('id',),'channel_create':('name','parent','description'),
                    'channel_edit':('id','name','description'),'channel_delete':('id',),
                    'group_permission':('id','permission','value'),'channel_permission':('id','permission','value')}[operation]
            for key,w in widgets.items():w.configure(state=('readonly' if key=='permission' else 'normal') if key in active else 'disabled')
            allowed=sorted(GROUP_PERMISSIONS if operation=='group_permission' else CHANNEL_PERMISSIONS)
            widgets['permission'].configure(values=allowed)
            if values['permission'].get() not in allowed:values['permission'].set(allowed[0])
        def preview():
            if self.running:return
            try:operation,fields=request()
            except Exception as exc:self.dialogs.showerror('Fehler',str(exc),parent=win);return
            def done(plan):
                if not win.winfo_exists():return
                try:unchanged=request()==(operation,fields)
                except ValueError:unchanged=False
                if not unchanged:return
                state['plan']=plan;message(json.dumps(plan,ensure_ascii=False,indent=2));apply.configure(state='normal')
            self.launch(lambda q,w:ManagementWorkflow(q,w.target,self.audit).preview(operation,fields),done)
        def execute():
            if self.running or state['plan'] is None:return
            plan=state['plan'];dry=self.dry.get()
            try:
                _,_,target=self.connection()
                if dict(host=target.host,port=target.port,sid=target.sid)!=plan['target']:raise ValueError('Target changed. Create a new preview.')
            except Exception as exc:self.dialogs.showerror('Fehler',str(exc),parent=win);return
            keyword='DELETE' if plan['operation'].endswith('_delete') else 'APPLY';confirmation=''
            if not dry:
                context=plan['context'];obj=context.get('channel',{}).get('name') or context.get('group',{}).get('group',{}).get('name') or plan['request'].get('name','')
                answer=self.input_dialogs.askstring(self.tr('Änderung bestätigen'),
                    f"{target.host}:{target.port} · Server {target.sid}\n{plan['operation']} · {obj}\n\n{self.tr('Zur Bestätigung eingeben:')} {keyword}",parent=win)
                if answer!=keyword:return
                confirmation=f'{keyword} {target.host}:{target.port}/{target.sid}'
            backup=DATA/'backups'/('pre_management_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.json');backup.parent.mkdir(exist_ok=True)
            def done(output):
                if win.winfo_exists():message(json.dumps(output,ensure_ascii=False,indent=2));invalidate()
            self.launch(lambda q,w:ManagementWorkflow(q,w.target,self.audit).apply(plan,backup,confirmation,dry),done)
        buttons=ttk.Frame(frame);buttons.pack(fill='x')
        ttk.Button(buttons,text=self.tr('Prüfen / Vorschau'),command=preview).pack(side='left',padx=(0,8))
        apply=ttk.Button(buttons,text=self.tr('Anwenden / Dry-Run'),command=execute,state='disabled');apply.pack(side='left')
        for value in values.values():value.trace_add('write',invalidate)
        select.bind('<<ComboboxSelected>>',update);update();localize_window(self,win)

    def template_editor(self):
        if self.running:
            self.dialogs.showinfo('Vorgang läuft','Vorlagen nach Abschluss des laufenden Vorgangs bearbeiten.'); return
        win=tk.Toplevel(self); win.title('Vorlagen / KI-Import'); win.geometry('1000x760')
        ttk.Label(win,text='Aktiv: '+self.active_template['name']).pack(anchor='w',padx=10,pady=6)
        ttk.Label(win,text=self.tr('JSON bearbeiten oder KI-Antwort einfügen. Import allein verändert keinen Server.')).pack(anchor='w',padx=10)
        box=tk.Text(win,wrap='none',undo=True); box.pack(fill='both',expand=True,padx=10,pady=6)
        box.insert('1.0',dumps(self.active_template))
        def show(t):
            box.delete('1.0','end'); box.insert('1.0',dumps(t))
        def parse(): return loads(box.get('1.0','end-1c'))
        def preview(t):
            from template_model import pending_settings
            lines=['Vorlage: '+t['name'],'Gruppen: '+', '.join(t['groups']),'Channels:']
            depth={}
            for c in t['channels']:
                depth[c['id']]=depth.get(c.get('parent'),-1)+1
                lines.append('  '*depth[c['id']]+'• '+c['name']+' ['+c.get('access','public')+']'+
                             (' → '+', '.join(c['allowed_groups']) if c.get('allowed_groups') else ''))
            pending=pending_settings(t)
            lines+=['',self.tr('Einstellungen für die vollständige Setup-Vorschau:'),json.dumps(pending,ensure_ascii=False,indent=2),
                    self.tr('Die serverbezogene Setup-Vorschau prüft Schutzregeln und plant die vollständige Einrichtung. Managed-Zugänge benötigen laufenden Abgleich.')]
            self.text_window('Vorlagenvorschau','\n'.join(lines))
        def action(kind):
            try:
                if kind=='import':
                    path=filedialog.askopenfilename(filetypes=[('JSON','*.json')],parent=win)
                    if not path:return
                    from template_model import MAX_BYTES
                    with open(path,'rb') as f: raw=f.read(MAX_BYTES+1)
                    if len(raw)>MAX_BYTES:raise ValueError('Vorlage überschreitet 256 KiB.')
                    show(loads(raw.decode('utf-8-sig'))); return
                t=parse()
                if kind=='preview':preview(t)
                elif kind=='activate':
                    if self.running:raise ValueError('Vorgang läuft; Aktivierung gesperrt.')
                    self.active_template=t; self.plan=None; self.rights_plan=None
                    self.sync_enabled.set(False);self.sync_context=None
                    self.preferences.save(template=t)
                    self.template_name.set(t['name'])
                    self.status.set('Vorlage aktiv: '+t['name']+' · neue Setup-Vorschau erforderlich')
                    self.refresh_wizard()
                    preview(t);win.destroy()
                elif kind=='export':
                    path=filedialog.asksaveasfilename(defaultextension='.json',filetypes=[('JSON','*.json')],parent=win)
                    if path:Path(path).write_text(dumps(t),encoding='utf-8')
            except Exception as exc:self.dialogs.showerror('Vorlage ungültig',str(exc),parent=win)
        row=ttk.Frame(win);row.pack(fill='x',padx=10,pady=6)
        for label,fn in [('Beispiel',lambda:show(example())),('PaddyZockt',lambda:show(paddy())),
                         ('JSON importieren',lambda:action('import')),('Prüfen / Vorschau',lambda:action('preview')),
                         ('Aktivieren',lambda:action('activate')),('JSON exportieren',lambda:action('export'))]:
            ttk.Button(row,text=self.tr(label),command=fn).pack(side='left',padx=3)
        def prompt():
            self.clipboard_clear();self.clipboard_append(AI_PROMPT)
            self.text_window('KI-Prompt · in Zwischenablage kopiert',AI_PROMPT)
        ttk.Button(win,text=self.tr('KI-Prompt anzeigen und kopieren'),command=prompt).pack(pady=6)
        localize_window(self,win)

    def save_failure_report(self):
        if not self.failure_report:
            self.dialogs.showinfo('Fehlerdetails','Noch kein Fehlerbericht vorhanden.');return
        path=filedialog.asksaveasfilename(defaultextension='.json',initialfile='tsforge_error_details.json',filetypes=[('JSON','*.json')])
        if path:
            try:Path(path).write_text(json.dumps(self.failure_report,ensure_ascii=False,indent=2),encoding='utf-8')
            except Exception as exc:self.dialogs.showerror('Speichern fehlgeschlagen',str(exc))

    def save_setup_plan(self):
        if not self.plan:self.dialogs.showinfo('Setup','Zuerst eine Vorschau erstellen.');return
        path=filedialog.asksaveasfilename(defaultextension='.json',initialfile='template_setup_plan.json',filetypes=[('JSON','*.json')])
        if path:
            try:Path(path).write_text(json.dumps(self.plan[1],ensure_ascii=False,indent=2),encoding='utf-8')
            except Exception as exc:self.dialogs.showerror('Speichern fehlgeschlagen',str(exc))

    def save_rights_plan(self):
        if not self.rights_plan:
            self.dialogs.showinfo('Rechteplan','Zuerst Rechte-Vorschau erstellen.');return
        path=filedialog.asksaveasfilename(defaultextension='.json',initialfile='rights_plan.json',filetypes=[('JSON','*.json')])
        if path:
            try:Path(path).write_text(json.dumps(self.rights_plan[1],ensure_ascii=False,indent=2),encoding='utf-8')
            except Exception as exc:self.dialogs.showerror('Speichern fehlgeschlagen',str(exc))

    def preview_rights(self):
        if self.running:return
        try:_,_,target=self.connection()
        except Exception as exc:self.dialogs.showerror('Verbindung',str(exc));return
        if self.owner_target!=target or not self.protected_ids:
            def select(state):
                choices='\n'.join(str(g['sgid'])+' — '+g['name'] for g in state['groups'] if str(g['type'])=='1')
                raw=self.input_dialogs.askstring('Bestehende Ownergruppen schützen',
                    'Welche regulären Gruppen-IDs gehören den bestehenden Ownern?\n'
                    'Diese Gruppen und ihre Mitglieder werden nicht individuell überschrieben.\n'
                    'Mindestens eine ID, mehrere mit Komma trennen.\n\n'+choices,parent=self)
                if raw is None:return
                ids=[i.strip() for i in raw.split(',')]
                if not ids or any(not i.isdigit() or int(i)<1 for i in ids):
                    self.dialogs.showerror('Ownergruppen','Ungültige IDs.');return
                self.owner_target=target;self.protected_ids=tuple(sorted(set(ids),key=int))
                self.preview_rights()
            self.launch(lambda q,w:inventory(q),select);return
        protected=self.protected_ids
        def done(result):
            target,plan,template=result
            self.rights_plan=(target,plan,protected,template)
            self.text_window('Rechte-Vorschau · keine Serveränderung',json.dumps(plan,ensure_ascii=False,indent=2))
            self.status.set('Rechteplan: '+str(len(plan['operations']))+' Änderungen, '+str(len(plan['blockers']))+' Sperrgründe. Wirksamkeitsabnahme offen.')
        self.status.set('Rechte werden gelesen; bei vielen Nutzern kann dies mehrere Minuten dauern.')
        self.launch(lambda q,w:(w.target,RightsWorkflow(q,w.target,self.audit,w.template,protected,lambda msg:self.events.put(('progress',msg))).preview(),w.template),done)


    def export_acl_service(self):
        if self.running:return
        if not self.rights_plan:
            self.dialogs.showinfo('Serverdienst','Zuerst Rechte-Vorschau erstellen und Ownergruppen auswählen.');return
        target,_,protected,template=self.rights_plan
        try:
            args,pin,now=self.connection()
            if now!=target or digest(template)!=digest(self.active_template):raise ValueError('Ziel oder Vorlage geändert. Neue Rechte-Vorschau erstellen.')
            fingerprint=pin or self.host_trust.expected(target.host,target.port)
            if not fingerprint:raise ValueError('Zuerst den SSH-Schlüssel prüfen und eine Rechte-Vorschau erstellen.')
        except Exception as exc:self.dialogs.showerror('Dienst',str(exc));return
        def done(plan):
            config=dict(format='teamspeak-forge-acl-service/v1',host=target.host,port=target.port,sid=target.sid,
                username=args[3],fingerprint=fingerprint,server_uid=plan['server_uid'],
                protected_group_ids=plan['protected_groups'],template=template,interval_seconds=60,live_enabled=False)
            from acl_service import validate_config
            validate_config(config)
            path=filedialog.asksaveasfilename(title='Serverdienst-Konfiguration speichern (ohne Passwort)',
                                             defaultextension='.json',initialfile='acl.json',filetypes=[('JSON','*.json')])
            if path:
                Path(path).write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
                self.status.set('Serverdienst vorbereitet, nicht installiert oder aktiviert. Siehe docs/SERVERDIENST.md.')
        self.launch(lambda q,w:RightsWorkflow(q,w.target,self.audit,w.template,protected,lambda msg:self.events.put(('progress',msg))).preview(),done)

    def show_log(self):
        p=DATA/'audit.jsonl'
        self.text_window('Protokoll',p.read_text(encoding='utf-8')[-150000:] if p.exists() else 'Noch keine Vorgänge.')

def selftest():
    """Prueft, ob das gebaute Programm vollstaendig ist: Fenster, Logo, SSH und Icons. Ohne Netzwerk."""
    global DATA
    import tempfile
    import paramiko  # noqa: F401 - fehlt die Bibliothek im Paket, scheitert der Selbsttest
    from icons import ICONS, png
    with tempfile.TemporaryDirectory() as folder:
        DATA=Path(folder)
        app=Manager();app.update()
        complete=hasattr(app,'logo_image') and (ASSETS/'paddyos.ico').is_file() and all(png(name) for name in ICONS)
        for job in app.tk.call('after','info'):app.after_cancel(job)
        app.destroy()
    return 0 if complete else 1


def run_apply_update(arguments):
    """Aufruf durch den Updater: neue Dateien einspielen. Fehler landen im Protokoll und im Fenster."""
    restart='--no-restart' not in arguments
    try:
        updater.apply_update(arguments[0],int(arguments[1]),restart=restart)
        return 0
    except Exception as exc:
        DATA.mkdir(parents=True,exist_ok=True)
        Audit(DATA/'audit.jsonl').emit('update_failed',error_type=type(exc).__name__)
        if restart:
            root=tk.Tk();root.withdraw()
            messagebox.showerror('Update',f'Das Update wurde nicht eingespielt.\n{exc}\n\nStarte PaddyOS Forge wie gewohnt oder lade die neue Version von der Release-Seite.')
            root.destroy()
        return 1


if __name__=='__main__':
    arguments=sys.argv[1:]
    if '--selftest' in arguments:sys.exit(selftest())
    if arguments[:1]==['--apply-update'] and len(arguments)>=3:sys.exit(run_apply_update(arguments[1:]))
    app=Manager()
    if '--updated' in arguments:
        app.status.set(f'Update auf Version {VERSION} eingespielt.')
    elif getattr(sys,'frozen',False):
        # Reste eines frueheren Updates entfernen, sobald die neue Version normal startet.
        updater.cleanup(DATA/'updates',updater.install_folder())
    app.mainloop()
