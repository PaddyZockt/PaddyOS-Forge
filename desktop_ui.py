"""Compact desktop shell, preferences and bilingual interface strings."""
import json
import weakref
from pathlib import Path
import tkinter as tk
from tkinter import ttk
import theme
from version import VERSION

ASSETS = Path(__file__).resolve().parent / 'assets'
SIDEBAR_WIDTH = 190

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
    """Fensteraufbau wie bei PaddyOS Studio: Seitenleiste links, Statuszeile oben, Seite rechts."""

    PAGES = (('setup', 'Einrichten'), ('check', 'Prüfen'), ('backups', 'Backups'), ('tools', 'Werkzeuge'))

    def tr(self,text):return translate(text,self.language)

    def build_desktop(self):
        self.language=self.preferences.data.get('language','de')
        if self.language not in ('de','en'):self.language='de'
        self.mode=self.preferences.data.get('theme','dark')
        if self.mode not in ('light','dark','system'):self.mode='dark'
        self.ui_labels=[]
        self.status=LocalizedVar(self,self.status.get())
        self.snapshot_info=LocalizedVar(self,self.snapshot_info.get())
        self.dashboard=LocalizedVar(self,self.dashboard.get())
        self.fingerprint=tk.StringVar();self.dry=tk.BooleanVar(value=False);self.auto=tk.BooleanVar(value=False)
        self.sync_enabled=tk.BooleanVar(value=False)
        self.template_name=tk.StringVar(value=self.active_template['name'])
        saved=self.preferences.data.get('connection')
        if isinstance(saved,dict):
            for key,variable in (('host',self.host),('port',self.port),('sid',self.sid),('user',self.user)):
                if isinstance(saved.get(key),str):variable.set(saved[key])
        self.palette=self._palette()
        theme.apply(self,theme.palette(self.mode))

        side=ttk.Frame(self,style='Side.TFrame',padding=(10,16,10,12),width=SIDEBAR_WIDTH)
        side.pack(side='left',fill='y');side.pack_propagate(False)
        self.divider=tk.Frame(self,width=1,background=self.palette['border']);self.divider.pack(side='left',fill='y')
        area=ttk.Frame(self);area.pack(side='left',fill='both',expand=True)

        brand=ttk.Frame(side,style='Side.TFrame');brand.pack(fill='x',padx=4,pady=(0,20))
        try:
            self.logo_image=tk.PhotoImage(master=self,file=str(ASSETS/'logo.png'))
            ttk.Label(brand,image=self.logo_image,style='Side.TLabel').pack(side='left')
        except tk.TclError:
            ttk.Label(brand,text='P',style='Side.TLabel').pack(side='left')
        names=ttk.Frame(brand,style='Side.TFrame');names.pack(side='left',padx=(10,0))
        ttk.Label(names,text='PaddyOS',style='Side.TLabel').pack(anchor='w')
        ttk.Label(names,text='Forge',style='Side.Muted.TLabel').pack(anchor='w')

        self.nav_buttons={}
        def nav(parent,key,name):
            button=ttk.Button(parent,style='SideNav.TButton',command=lambda:self.show_page(key))
            self.bind_text(button,name);button.pack(fill='x',pady=1);self.nav_buttons[key]=button
        for key,name in self.PAGES:nav(side,key,name)
        foot=ttk.Frame(side,style='Side.TFrame');foot.pack(side='bottom',fill='x')
        ttk.Label(foot,text='Version '+VERSION,style='Side.Muted.TLabel').pack(anchor='w',padx=12,pady=(0,6))
        self.update_button=ttk.Button(foot,style='SideNav.TButton',command=self.update_click)
        self.bind_text(self.update_button,'Nach Updates suchen');self.update_button.pack(fill='x',pady=1)
        nav(foot,'settings','Einstellungen')

        statusbar=ttk.Frame(area,padding=(theme.PAD_WINDOW,12,theme.PAD_WINDOW,0));statusbar.pack(fill='x')
        self.connection_text=LocalizedVar(self,'○ Nicht verbunden')
        self.connection_status=ttk.Label(statusbar,textvariable=self.connection_text,style='Muted.TLabel');self.connection_status.pack(side='left')
        ttk.Label(statusbar,textvariable=self.template_name,style='Muted.TLabel').pack(side='right')
        self.status_line=ttk.Label(area,textvariable=self.status,style='Muted.TLabel',wraplength=900,padding=(theme.PAD_WINDOW,4,theme.PAD_WINDOW,10))
        self.status_line.pack(side='bottom',fill='x')
        self.page_holder_spacing=(theme.PAD_WINDOW,8,theme.PAD_WINDOW,0)
        holder=ttk.Frame(area,padding=(theme.PAD_WINDOW,8,theme.PAD_WINDOW,0));holder.pack(fill='both',expand=True)
        self.pages={key:ttk.Frame(holder) for key,_ in self.PAGES+(('settings',''),)}

        def buttons(page,items,columns=3):
            row=ttk.Frame(page);row.pack(fill='x',pady=(0,12))
            for i,(name,fn) in enumerate(items):
                btn=ttk.Button(row,command=fn);self.bind_text(btn,name);btn.grid(row=i//columns,column=i%columns,sticky='ew',padx=(0,8),pady=4)
                row.columnconfigure(i%columns,weight=1)
                if name=='Live-Diagnose starten':self.live_btn=btn
                if name=='Bericht speichern':self.save_btn=btn;btn.configure(state='disabled')

        page=self.pages['check'];self.heading(page,'Server prüfen')
        buttons(page,[('Live-Diagnose starten',self.start_live),('JSON-Bericht öffnen',self.open_report),('Bericht speichern',self.save_report)])
        ttk.Label(page,textvariable=self.dashboard,style='Muted.TLabel').pack(anchor='w',pady=(0,8))
        treeframe=ttk.Frame(page);treeframe.pack(fill='both',expand=True)
        self.tree=ttk.Treeview(treeframe,columns=('status','bereich','befund'),show='headings')
        for key,label,width in [('status','Status',100),('bereich','Bereich',150),('befund','Befund',520)]:
            self.tree.heading(key,text=self.tr(label));self.tree.column(key,width=width,stretch=key=='befund')
        self.tree.pack(side='left',fill='both',expand=True)
        scroll=ttk.Scrollbar(treeframe,command=self.tree.yview);scroll.pack(side='right',fill='y');self.tree.configure(yscrollcommand=scroll.set)

        page=self.pages['backups'];self.heading(page,'Backups')
        buttons(page,[('Backup erstellen',self.start_backup),('Backup prüfen',self.check_backup),('Wiederherstellen …',self.restore)])
        ttk.Label(page,textvariable=self.snapshot_info,wraplength=800,style='Muted.TLabel').pack(anchor='w')

        page=self.pages['tools'];self.heading(page,'Werkzeuge')
        buttons(page,[('Sicherheitsdiagnose vollständig',self.full_diagnosis),('Verwaltung …',self.manage),('Benutzer / Gruppen / Channels',self.show_inventory),
                      ('Rechte-Vorschau',self.preview_rights),('Rechteplan speichern',self.save_rights_plan),('Native Rechte prüfen',self.check_native),
                      ('Serverdienst vorbereiten',self.export_acl_service),('Protokoll öffnen',self.show_log),('Fehlerdetails speichern',self.save_failure_report)])
        sync=ttk.Checkbutton(page,variable=self.sync_enabled,command=self.toggle_policy_sync)
        self.bind_text(sync,'Gruppenabgleich im Live-Modus während Forge geöffnet ist');sync.pack(anchor='w',pady=4)
        self.label(page,'Nicht geprüft bedeutet: Die tatsächliche Rechtewirkung ist noch offen.',style='Muted.TLabel').pack(anchor='w')

        page=self.pages['settings'];self.heading(page,'Einstellungen')
        self.label(page,'Sprache',style='Muted.TLabel').pack(anchor='w')
        self.lang_choice=tk.StringVar(value='Deutsch' if self.language=='de' else 'English')
        lang=ttk.Combobox(page,textvariable=self.lang_choice,values=('Deutsch','English'),state='readonly',width=16)
        lang.pack(anchor='w',pady=(4,12));lang.bind('<<ComboboxSelected>>',self.change_language)
        self.label(page,'Ansicht',style='Muted.TLabel').pack(anchor='w')
        self.theme_choice=tk.StringVar(value=self.mode.title())
        chooser=ttk.Combobox(page,textvariable=self.theme_choice,values=('Dark','Light','System'),state='readonly',width=16)
        chooser.pack(anchor='w',pady=(4,12));chooser.bind('<<ComboboxSelected>>',self.change_theme)
        dry=ttk.Checkbutton(page,variable=self.dry,command=self.refresh_wizard)
        self.bind_text(dry,'Testlauf: nichts am Server ändern');dry.pack(anchor='w')
        self.auto_update=tk.BooleanVar(value=self.preferences.data.get('auto_update',True) is not False)
        auto=ttk.Checkbutton(page,variable=self.auto_update,command=self.save_update_setting)
        self.bind_text(auto,'Automatisch nach Updates suchen (fragt GitHub beim Start und alle 6 Stunden)');auto.pack(anchor='w',pady=(8,0))

        self.build_wizard(self.pages['setup'])
        self.show_page('setup');self.show_step(0)
        self.apply_theme()

    def heading(self,parent,text):
        self.label(parent,text,style='Title.TLabel').pack(anchor='w',pady=(0,8))

    def show_page(self,key):
        for name,page in self.pages.items():
            page.pack_forget()
            if name in self.nav_buttons:self.nav_buttons[name].configure(style='Selected.SideNav.TButton' if name==key else 'SideNav.TButton')
        self.pages[key].pack(fill='both',expand=True);self.current_page=key
        # Auf „Einrichten“ steht der Status bereits beim Fortschrittsbalken.
        if key=='setup':
            self.status_line.pack_forget();self.pages[key].pack_configure(pady=(0,14))
        else:
            self.status_line.pack(side='bottom',fill='x',before=self.pages[key].master)

    def bind_text(self,widget,text):
        self.ui_labels.append((widget,text));widget.configure(text=self.tr(text))
    def label(self,parent,text,**kwargs):
        w=ttk.Label(parent,**kwargs);self.bind_text(w,text);return w
    def change_language(self,event=None):
        self.language='en' if self.lang_choice.get()=='English' else 'de'
        self.preferences.save(language=self.language)
        for widget,text in self.ui_labels:widget.configure(text=self.tr(text))
        if getattr(self,'update_release',None):self.set_update_text(f'Update: {self.update_release["version"]}')
        for key,name in [('status','Status'),('bereich','Bereich'),('befund','Befund')]:self.tree.heading(key,text=self.tr(name))
        self.template_tree.heading('#0',text=self.tr('Channel'));self.template_tree.heading('access',text=self.tr('Zugang'))
        for var in (self.status,self.snapshot_info,self.dashboard,self.connection_text):var.refresh()
        self.refresh_wizard()
        for window in self.winfo_children():
            if isinstance(window,tk.Toplevel):localize_window(self,window)
    def change_theme(self,event=None):
        self.mode=self.theme_choice.get().lower();self.preferences.save(theme=self.mode);self.apply_theme()
    def _palette(self):
        colors=theme.palette(self.mode)
        return dict(colors,bg=colors['background'],panel=colors['surface'],fg=colors['foreground'])
    def apply_theme(self):
        self.palette=self._palette();colors=theme.palette(self.mode)
        theme.apply(self,colors);theme.style_titlebar(self,colors)
        self.divider.configure(background=colors['border'])
        theme.style_text(self.log_box,colors,console=True)
        for tag,color in [('FEHLER',colors['danger']),('ABWEICHUNG',colors['warning']),('OK',colors['success'])]:self.tree.tag_configure(tag,foreground=color)
        self.refresh_wizard()
        for window in self.winfo_children():
            if isinstance(window,tk.Toplevel):localize_window(self,window)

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

EN.update({'Einrichten':'Set up','Prüfen':'Check','Einstellungen':'Settings','Server einrichten':'Set up server','Server prüfen':'Check server',
'1  Verbinden':'1  Connect','2  Vorlage':'2  Template','3  Vorschau':'3  Preview','4  Einrichten':'4  Apply',
'Adresse des Servers':'Server address','Das Passwort wird nicht gespeichert.':'The password is not saved.','Verbinden':'Connect','Weiter':'Next',
'Welche Gruppe ist deine Owner-Gruppe?':'Which group is your owner group?','Ihre Rechte und Mitglieder werden geschützt.':'Its permissions and members are protected.',
'PaddyZockt-Vorlage':'PaddyZockt template','Einfaches Beispiel':'Simple example','Bearbeiten / KI-Import':'Edit / AI import','KI-Prompt kopieren':'Copy AI prompt',
'Zugang':'Access','öffentlich':'public','Überschrift / Trennlinie':'heading / divider','Vorschau erstellen':'Create preview','Dabei wird nur gelesen.':'This only reads.',
'Plan speichern':'Save plan','Details anzeigen':'Show details','Noch keine Vorschau für diese Vorlage.':'No preview for this template yet.','Erstelle zuerst eine Vorschau.':'Create a preview first.','Eingerichtet. Für weitere Änderungen eine neue Vorschau erstellen.':'Set up. Create a new preview for further changes.',
'Gruppen und Channels neu anlegen':'Create groups and channels','Gruppen umbenennen':'Rename groups','Channels umbenennen oder ändern':'Rename or edit channels',
'Channels verschieben':'Move channels','Channels sortieren':'Reorder channels','Gruppenrechte setzen':'Set group permissions','Zugangsrechte setzen':'Set access permissions',
'Gruppenicons setzen':'Set group icons','Keine Blocker':'No blockers','Jetzt einrichten':'Set up now','Testlauf starten':'Start dry run',
'Vor der ersten Änderung wird automatisch ein Backup erstellt.':'A backup is created automatically before the first change.',
'Danach Rollenwechsel automatisch abgleichen, solange Forge offen ist':'Keep syncing role changes while Forge is open',
'Testlauf: nichts am Server ändern':'Dry run: change nothing on the server','Protokoll anzeigen':'Show log','○ Nicht verbunden':'○ Not connected',
'Server wird gelesen':'Reading server','Abschlussprüfung läuft':'Final check running','Verbinde …':'Connecting …','Verbunden.':'Connected.'})

EN.update({'Nach Updates suchen':'Check for updates','Suche …':'Checking …','Lade Update …':'Downloading …',' ist verfügbar. Klicke unten links auf den Update-Knopf.':' is available. Click the update button at the bottom left.',
'Automatisch nach Updates suchen (fragt GitHub beim Start und alle 6 Stunden)':'Check for updates automatically (asks GitHub at start and every 6 hours)'})
