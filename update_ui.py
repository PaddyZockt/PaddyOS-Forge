"""Der Update-Knopf unten in der Seitenleiste: suchen, nachfragen, laden, neu starten."""
import sys
import threading
import tkinter as tk
import webbrowser

import updater
from version import VERSION

CHECK_EVERY = 6 * 3600 * 1000


class Updates:
    def init_updates(self):
        """Nach dem Fensteraufbau. Automatisch gesucht wird nur im fertigen Programm."""
        self.update_release = None
        self.update_busy = False
        self.update_manual = False
        if getattr(sys, 'frozen', False):
            self.after(4000, self.periodic_update_check)

    def periodic_update_check(self):
        if self.auto_update.get():
            self.check_for_update(manual=False)
        self.after(CHECK_EVERY, self.periodic_update_check)

    def save_update_setting(self):
        self.preferences.save(auto_update=bool(self.auto_update.get()))

    def set_update_text(self, text, enabled=True):
        self.update_button.configure(text=self.tr(text), state='normal' if enabled else 'disabled')

    def update_click(self):
        if self.update_release:
            self.offer_update()
        else:
            self.check_for_update(manual=True)

    def _background(self, job):
        """Netzwerk laeuft nebenher; Ergebnisse kommen ueber die Ereignisschlange zurueck."""
        self.update_busy = True

        def work():
            try:
                job()
            except Exception as exc:  # noqa: BLE001 - ein Update darf das Programm nie beenden
                message = str(exc) if isinstance(exc, updater.UpdateError) else type(exc).__name__
                self.events.put(('update', ('error', message)))
        threading.Thread(target=work, daemon=True).start()

    def check_for_update(self, manual=False):
        if self.update_busy:
            return
        self.update_manual = manual
        self.set_update_text('Suche …', False)
        self._background(lambda: self.events.put(('update', ('checked', updater.check(VERSION)))))

    def offer_update(self):
        release = self.update_release
        if self.running or self.update_busy:
            self.dialogs.showinfo('Update', 'Bitte den laufenden Vorgang zuerst abschließen lassen.')
            return
        english = self.language == 'en'
        notes = release['notes'].strip()
        if len(notes) > 900:
            notes = notes[:900] + ' …'
        target = updater.install_folder()
        if target is None:
            question = ('This copy cannot update itself. Open the download page?' if english else
                        'Diese Fassung kann sich nicht selbst aktualisieren (Quellcode oder schreibgeschützter Ordner). '
                        'Download-Seite öffnen?')
        else:
            question = ('Download and install now? Forge restarts. Settings and backups stay.' if english else
                        'Jetzt herunterladen und installieren? Forge startet danach neu. Einstellungen und Backups bleiben.')
        if not self.dialogs.askyesno('Update', f'Version {release["version"]}\n\n{notes}\n\n{question}', parent=self):
            return
        if target is None:
            webbrowser.open(updater.RELEASES_PAGE)
            return
        self.set_update_text('Lade Update …', False)
        last = [-1]

        def progress(done, total):
            percent = done * 100 // total
            if percent != last[0]:
                last[0] = percent
                self.events.put(('update', ('progress', percent)))

        def job():
            staged = updater.download(release, self.updates_folder(), progress)
            self.events.put(('update', ('ready', (staged, target))))
        self._background(job)

    def on_update_event(self, event):
        kind, value = event
        if kind == 'progress':
            self.update_button.configure(text=f'Update {value} %')
            return
        self.update_busy = False
        if kind == 'checked':
            self.update_release = value
            if value:
                self.set_update_text(f'Update: {value["version"]}')
                self.status.set(f'Version {value["version"]} ist verfügbar. Klicke unten links auf den Update-Knopf.')
            else:
                self.set_update_text('Nach Updates suchen')
                if self.update_manual:
                    self.dialogs.showinfo('Update', f'PaddyOS Forge ist aktuell (Version {VERSION}).')
        elif kind == 'ready':
            staged, target = value
            if self.running:
                # Waehrend des Ladens wurde ein Servervorgang gestartet: spaeter erneut anbieten.
                self.set_update_text(f'Update: {self.update_release["version"]}')
                return
            try:
                updater.hand_over(staged, target)
            except OSError as exc:
                self.on_update_event(('error', f'Neustart nicht möglich: {type(exc).__name__}'))
                return
            self.closing.set()
            self.destroy()
        elif kind == 'error':
            release = self.update_release
            self.set_update_text(f'Update: {release["version"]}' if release else 'Nach Updates suchen')
            if release or self.update_manual:
                try:
                    self.dialogs.showerror('Update', value)
                except tk.TclError:
                    pass
