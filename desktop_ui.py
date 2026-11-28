"""Compact desktop shell, preferences and bilingual interface strings."""
import json
import weakref
from pathlib import Path
import tkinter as tk
from tkinter import ttk

EN = {
'Übersicht':'Overview','Einrichtung':'Setup','Backups':'Backups','Werkzeuge':'Tools',
'Verbindung':'Connection','Benutzer':'Username','Passwort':'Password','Server-ID':'Server ID',
'SSH-Port':'SSH port','SSH-Fingerprint (optional)':'SSH fingerprint (optional)',
'Vorlage':'Template','Vorlagen / KI-Import':'Templates / AI import',
'Dry-Run: keine Änderungen':'Dry run: no changes','Live-Diagnose starten':'Run diagnostics',
'Sicherheitsdiagnose vollständig':'Full permission diagnostics','JSON-Bericht öffnen':'Open JSON report',
'Bericht speichern':'Save report','Setup-Vorschau':'Preview setup','Setup ausführen':'Apply setup',
'Rechte-Vorschau':'Preview permissions','Rechte anwenden / Dry-Run':'Apply permissions / dry run',
'Rechteplan speichern':'Save permission plan','Backup erstellen':'Create backup','Backup prüfen':'Verify backup',
'Wiederherstellen …':'Restore …','Verwaltung …':'Manage …','Benutzer / Gruppen / Channels':'Users / groups / channels',
'Protokoll öffnen':'Open log','Fehlerdetails speichern':'Save error details','Bereich':'Area','Befund':'Finding',
'Bereit · Dry-Run aktiv':'Ready · dry run enabled','Dashboard: Noch keine Live-Daten':'Dashboard: no live data yet',
'Noch kein Backup geladen oder erstellt':'No backup loaded or created',
'Entwicklungsfassung · Serveränderungen zuerst prüfen':'Development build · review changes before applying',
'Ansicht':'Appearance','Sprache':'Language','Hell':'Light','Dunkel':'Dark',
'Beispiel':'Example','JSON importieren':'Import JSON','Prüfen / Vorschau':'Validate / preview',
'Aktivieren':'Activate','JSON exportieren':'Export JSON','KI-Prompt anzeigen und kopieren':'Show and copy AI prompt',
'Fehler':'Error','Verbindung':'Connection','Speichern fehlgeschlagen':'Save failed',
'Rechte anwenden':'Apply permissions','Backup wiederherstellen':'Restore backup',
'Konfigurationsänderung fehlgeschlagen':'Configuration change failed',
'Vorgang fehlgeschlagen':'Operation failed','Arbeite …':'Working …',
'Vorlage ungültig':'Invalid template','Ownergruppen':'Owner groups','Ungültige IDs.':'Invalid IDs.',
'Bestehende Ownergruppen schützen':'Protect existing owner groups',
'Welche regulären Gruppen-IDs gehören den bestehenden Ownern?':'Which regular group IDs belong to the existing owners?',
'Diese Gruppen und ihre Mitglieder werden nicht individuell überschrieben.':'These groups and their members will be protected.',
'Mindestens eine ID, mehrere mit Komma trennen.':'Enter at least one ID, separated by commas.',
'Zuerst Rechte-Vorschau erstellen.':'Create a permission preview first.',
'Rechte-Vorschau · keine Serveränderung':'Permission preview · no server changes',
'Rechte-Dry-Run':'Permission dry run','Noch kein Fehlerbericht vorhanden.':'No error report available yet.',
'Zur Bestätigung ANWENDEN eingeben:':'Type ANWENDEN to confirm:',
'Zur Bestätigung RESTORE eingeben:':'Type RESTORE to confirm:',
'Ersetzt die Serverkonfiguration und kann Clients trennen.':'Replaces server configuration and may disconnect clients.',
'Dateien/Icons sind nicht enthalten. Rettungs-Backup wird erstellt.':'Files/icons are excluded. A rescue backup will be created.',
'Geprüftes Backup wird erstellt; Wiederherstellung nur separat.':'A verified backup will be created; restore requires separate confirmation.',
'Nicht geprüft bedeutet: Die tatsächliche Rechtewirkung ist noch offen.':'Unchecked means actual permission effects have not been verified.',
'Native Rechte prüfen':'Check native permissions',
}

