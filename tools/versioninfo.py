"""Schreibt die Datei-Eigenschaften der EXE (Produktname, Version, Herausgeber) fuer PyInstaller.

Aufruf:  python tools/versioninfo.py version_info.txt
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from version import APP_NAME, VERSION


def render(name=APP_NAME, version=VERSION):
    numbers = tuple(int(part) for part in version.split('.'))
    numbers = (numbers + (0, 0, 0, 0))[:4]
    texts = {
        'CompanyName': 'PaddyOS (PaddyZockt)',
        'FileDescription': f'{name} - TeamSpeak-Server einrichten',
        'FileVersion': version,
        'InternalName': 'PaddyOSForge',
        'LegalCopyright': 'Copyright (c) 2026 PaddyZockt, MIT License',
        'OriginalFilename': 'PaddyOSForge.exe',
        'ProductName': name,
        'ProductVersion': version,
    }
    strings = ',\n        '.join(f'StringStruct({key!r}, {value!r})' for key, value in texts.items())
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
        {strings}])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


if __name__ == '__main__':
    Path(sys.argv[1] if len(sys.argv) > 1 else 'version_info.txt').write_text(render(), encoding='utf-8')
