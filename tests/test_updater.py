"""Updater: nur neuere, gepruefte Pakete; beim Fehler bleibt die alte Version. Ohne Netzwerk."""
import hashlib
import io
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
import updater


def package(extra=None):
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as z:
        z.writestr('PaddyOSForge/PaddyOSForge.exe', 'neu')
        z.writestr('PaddyOSForge/_internal/lib.txt', 'neu')
        z.writestr('PaddyOSForge/README.md', 'neu')
        for name, text in (extra or {}).items():
            z.writestr(name, text)
    return data.getvalue()


def release(version='0.10.0', content=b'x', **changes):
    name = f'PaddyOSForge-{version}-windows.zip'
    asset = dict(name=name, size=len(content), digest='sha256:' + hashlib.sha256(content).hexdigest(),
                 browser_download_url=updater.DOWNLOAD_PREFIX + f'v{version}/{name}')
    asset.update(changes)
    return dict(tag_name='v' + version, draft=False, prerelease=True, body='Neu', assets=[asset])


def opener(content):
    return lambda url: io.BytesIO(content)


def program(folder, text):
    folder = Path(folder)
    (folder / '_internal').mkdir(parents=True)
    (folder / '_internal' / 'lib.txt').write_text(text)
    (folder / 'PaddyOSForge.exe').write_text(text)
    return folder


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_versions_compare_as_numbers(self):
        self.assertGreater(updater.parse_version('v0.10.0'), updater.parse_version('0.9.2'))
        for bad in ('1.0', 'v1.0.0-beta', 'abc', ''):
            self.assertIsNone(updater.parse_version(bad))

    def test_picks_highest_newer_release_only(self):
        releases = [release('0.9.1'), release('0.10.0'), release('0.11.0'), dict(release('0.12.0'), draft=True)]
        self.assertEqual(updater.pick_release(releases, '0.9.2')['version'], '0.11.0')
        self.assertIsNone(updater.pick_release(releases, '0.11.0'))

    def test_foreign_address_missing_checksum_or_wrong_name_is_ignored(self):
        for change in (dict(browser_download_url='https://example.test/PaddyOSForge-0.10.0-windows.zip'),
                       dict(digest=None), dict(digest='sha256:abc'), dict(name='setup.exe'),
                       dict(size=updater.MAX_DOWNLOAD + 1)):
            self.assertIsNone(updater.pick_release([release(**change)], '0.9.2'), change)

    def test_check_reads_the_fixed_address(self):
        seen = []

        def fake(url):
            seen.append(url)
            return io.BytesIO(json.dumps([release()]).encode())
        self.assertEqual(updater.check('0.9.2', fake)['version'], '0.10.0')
        self.assertEqual(seen, [updater.API_URL])
        with self.assertRaises(updater.UpdateError):
            updater.check('0.9.2', opener(b'kein json'))

    def test_download_verifies_and_unpacks(self):
        content = package()
        info = updater.pick_release([release(content=content)], '0.9.2')
        steps = []
        folder = updater.download(info, self.root, lambda a, b: steps.append((a, b)), opener(content))
        self.assertTrue(updater.is_program_folder(folder))
        self.assertEqual(steps[-1], (len(content), len(content)))

    def test_tampered_download_is_discarded(self):
        content = package()
        info = updater.pick_release([release(content=content)], '0.9.2')
        for other in (content[:-1] + bytes([content[-1] ^ 1]), content + b'mehr', content[:50]):
            with self.assertRaises(updater.UpdateError):
                updater.download(info, self.root, opener=opener(other))
            self.assertFalse((self.root / '0.10.0').exists())

    def test_files_outside_the_program_folder_are_refused(self):
        for name in ('PaddyOSForge/../../boese.txt', 'anderes/datei.txt', '/absolut.txt'):
            content = package({name: 'x'})
            info = updater.pick_release([release(content=content)], '0.9.2')
            with self.assertRaises(updater.UpdateError):
                updater.download(info, self.root, opener=opener(content))
        self.assertFalse((self.root / 'boese.txt').exists())

    def test_replace_keeps_user_files_and_a_backup(self):
        target = program(self.root / 'installiert', 'alt')
        (target / 'meine-vorlage.json').write_text('bleibt')
        (target / '_internal' / 'weg.txt').write_text('alt')
        updater.replace_program(program(self.root / 'neu', 'neu'), target)
        self.assertEqual((target / 'PaddyOSForge.exe').read_text(), 'neu')
        self.assertFalse((target / '_internal' / 'weg.txt').exists())
        self.assertEqual((target / 'meine-vorlage.json').read_text(), 'bleibt')
        self.assertEqual((target / '_vorherige_version' / 'PaddyOSForge.exe').read_text(), 'alt')
        updater.cleanup(self.root / 'updates', target)
        self.assertFalse((target / '_vorherige_version').exists())

    def test_failed_copy_restores_the_old_version(self):
        target = program(self.root / 'installiert', 'alt')
        source = program(self.root / 'neu', 'neu')
        with patch('updater.shutil.copytree', side_effect=OSError('voll')):
            with self.assertRaises(updater.UpdateError):
                updater.replace_program(source, target)
        self.assertEqual((target / 'PaddyOSForge.exe').read_text(), 'alt')
        self.assertEqual((target / '_internal' / 'lib.txt').read_text(), 'alt')

    def test_never_replaces_a_foreign_folder(self):
        source = program(self.root / 'neu', 'neu')
        foreign = self.root / 'dokumente'
        foreign.mkdir()
        (foreign / 'README.md').write_text('wichtig')
        for target in (foreign, source):
            with self.assertRaises(updater.UpdateError):
                updater.replace_program(source, target)
        self.assertEqual((foreign / 'README.md').read_text(), 'wichtig')

    def test_source_checkout_never_updates_itself(self):
        self.assertIsNone(updater.install_folder())


if __name__ == '__main__':
    unittest.main()