def translate(text, language):
    if language != 'en' or not isinstance(text,str): return text
    if text in EN:return EN[text]
    # Preserve variable values (hosts, channel names, JSON and paths).
    result=text
    for de,en in sorted(EN.items(),key=lambda x:-len(x[0])):
        if len(de)>12:result=result.replace(de,en)
    return result

class Preferences:
    def __init__(self,path):
        self.path=Path(path)
        try:self.data=json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError,ValueError):self.data={}
        if not isinstance(self.data,dict):self.data={}
    def save(self,**values):
        self.data.update(values)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        tmp=self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.data,ensure_ascii=False,indent=2),encoding='utf-8')
        tmp.replace(self.path)

class Desktop:
    def tr(self,text):return translate(text,self.language)
    def build_desktop(self):
        self.language=self.preferences.data.get('language','de')
        if self.language not in ('de','en'):self.language='de'
        self.mode=self.preferences.data.get('theme','dark')
        if self.mode not in ('light','dark'):self.mode='dark'
        self.ui_labels=[]
        self.status=LocalizedVar(self,self.status.get())
        self.snapshot_info=LocalizedVar(self,self.snapshot_info.get())
        self.dashboard=LocalizedVar(self,self.dashboard.get())
        self.fingerprint=tk.StringVar();self.dry=tk.BooleanVar(value=True);self.auto=tk.BooleanVar(value=False)
        self.sync_enabled=tk.BooleanVar(value=False)
        self.template_name=tk.StringVar(value=self.active_template['name'])
        outer=ttk.Frame(self,padding=24);outer.pack(fill='both',expand=True)
        head=ttk.Frame(outer);head.pack(fill='x',pady=(0,18))
        ttk.Label(head,text='TeamSpeak Forge',style='Title.TLabel').pack(side='left')
        self.lang_choice=tk.StringVar(value='Deutsch' if self.language=='de' else 'English')
        lang=ttk.Combobox(head,textvariable=self.lang_choice,values=('Deutsch','English'),state='readonly',width=10)
        lang.pack(side='right',padx=6);lang.bind('<<ComboboxSelected>>',self.change_language)
        self.theme_choice=tk.StringVar(value='Dark' if self.mode=='dark' else 'Light')
        theme=ttk.Combobox(head,textvariable=self.theme_choice,values=('Light','Dark'),state='readonly',width=8)
        theme.pack(side='right',padx=6);theme.bind('<<ComboboxSelected>>',self.change_theme)
        self.label(outer,'Entwicklungsfassung · Serveränderungen zuerst prüfen',style='Muted.TLabel').pack(anchor='w',pady=(0,14))
        conn=ttk.LabelFrame(outer,padding=14);self.bind_text(conn,'Verbindung');conn.pack(fill='x')
        for col,(name,var,width) in enumerate([('Host',self.host,25),('SSH-Port',self.port,8),('Server-ID',self.sid,8),('Benutzer',self.user,18),('Passwort',self.password,20)]):
            self.label(conn,name).grid(row=0,column=col,sticky='w',padx=5)
            ttk.Entry(conn,textvariable=var,width=width,show='•' if name=='Passwort' else '').grid(row=1,column=col,sticky='ew',padx=5,pady=(5,10))
        conn.columnconfigure(0,weight=1)
        self.label(conn,'SSH-Fingerprint (optional)').grid(row=2,column=0,sticky='w',padx=5)
        ttk.Entry(conn,textvariable=self.fingerprint).grid(row=2,column=1,columnspan=4,sticky='ew',padx=5)
        controls=ttk.Frame(outer);controls.pack(fill='x',pady=14)
        check=ttk.Checkbutton(controls,variable=self.dry);self.bind_text(check,'Dry-Run: keine Änderungen');check.pack(side='left');self.dry_control=check
        sync=ttk.Checkbutton(controls,variable=self.sync_enabled,command=self.toggle_policy_sync)
        self.bind_text(sync,'Gruppenabgleich im Live-Modus während Forge geöffnet ist');sync.pack(side='left',padx=16)
        ttk.Label(controls,textvariable=self.template_name,style='Muted.TLabel').pack(side='right')
        notebook=ttk.Notebook(outer);notebook.pack(fill='both',expand=True)
        pages={}
        for name in ('Übersicht','Einrichtung','Backups','Werkzeuge'):
            page=ttk.Frame(notebook,padding=16);notebook.add(page,text=self.tr(name));pages[name]=page
        self.notebook=notebook;self.page_names=list(pages)
        def buttons(page,items):
            row=ttk.Frame(page);row.pack(fill='x',pady=(0,12))
            for i,(name,fn) in enumerate(items):
                btn=ttk.Button(row,command=fn);self.bind_text(btn,name);btn.grid(row=i//3,column=i%3,sticky='ew',padx=(0,8),pady=4)
                row.columnconfigure(i%3,weight=1)
                if name=='Live-Diagnose starten':self.live_btn=btn
                if name=='Bericht speichern':self.save_btn=btn;btn.configure(state='disabled')
        buttons(pages['Übersicht'],[('Live-Diagnose starten',self.start_live),('JSON-Bericht öffnen',self.open_report),('Bericht speichern',self.save_report)])
        treeframe=ttk.Frame(pages['Übersicht']);treeframe.pack(fill='both',expand=True)
        self.tree=ttk.Treeview(treeframe,columns=('status','bereich','befund'),show='headings')
        for key,label,width in [('status','Status',100),('bereich','Bereich',150),('befund','Befund',650)]:
            self.tree.heading(key,text=self.tr(label));self.tree.column(key,width=width,stretch=key=='befund')
        self.tree.pack(side='left',fill='both',expand=True)
        scroll=ttk.Scrollbar(treeframe,command=self.tree.yview);scroll.pack(side='right',fill='y');self.tree.configure(yscrollcommand=scroll.set)
        buttons(pages['Einrichtung'],[('Vorlagen / KI-Import',self.template_editor),('Setup-Vorschau',self.show_setup_plan),('Setup ausführen',self.apply_setup),('Rechte-Vorschau',self.preview_rights),('Setup-Plan speichern',self.save_setup_plan),('Rechteplan speichern',self.save_rights_plan),('Native Rechte prüfen',self.check_native),('Serverdienst vorbereiten',self.export_acl_service)])
        self.label(pages['Einrichtung'],'Nicht geprüft bedeutet: Die tatsächliche Rechtewirkung ist noch offen.',style='Muted.TLabel').pack(anchor='w')
        buttons(pages['Backups'],[('Backup erstellen',self.start_backup),('Backup prüfen',self.check_backup),('Wiederherstellen …',self.restore)])
        ttk.Label(pages['Backups'],textvariable=self.snapshot_info,wraplength=850).pack(anchor='w')
        buttons(pages['Werkzeuge'],[('Sicherheitsdiagnose vollständig',self.full_diagnosis),('Verwaltung …',self.manage),('Benutzer / Gruppen / Channels',self.show_inventory),('Protokoll öffnen',self.show_log),('Fehlerdetails speichern',self.save_failure_report)])
        ttk.Label(outer,textvariable=self.status,style='Muted.TLabel',wraplength=1050).pack(side='bottom',anchor='w',fill='x',pady=(10,3),before=notebook)
        ttk.Label(outer,textvariable=self.dashboard,style='Muted.TLabel').pack(side='bottom',anchor='w',fill='x',before=notebook)
        self.apply_theme()
    def bind_text(self,widget,text):
        self.ui_labels.append((widget,text));widget.configure(text=self.tr(text))
    def label(self,parent,text,**kwargs):
        w=ttk.Label(parent,**kwargs);self.bind_text(w,text);return w
    def change_language(self,event=None):
        self.language='en' if self.lang_choice.get()=='English' else 'de'
        self.preferences.save(language=self.language)
        for widget,text in self.ui_labels:widget.configure(text=self.tr(text))
        for index,name in enumerate(self.page_names):self.notebook.tab(index,text=self.tr(name))
        for key,name in [('status','Status'),('bereich','Bereich'),('befund','Befund')]:self.tree.heading(key,text=self.tr(name))
        for var in (self.status,self.snapshot_info,self.dashboard):var.refresh()
        for window in self.winfo_children():
            if isinstance(window,tk.Toplevel):localize_window(self,window)
    def change_theme(self,event=None):
        self.mode=self.theme_choice.get().lower();self.preferences.save(theme=self.mode);self.apply_theme()
    def apply_theme(self):
        dark=self.mode=='dark';bg='#15191f' if dark else '#f4f6f8';panel='#20262e' if dark else '#ffffff';fg='#eef2f6' if dark else '#202731';muted='#a9b4c1' if dark else '#536173';accent='#a52b3b'
        self.palette=dict(bg=bg,panel=panel,fg=fg)
        s=ttk.Style(self);s.theme_use('clam')
        s.configure('.',background=bg,foreground=fg,font=('Segoe UI',10))
        s.configure('TFrame',background=bg);s.configure('TLabel',background=bg,foreground=fg)
        s.configure('Title.TLabel',font=('Segoe UI',24,'bold'));s.configure('Muted.TLabel',foreground=muted)
        s.configure('TButton',background=panel,foreground=fg,padding=(14,10),borderwidth=0)
        s.map('TButton',background=[('active',accent)],foreground=[('disabled',muted),('active','#ffffff')])
        s.configure('TEntry',fieldbackground=panel,foreground=fg,insertcolor=fg,padding=6)
        s.configure('TCombobox',fieldbackground=panel,background=panel,foreground=fg,padding=5)
        s.map('TCombobox',fieldbackground=[('readonly',panel)],foreground=[('readonly',fg)])
        s.configure('TNotebook',background=bg,borderwidth=0);s.configure('TNotebook.Tab',padding=(18,10),background=panel)
        s.map('TNotebook.Tab',background=[('selected',accent)],foreground=[('selected','#ffffff')],
              padding=[('selected',(18,10)),('!selected',(18,10))],
              expand=[('selected',(0,0,0,0)),('!selected',(0,0,0,0))])
        s.configure('Treeview',background=panel,fieldbackground=panel,foreground=fg,rowheight=32,borderwidth=0)
        s.configure('Treeview.Heading',background=bg,foreground=muted,padding=8)
        s.map('Treeview',background=[('selected',accent)],foreground=[('selected','#ffffff')])
        self.configure(background=bg)
        self.option_add('*TCombobox*Listbox.background',panel)
        self.option_add('*TCombobox*Listbox.foreground',fg)
        for tag,color in [('FEHLER','#ff7b86' if dark else '#a32020'),('ABWEICHUNG','#efc56b' if dark else '#926000'),('OK','#67d6a0' if dark else '#1e7145')]:self.tree.tag_configure(tag,foreground=color)
        for window in self.winfo_children():
            if isinstance(window,tk.Toplevel):localize_window(self,window)
        self.option_add('*Text.background',panel);self.option_add('*Text.foreground',fg);self.option_add('*Text.insertBackground',fg)

EN.update({
'Ziel geändert':'Target changed','Plan veraltet':'Outdated plan','Vorgang läuft':'Operation in progress',
'Ziel oder Vorlage geändert. Neue Rechte-Vorschau erstellen.':'Target or template changed. Create a new permission preview.',
'Vorschau erstellt. Vor Ausführung wird erneut validiert.':'Preview created. The plan will be validated again before applying.',
'Restore gesperrt. Backup mit „Backup prüfen“ prüfen.':'Restore disabled in dry-run mode. Use Verify backup.',
'Fehlende Gruppen und Channels gemäß Vorschau anlegen?':'Create missing groups and channels as previewed?',
'Vorher wird zwingend ein geprüftes Backup gespeichert.':'A verified backup will be saved first.',
'Bestehende Objekte und Rechte bleiben erhalten.':'Existing objects and permissions will be preserved.',
'Setup bestätigen':'Confirm setup','Vorlage noch nicht vollständig anwendbar':'Template cannot be fully applied yet',
'Backup gespeichert und Rücklesen geprüft.':'Backup saved and read back successfully.',
'Setup erfolgreich, Soll-Ist-Abschlussprüfung bestanden.':'Setup completed and final configuration check passed.',
'Keine Löschungen, Rechteänderungen oder Gruppenentzüge.':'No deletions, permission changes or group removals.',
'Änderung bestätigen':'Confirm change','Prüfen / ausführen':'Validate / apply',
'JSON bearbeiten oder KI-Antwort einfügen. Import allein verändert keinen Server.':'Edit JSON or paste an AI response. Importing does not change the server.',
'Vorlage überschreitet 256 KiB.':'Template exceeds 256 KiB.',
'Vorgang läuft; Aktivierung gesperrt.':'Operation in progress; activation is disabled.',
'Setup fehlgeschlagen · Teiländerungen möglich':'Setup failed · partial changes may exist',
'Teiländerungen können vorhanden sein.':'Partial changes may exist.',
'Wiederherstellung vorbereiten? Es folgt eine gesonderte Bestätigung.':'Prepare restore? A separate confirmation will follow.',
'Noch keine Vorgänge.':'No operations yet.',
'Bericht konnte nicht geöffnet werden':'Could not open report','Bericht gespeichert: ':'Report saved: ',
'Backup ungültig':'Invalid backup','Backup geprüft':'Backup verified','TeamSpeak-Backup auswählen':'Select TeamSpeak backup',
'Format und SHA-256-Prüfsumme sind gültig.':'Format and SHA-256 checksum are valid.',
'Das beweist die Dateiintegrität, NICHT die erfolgreiche Wiederherstellbarkeit.':'This verifies file integrity, not successful restorability.',
'Restore ersetzt den virtuellen Serverzustand und erfordert eine separate Bestätigung.':'Restore replaces the virtual server state and requires separate confirmation.',
'Diagnosebericht öffnen':'Open diagnostic report','Diagnose abgeschlossen: ':'Diagnostics completed: ',
'Unbekannter SSH-Server':'Unknown SSH server','Erste Verbindung zu ':'First connection to ',
'Schlüsseltyp: ':'Key type: ',
'Dieser Server ist noch nicht gespeichert. Beim ersten Verbinden ist seine Identität noch nicht unabhängig bestätigt.':'This server is not trusted yet. Its identity has not been independently verified.',
'Vergleiche den Fingerprint nach Möglichkeit mit deinem Server.':'Compare the fingerprint with your server if possible.',
'Verbindung zulassen und diesen Schlüssel für künftige Verbindungen merken?':'Allow connection and remember this key for future connections?',
'Vorlage aktiv: ':'Active template: ',' · neue Setup-Vorschau erforderlich':' · new setup preview required',
'Rechteplan: ':'Permission plan: ',' Änderungen, ':' changes, ',
' Sperrgründe. Wirksamkeitsabnahme offen.':' blockers. Actual permission effects remain unverified.',
'Rechte werden gelesen; bei vielen Nutzern kann dies mehrere Minuten dauern.':'Reading permissions; this may take several minutes with many users.',
'Ziel: ':'Target: ',
'Betroffener Schritt: ':'Failed step: ','Abgebrochene Phase: ':'Aborted phase: ',
'Letzter Befehl: ':'Last command: ','Fehlerursache: ':'Cause: ','Fehlendes Recht (ID): ':'Missing permission (ID): ',
})

class DialogProxy:
    def __init__(self,owner,module):self.owner=weakref.proxy(owner);self.module=module
    def __getattr__(self,name):
        fn=getattr(self.module,name)
        def invoke(*args,**kwargs):
            args=tuple(self.owner.tr(x) if isinstance(x,str) else x for x in args)
            for key in ('title','message','prompt'):
                if key in kwargs:kwargs[key]=self.owner.tr(kwargs[key])
            return fn(*args,**kwargs)
        return invoke

class LocalizedVar(tk.StringVar):
    def __init__(self,owner,value=''):
        self.owner=weakref.proxy(owner);self.raw=value;super().__init__(master=owner,value=owner.tr(value))
    def set(self,value):self.raw=value;super().set(self.owner.tr(value))
    def refresh(self):super().set(self.owner.tr(self.raw))

EN.update({
'Sichere Verwaltung':'Safe administration','Gruppe anlegen':'Create group','Channel anlegen':'Create channel',
'Channel bearbeiten':'Edit channel','Benutzer verschieben':'Move user',
'Name (beim Verschieben: Online-Client-ID)':'Name (online client ID when moving)',
'Channel-ID / Eltern-ID':'Channel ID / parent ID','Beschreibung':'Description',
'Name fehlt.':'Name is required.','Verwaltungsergebnis':'Administration result',
'Vorlagen / KI-Import · deklaratives JSON':'Templates / AI import · declarative JSON',
'Vorlagenvorschau':'Template preview','KI-Prompt · in Zwischenablage kopiert':'AI prompt · copied to clipboard',
'Setup-Vorschau / Soll-Ist':'Setup preview / current vs desired',
'Destruktive Wiederherstellung':'Destructive restore',
'Kein Setup-Plan':'No setup plan','Zuerst Setup-Vorschau erstellen.':'Create a setup preview first.',
'Diese Vorschau gehört zu einem anderen Ziel.':'This preview belongs to a different target.',
})

def localize_window(owner,window):
    """Translate static labels only; never translate user-entered JSON or identities."""
    for widget in window.winfo_children():
        try:
            if isinstance(widget,(ttk.Label,ttk.Button,ttk.LabelFrame,ttk.Checkbutton)):
                original=getattr(widget,'_forge_text',None)
                if original is None:
                    original=widget.cget('text');widget._forge_text=original
                widget.configure(text=owner.tr(original))
            if isinstance(widget,tk.Text):
                widget.configure(background=owner.palette['panel'],foreground=owner.palette['fg'],insertbackground=owner.palette['fg'],font=('Consolas',11),padx=12,pady=12)
        except tk.TclError:pass
        localize_window(owner,widget)


EN.update({
'Gruppe löschen':'Delete group','Channel löschen':'Delete channel',
'Gruppenrecht setzen':'Set group permission','Channelrecht setzen':'Set channel permission',
'Objekt-ID':'Object ID','Eltern-Channel-ID (0 = oberste Ebene)':'Parent channel ID (0 = top level)',
'Berechtigung':'Permission','Wert':'Value','Anwenden / Dry-Run':'Apply / dry run',
'Zur Bestätigung eingeben:':'Type to confirm:',
'Änderungen zuerst prüfen. Löschen nur leerer Objekte; Backup vor jeder Live-Änderung.':'Preview changes first. Only empty objects can be deleted; every live change is backed up.',
})

EN.update({'Gruppenabgleich während Forge geöffnet ist':'Reconcile groups while Forge is open',
'Serverdienst vorbereiten':'Prepare server synchronizer',
'Setup-Dry-Run':'Template setup dry run','Vorlagen-Setup · konfigurierte Werte geprüft':'Template setup · configured values verified'})

EN.update({'Gruppenabgleich im Live-Modus während Forge geöffnet ist':'Reconcile in live mode while Forge is open'})

EN.update({'Einstellungen für die vollständige Setup-Vorschau:':'Settings for full template setup preview:', 'Die serverbezogene Setup-Vorschau prüft Schutzregeln und plant die vollständige Einrichtung. Managed-Zugänge benötigen laufenden Abgleich.':'The server-specific setup preview checks safeguards and plans the complete configuration. Managed access requires ongoing reconciliation.'})

EN.update({'Setup-Plan speichern':'Save setup plan'})
