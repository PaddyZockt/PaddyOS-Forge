"""Die Seite „Einrichten“: Verbinden, Vorlage wählen, Vorschau ansehen, einrichten.

Die eigentliche Arbeit macht der Manager (Hintergrundthread, Sicherheitsprüfungen);
hier stehen nur die Bedienelemente und ihre Anzeige.
"""
import json
import time
from copy import deepcopy
import tkinter as tk
from tkinter import ttk

import theme
from services import inventory, digest
from template_model import example, paddy, dumps, AI_PROMPT
from wizard_model import plan_rows, total_changes, format_duration, remaining_seconds

STEPS = ('1  Verbinden', '2  Vorlage', '3  Vorschau', '4  Einrichten')
OWNER_NAMES = ('owner', '👑 owner', 'server admin')


class Wizard:
    # ---------------------------------------------------------------- Aufbau
    def build_wizard(self, page):
        self.step = 0
        self.server_label = ''
        self.owner_choice = tk.StringVar()
        self.owner_groups = {}
        self.keep_sync = tk.BooleanVar(value=False)
        self.preview_seconds = 0
        self.progress_state = None
        self.finished = False

        self.heading(page, 'Server einrichten')
        bar = ttk.Frame(page)
        bar.pack(fill='x', pady=(4, theme.PAD_BLOCK))
        self.step_buttons = []
        for index, name in enumerate(STEPS):
            button = ttk.Button(bar, style='Step.TButton', command=lambda i=index: self.show_step(i))
            self.bind_text(button, name)
            button.pack(side='left', padx=(0, 6))
            self.step_buttons.append(button)

        # Protokoll und Fortschritt stehen unter jedem Schritt
        bottom = ttk.Frame(page)
        bottom.pack(side='bottom', fill='x')
        self.progress_label = ttk.Label(bottom, style='Muted.TLabel')
        self.progress_label.pack(anchor='w')
        self.progress = ttk.Progressbar(bottom, style='Forge.Horizontal.TProgressbar', maximum=100)
        self.progress.pack(fill='x', pady=(4, 8))
        self.log_open = tk.BooleanVar(value=True)
        toggle = ttk.Checkbutton(bottom, variable=self.log_open, command=self.toggle_log)
        self.bind_text(toggle, 'Protokoll anzeigen')
        toggle.pack(anchor='w')
        self.log_box = tk.Text(bottom, height=7, wrap='none', font=(theme.MONO, 9), state='disabled')
        self.log_box.pack(fill='x', pady=(6, 0))

        self.steps = [ttk.Frame(page) for _ in STEPS]
        for frame, build in zip(self.steps, (self.step_connect, self.step_template, self.step_preview, self.step_apply)):
            build(frame)

    def card(self, parent, **pack):
        frame = ttk.Frame(parent, style='Card.TFrame', padding=16)
        frame.pack(**dict(dict(fill='x'), **pack))
        return frame

    def step_connect(self, parent):
        card = self.card(parent)
        fields = [('Adresse des Servers', self.host, 28), ('SSH-Port', self.port, 8), ('Server-ID', self.sid, 8),
                  ('Benutzer', self.user, 18), ('Passwort', self.password, 22)]
        for column, (name, variable, width) in enumerate(fields):
            self.label(card, name, style='Card.Muted.TLabel').grid(row=0, column=column, sticky='w', padx=(0, 10))
            entry = ttk.Entry(card, textvariable=variable, width=width, show='•' if variable is self.password else '')
            entry.grid(row=1, column=column, sticky='ew', padx=(0, 10), pady=(4, 10))
            if variable is self.password:
                entry.bind('<Return>', lambda _: self.connect_server())
        card.columnconfigure(0, weight=1)
        self.label(card, 'SSH-Fingerprint (optional)', style='Card.Muted.TLabel').grid(row=2, column=0, sticky='w')
        ttk.Entry(card, textvariable=self.fingerprint).grid(row=3, column=0, columnspan=5, sticky='ew', padx=(0, 10), pady=(4, 10))
        self.connect_button = ttk.Button(card, style='Primary.TButton', command=self.connect_server)
        self.bind_text(self.connect_button, 'Verbinden')
        self.connect_button.grid(row=4, column=0, sticky='w')
        self.label(card, 'Das Passwort wird nicht gespeichert.', style='Card.Muted.TLabel').grid(row=4, column=1, columnspan=4, sticky='w')

        self.owner_card = self.card(parent, pady=(theme.PAD_BLOCK, 0))
        self.label(self.owner_card, 'Welche Gruppe ist deine Owner-Gruppe?', style='Card.Value.TLabel').pack(anchor='w')
        self.label(self.owner_card, 'Ihre Rechte und Mitglieder werden geschützt.', style='Card.Muted.TLabel').pack(anchor='w', pady=(0, 8))
        row = ttk.Frame(self.owner_card, style='Card.TFrame', borderwidth=0)
        row.pack(fill='x')
        self.owner_box = ttk.Combobox(row, textvariable=self.owner_choice, state='disabled', width=36)
        self.owner_box.pack(side='left')
        self.owner_box.bind('<<ComboboxSelected>>', lambda _: self.select_owner())
        self.next_connect = ttk.Button(row, style='Primary.TButton', command=lambda: self.show_step(1), state='disabled')
        self.bind_text(self.next_connect, 'Weiter')
        self.next_connect.pack(side='right')

    def step_template(self, parent):
        row = ttk.Frame(parent)
        row.pack(fill='x', pady=(0, 10))
        for text, action in (('PaddyZockt-Vorlage', lambda: self.activate_template(paddy())),
                             ('Einfaches Beispiel', lambda: self.activate_template(example())),
                             ('Bearbeiten / KI-Import', self.template_editor),
                             ('KI-Prompt kopieren', self.copy_prompt)):
            button = ttk.Button(row, command=action)
            self.bind_text(button, text)
            button.pack(side='left', padx=(0, 6))
        self.next_template = ttk.Button(row, style='Primary.TButton', command=lambda: self.show_step(2))
        self.bind_text(self.next_template, 'Weiter')
        self.next_template.pack(side='right')
        self.template_summary = ttk.Label(parent, style='Muted.TLabel')
        self.template_summary.pack(anchor='w', pady=(0, 8))
        holder = ttk.Frame(parent)
        holder.pack(fill='both', expand=True)
        self.template_tree = ttk.Treeview(holder, columns=('access',), show='tree headings', height=6)
        self.template_tree.heading('#0', text=self.tr('Channel'), anchor='w')
        self.template_tree.heading('access', text=self.tr('Zugang'), anchor='w')
        self.template_tree.column('#0', width=380)
        self.template_tree.column('access', width=380)
        scroll = ttk.Scrollbar(holder, command=self.template_tree.yview)
        self.template_tree.configure(yscrollcommand=scroll.set)
        self.template_tree.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')

    def step_preview(self, parent):
        row = ttk.Frame(parent)
        row.pack(fill='x', pady=(0, 10))
        self.preview_button = ttk.Button(row, style='Primary.TButton', command=self.start_preview)
        self.bind_text(self.preview_button, 'Vorschau erstellen')
        self.preview_button.pack(side='left')
        self.label(row, 'Dabei wird nur gelesen.', style='Muted.TLabel').pack(side='left', padx=10)
        self.next_preview = ttk.Button(row, style='Primary.TButton', command=lambda: self.show_step(3), state='disabled')
        self.bind_text(self.next_preview, 'Weiter')
        self.next_preview.pack(side='right')
        for text, action in (('Plan speichern', self.save_setup_plan), ('Details anzeigen', self.show_plan_details)):
            button = ttk.Button(row, command=action)
            self.bind_text(button, text)
            button.pack(side='right', padx=(0, 6))
        self.preview_card = self.card(parent)

    def step_apply(self, parent):
        card = self.card(parent)
        self.apply_summary = ttk.Label(card, style='Card.Value.TLabel', wraplength=780, justify='left')
        self.apply_summary.pack(anchor='w')
        self.label(card, 'Vor der ersten Änderung wird automatisch ein Backup erstellt.',
                   style='Card.Muted.TLabel').pack(anchor='w', pady=(4, 10))
        sync = ttk.Checkbutton(card, variable=self.keep_sync, style='Card.TCheckbutton')
        self.bind_text(sync, 'Danach Rollenwechsel automatisch abgleichen, solange Forge offen ist')
        sync.pack(anchor='w')
        dry = ttk.Checkbutton(card, variable=self.dry, style='Card.TCheckbutton', command=self.refresh_wizard)
        self.bind_text(dry, 'Testlauf: nichts am Server ändern')
        dry.pack(anchor='w')
        self.dry_control = dry
        self.apply_button = ttk.Button(card, style='Primary.TButton', command=self.apply_setup, state='disabled')
        self.apply_button.pack(anchor='w', pady=(12, 0))
        self.result_label = ttk.Label(parent, style='Success.TLabel', wraplength=820, justify='left')
        self.result_label.pack(anchor='w', pady=(10, 0))

    # ---------------------------------------------------------------- Anzeige
    def show_step(self, index):
        self.step = index
        for number, frame in enumerate(self.steps):
            frame.pack_forget()
        self.steps[index].pack(fill='both', expand=True)
        self.refresh_wizard()

    def ready_steps(self):
        """Welche Schritte sind erledigt?"""
        connected = bool(self.owner_target and self.protected_ids)
        planned = bool(self.plan) and self.plan[1].get('template_sha256') == digest(self.active_template)
        return [connected, True, planned and not self.plan[1]['blockers'], False]

    def refresh_wizard(self):
        if not hasattr(self, 'steps'):
            return
        done = self.ready_steps()
        for number, button in enumerate(self.step_buttons):
            if number == self.step:
                style = 'Selected.Step.TButton'
            else:
                style = 'Done.Step.TButton' if done[number] and done[0] else 'Step.TButton'
            button.configure(style=style)
        self.next_connect.configure(state='normal' if done[0] else 'disabled')
        self.refresh_template_view()
        self.refresh_preview_view()

    def refresh_template_view(self):
        template = self.active_template
        self.template_summary.configure(text=self.tr(
            f'{template["name"]}: {len(template["channels"])} Channels, {len(template["groups"])} Gruppen'))
        tree = self.template_tree
        tree.delete(*tree.get_children())
        for channel in template['channels']:
            if channel.get('spacer'):
                access = 'Überschrift / Trennlinie'
            elif channel.get('access') == 'restricted':
                access = ', '.join(channel['allowed_groups'])
            else:
                access = 'öffentlich'
            parent = channel.get('parent') or ''
            tree.insert(parent, 'end', iid=channel['id'], text=channel['name'], values=(self.tr(access),), open=True)

    def refresh_preview_view(self):
        for child in self.preview_card.winfo_children():
            child.destroy()
        done = self.ready_steps()
        plan = self.plan[1] if self.plan and self.plan[1].get('template_sha256') == digest(self.active_template) else None
        self.next_preview.configure(state='normal' if done[2] else 'disabled')
        if plan is None:
            ttk.Label(self.preview_card, style='Card.Muted.TLabel',
                      text=self.tr('Noch keine Vorschau für diese Vorlage.')).pack(anchor='w')
            self.apply_summary.configure(text=self.tr('Eingerichtet. Für weitere Änderungen eine neue Vorschau erstellen.'
                                                      if self.finished else 'Erstelle zuerst eine Vorschau.'))
            self.apply_button.configure(state='disabled', text=self.tr('Jetzt einrichten'))
            return
        for index, (name, count) in enumerate(plan_rows(plan)):
            style = 'Card.Value.TLabel' if count else 'Card.Muted.TLabel'
            ttk.Label(self.preview_card, text=self.tr(name), style=style).grid(row=index, column=0, sticky='w', pady=1)
            ttk.Label(self.preview_card, text=str(count), style=style).grid(row=index, column=1, sticky='e', pady=1)
        self.preview_card.columnconfigure(0, weight=1)
        row = len(plan_rows(plan))
        text = '\n'.join('• ' + b for b in plan['blockers']) if plan['blockers'] else self.tr('Keine Blocker')
        ttk.Label(self.preview_card, text=text, wraplength=780, justify='left',
                  style='Danger.TLabel' if plan['blockers'] else 'Success.TLabel',
                  background=self.palette['panel']).grid(row=row, column=0, columnspan=2, sticky='w', pady=(8, 0))
        count = total_changes(plan)
        target = self.plan[0]
        self.apply_summary.configure(text=self.tr(
            f'{count} Änderungen auf {target.host}, Server {target.sid} · Vorlage „{self.active_template["name"]}“'))
        label = 'Testlauf starten' if self.dry.get() else 'Jetzt einrichten'
        self.apply_button.configure(state='normal' if done[2] else 'disabled', text=self.tr(label))

    def toggle_log(self):
        if self.log_open.get():
            self.log_box.pack(fill='x', pady=(6, 0))
        else:
            self.log_box.pack_forget()

    def log_line(self, text):
        box = self.log_box
        box.configure(state='normal')
        box.insert('end', f'{time.strftime("%H:%M:%S")}  {self.tr(text)}\n')
        if int(box.index('end-1c').split('.')[0]) > 600:
            box.delete('1.0', '101.0')
        box.see('end')
        box.configure(state='disabled')

    def busy(self, active, text=''):
        """Fortschrittsbalken: läuft hin und her, solange die Dauer unbekannt ist."""
        self.progress.stop()
        if active:
            self.progress.configure(mode='indeterminate')
            self.progress.start(14)
        else:
            self.progress.configure(mode='determinate', value=0)
        self.progress_label.configure(text=self.tr(text))

    def on_reading(self, message):
        state = self.progress_state
        if state is None or state['done'] == 0 or state['done'] >= state['total']:
            phase = 'Abschlussprüfung läuft' if state and state['done'] else 'Server wird gelesen'
            self.progress_label.configure(text=f'{self.tr(phase)} · {self.tr(message)}')
            if str(self.progress.cget('mode')) != 'indeterminate':
                self.busy(True, phase)

    def on_change(self, text, counts):
        self.log_line(text)
        state = self.progress_state
        if state is None or not counts:
            return
        if state['done'] == 0:
            state['started'] = time.monotonic()
        state['done'] = min(state['done'] + 1, state['total'])
        self.progress.stop()
        self.progress.configure(mode='determinate', value=100 * state['done'] / state['total'])
        rest = remaining_seconds(state['done'], state['total'], time.monotonic() - state['started'], self.preview_seconds)
        suffix = f' · {self.tr("noch etwa " + format_duration(rest))}' if rest and state['done'] > 3 else ''
        self.progress_label.configure(text=self.tr(f'Änderung {state["done"]} von {state["total"]}') + suffix)

    def finish_progress(self, success, text, complete=False):
        self.progress_state = None
        self.busy(False, text)
        if success and complete:
            self.progress.configure(value=100)
        self.log_line(text)

    # ---------------------------------------------------------------- Aktionen
    def connect_server(self):
        if self.running:
            return
        self.owner_target = None
        self.protected_ids = ()
        self.plan = None

        def job(q, w):
            info = q.run('serverinfo')
            return w.target, inventory(q), (info[0].get('virtualserver_name', '') if info else '')

        def done(result):
            target, state, name = result
            self.connected_target = target
            self.server_label = name
            regular = [g for g in state['groups'] if str(g['type']) == '1']
            self.owner_groups = {f'{g["name"]}  (ID {g["sgid"]})': str(g['sgid']) for g in regular}
            self.owner_box.configure(values=list(self.owner_groups), state='readonly')
            wanted = [self.active_template.get('owner_name', '').lower(), *OWNER_NAMES]
            matches = [label for label, g in zip(self.owner_groups, regular) if g['name'].lower() in wanted]
            self.owner_choice.set(matches[0] if len(matches) == 1 else '')
            self.connection_status.configure(style='Success.TLabel')
            self.connection_text.set(f'● Verbunden mit {name or target.host}')
            self.preferences.save(connection=dict(host=target.host, port=self.port.get(), sid=self.sid.get(),
                                                  user=self.user.get()))
            self.finish_progress(True, 'Verbunden.')
            self.select_owner()
            self.status.set('Verbunden.')
        self.busy(True, 'Verbinde …')
        self.log_line('Verbinde …')
        self.launch(job, done)

    def select_owner(self):
        gid = self.owner_groups.get(self.owner_choice.get())
        if gid:
            self.owner_target = self.connected_target
            self.protected_ids = (gid,)
        else:
            self.owner_target = None
            self.protected_ids = ()
        self.plan = None
        self.refresh_wizard()

    def activate_template(self, template):
        if self.running:
            self.dialogs.showinfo('Vorgang läuft', 'Vorlagen nach Abschluss des laufenden Vorgangs bearbeiten.')
            return
        self.active_template = deepcopy(template)
        self.plan = None
        self.rights_plan = None
        self.sync_enabled.set(False)
        self.sync_context = None
        self.preferences.save(template=self.active_template)
        self.template_name.set(self.active_template['name'])
        self.status.set('Vorlage aktiv: ' + self.active_template['name'] + ' · neue Setup-Vorschau erforderlich')
        self.refresh_wizard()

    def copy_prompt(self):
        self.clipboard_clear()
        self.clipboard_append(AI_PROMPT)
        self.status.set('KI-Prompt in die Zwischenablage kopiert.')
        self.text_window('KI-Prompt · in Zwischenablage kopiert', AI_PROMPT)

    def start_preview(self):
        if self.running:
            return
        if not (self.owner_target and self.protected_ids):
            self.dialogs.showinfo('Setup', 'Zuerst verbinden und die Owner-Gruppe wählen.')
            self.show_step(0)
            return
        self.result_label.configure(text='')
        self.finished = False
        self.show_setup_plan()
        if self.running:
            self.preview_started = time.monotonic()
            self.progress_state = None
            self.busy(True, 'Server wird gelesen')
            self.log_line('Vorschau wird erstellt (nur lesen) …')

    def show_plan_details(self):
        if not self.plan:
            self.dialogs.showinfo('Setup', 'Zuerst eine Vorschau erstellen.')
            return
        self.text_window('Setup-Vorschau / Soll-Ist', json.dumps(self.plan[1], ensure_ascii=False, indent=2))
