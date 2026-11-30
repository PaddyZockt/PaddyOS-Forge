"""Updates von der eigenen GitHub-Releaseseite: suchen, laden, pruefen, einspielen.

Sicherheitsregeln:
- Nur die feste Projektadresse, nur HTTPS, nur neuere Versionen.
- Das Paket wird mit der SHA-256-Pruefsumme verglichen, die GitHub zum Release fuehrt.
- Nichts passiert ohne Klick des Nutzers. Programmdaten und Backups bleiben unberuehrt.
- Beim Einspielen wird die alte Fassung aufgehoben und bei einem Fehler zurueckgeholt.

Grenze: Die Pruefsumme schuetzt vor beschaedigten oder ausgetauschten Downloads,
nicht davor, dass jemand das GitHub-Konto selbst uebernimmt. Dafuer braeuchte es eine Signatur.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

REPOSITORY = 'PaddyZockt/PaddyOS-Forge'
API_URL = f'https://api.github.com/repos/{REPOSITORY}/releases?per_page=20'
DOWNLOAD_PREFIX = f'https://github.com/{REPOSITORY}/releases/download/'
RELEASES_PAGE = f'https://github.com/{REPOSITORY}/releases'
PACKAGE_FOLDER = 'PaddyOSForge'
EXE_NAME = 'PaddyOSForge.exe'
# Nur diese Eintraege des Programmordners werden ersetzt; alles andere bleibt liegen.
PROGRAM_ITEMS = (EXE_NAME, '_internal', 'examples', 'LICENSE', 'README.md')
BACKUP_FOLDER = '_vorherige_version'
MAX_DOWNLOAD = 200 * 1024 * 1024
MAX_UNPACKED = 600 * 1024 * 1024


class UpdateError(RuntimeError):
    pass


def parse_version(text):
    """'v0.10.1' -> (0, 10, 1). Alles andere ist keine Version."""
    match = re.fullmatch(r'v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})', str(text).strip())
    return tuple(int(part) for part in match.groups()) if match else None


def pick_release(releases, current):
    """Die hoechste veroeffentlichte Version oberhalb der laufenden, mit pruefbarem Windows-Paket."""
    best = None
    for release in releases if isinstance(releases, list) else []:
        if not isinstance(release, dict) or release.get('draft'):
            continue
        version = parse_version(release.get('tag_name'))
        if not version or version <= parse_version(current):
            continue
        number = '.'.join(map(str, version))
        wanted = f'PaddyOSForge-{number}-windows.zip'
        for asset in release.get('assets') or []:
            url = str(asset.get('browser_download_url', ''))
            digest = str(asset.get('digest') or '')
            size = asset.get('size')
            if (asset.get('name') == wanted and url.startswith(DOWNLOAD_PREFIX)
                    and re.fullmatch(r'sha256:[0-9a-f]{64}', digest)
                    and isinstance(size, int) and 0 < size <= MAX_DOWNLOAD):
                if not best or version > parse_version(best['version']):
                    best = dict(version=number, url=url, sha256=digest[7:], size=size,
                                notes=str(release.get('body') or '')[:4000])
    return best


def _open(url, timeout=20):
    if not url.startswith('https://'):
        raise UpdateError('Nur HTTPS ist erlaubt.')
    request = urllib.request.Request(url, headers={'User-Agent': 'PaddyOSForge-Updater',
                                                   'Accept': 'application/vnd.github+json'})
    return urllib.request.urlopen(request, timeout=timeout)


def check(current, opener=_open):
    """Gibt das neuere Release zurueck oder None, wenn die laufende Version aktuell ist."""
    try:
        with opener(API_URL) as response:
            releases = json.loads(response.read(4 * 1024 * 1024).decode('utf-8'))
    except (OSError, ValueError) as exc:
        raise UpdateError(f'Update-Suche nicht moeglich: {type(exc).__name__}') from exc
    return pick_release(releases, current)


def download(release, folder, progress=None, opener=_open):
    """Laedt das Paket, prueft Groesse und Pruefsumme und entpackt es. Rueckgabe: Programmordner."""
    folder = Path(folder) / release['version']
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    archive = folder / 'paket.zip'
    checksum = hashlib.sha256()
    received = 0
    try:
        with opener(release['url']) as response, archive.open('wb') as target:
            while chunk := response.read(256 * 1024):
                received += len(chunk)
                if received > release['size']:
                    raise UpdateError('Der Download ist groesser als angekuendigt.')
                checksum.update(chunk)
                target.write(chunk)
                if progress:
                    progress(received, release['size'])
        if received != release['size'] or checksum.hexdigest() != release['sha256']:
            raise UpdateError('Pruefsumme oder Groesse stimmt nicht. Das Update wurde verworfen.')
        program = unpack(archive, folder)
    except (OSError, zipfile.BadZipFile) as exc:
        shutil.rmtree(folder, ignore_errors=True)
        raise UpdateError(f'Download oder Entpacken fehlgeschlagen: {type(exc).__name__}') from exc
    except UpdateError:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    archive.unlink(missing_ok=True)
    return program


def unpack(archive, folder):
    """Entpackt nur Dateien, die sicher innerhalb des Zielordners landen."""
    root = Path(folder).resolve()
    with zipfile.ZipFile(archive) as package:
        if sum(item.file_size for item in package.infolist()) > MAX_UNPACKED:
            raise UpdateError('Das Paket ist entpackt zu gross.')
        for item in package.infolist():
            name = item.filename.replace('\\', '/')
            destination = (root / name).resolve()
            if not name.startswith(PACKAGE_FOLDER + '/') or not destination.is_relative_to(root / PACKAGE_FOLDER):
                raise UpdateError('Das Paket enthaelt eine unerwartete Datei: ' + name[:80])
        package.extractall(root)
    program = root / PACKAGE_FOLDER
    if not is_program_folder(program):
        raise UpdateError('Im Paket fehlt das Programm.')
    return program


def is_program_folder(path):
    path = Path(path)
    return (path / EXE_NAME).is_file() and (path / '_internal').is_dir()


def install_folder():
    """Ordner des laufenden Programms, falls es als EXE laeuft und beschreibbar ist, sonst None."""
    if not getattr(sys, 'frozen', False):
        return None
    folder = Path(sys.executable).resolve().parent
    if not is_program_folder(folder):
        return None
    probe = folder / '.update-schreibtest'
    try:
        probe.write_text('ok', encoding='ascii')
        probe.unlink()
    except OSError:
        return None
    return folder


def replace_program(source, target, attempts=20, pause=0.5):
    """Tauscht die Programmdateien in `target` gegen die aus `source`. Alt bleibt als Sicherung."""
    source, target = Path(source).resolve(), Path(target).resolve()
    if not is_program_folder(source) or not is_program_folder(target) or source == target:
        raise UpdateError('Quelle oder Ziel ist kein PaddyOS-Forge-Ordner.')
    backup = target / BACKUP_FOLDER
    shutil.rmtree(backup, ignore_errors=True)
    backup.mkdir()
    moved, copied = [], []
    try:
        for name in PROGRAM_ITEMS:
            old = target / name
            if old.exists():
                for attempt in range(attempts):
                    try:
                        os.replace(old, backup / name)
                        break
                    except PermissionError:
                        # Windows gibt Dateien kurz nach Programmende noch nicht frei.
                        if attempt == attempts - 1:
                            raise
                        time.sleep(pause)
                moved.append(name)
        for name in PROGRAM_ITEMS:
            new = source / name
            if new.is_dir():
                copied.append(name)
                shutil.copytree(new, target / name)
            elif new.is_file():
                copied.append(name)
                shutil.copy2(new, target / name)
    except OSError as exc:
        for name in copied:
            item = target / name
            shutil.rmtree(item) if item.is_dir() else item.unlink(missing_ok=True)
        for name in moved:
            os.replace(backup / name, target / name)
        raise UpdateError(f'Einspielen fehlgeschlagen, alte Version wiederhergestellt: {type(exc).__name__}') from exc


def wait_for_exit(pid, seconds=90):
    """Wartet unter Windows, bis der alte Prozess beendet ist."""
    if sys.platform != 'win32' or pid <= 0:
        return True
    import ctypes
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(0x00100000, False, pid)   # nur "auf Ende warten"
    if not handle:
        return True
    try:
        return kernel.WaitForSingleObject(ctypes.c_void_p(handle), seconds * 1000) == 0
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


def start(exe, arguments, folder):
    """Startet eine PaddyOS-Forge-EXE als eigenstaendiges Programm."""
    environment = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT='1')
    subprocess.Popen([str(exe), *arguments], cwd=str(folder), env=environment, close_fds=True)


def hand_over(staged, target):
    """Aus dem laufenden Programm: die neue EXE uebernimmt das Einspielen. Danach sofort beenden."""
    staged = Path(staged)
    start(staged / EXE_NAME, ['--apply-update', str(target), str(os.getpid())], staged)


def apply_update(target, old_pid, restart=True):
    """Laeuft in der neuen, entpackten EXE: warten, tauschen, neu starten."""
    source = Path(sys.executable).resolve().parent
    if not wait_for_exit(int(old_pid)):
        raise UpdateError('Das alte Programm laeuft noch.')
    replace_program(source, target)
    if restart:
        start(Path(target) / EXE_NAME, ['--updated'], target)


def cleanup(updates_folder, target=None):
    """Nach einem erfolgreichen Start: Downloads und die Sicherung der alten Version entfernen."""
    shutil.rmtree(updates_folder, ignore_errors=True)
    if target and is_program_folder(target):
        shutil.rmtree(Path(target) / BACKUP_FOLDER, ignore_errors=True)
