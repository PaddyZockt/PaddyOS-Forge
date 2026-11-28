"""Gruppenicons: eindeutige Dateien, enger Upload, Zuweisung und Umbenennen."""
import socket
import struct
import threading
import unittest
import zlib
from unittest.mock import patch
from icons import ICONS, png, icon_id, permission_value
from query import Query, escape
from rights_transport import validate_write
from templates import GROUP_ICONS, GROUP_RENAMES
import test_layout_profiles as layout


class IconFileTests(unittest.TestCase):
    def test_every_icon_is_a_valid_16x16_png_with_stable_id(self):
        ids = set()
        for name in ICONS:
            data = png(name)
            self.assertEqual(data[:8], b'\x89PNG\r\n\x1a\n')
            self.assertEqual(struct.unpack('>II', data[16:24]), (16, 16))
            start = data.index(b'IDAT') + 4
            length = struct.unpack('>I', data[start - 8:start - 4])[0]
            self.assertEqual(len(zlib.decompress(data[start:start + length])), 16 * (1 + 16 * 4))
            self.assertEqual(png(name), data)
            self.assertTrue(-2**31 <= permission_value(name) < 2**31)
            self.assertEqual(permission_value(name) % 2**32, icon_id(name))
            ids.add(icon_id(name))
        self.assertEqual(len(ids), len(ICONS))

    def test_only_bundled_icons_may_be_uploaded_or_assigned(self):
        data = png('crown')
        good = dict(clientftfid=1, name=f'/icon_{icon_id("crown")}', cid=0, cpw='', size=len(data), overwrite=1, resume=0)
        validate_write('ftinitupload', good)
        for change in (dict(name='/icon_1'), dict(cid=5), dict(size=10), dict(name='../x')):
            with self.assertRaises(ValueError):
                validate_write('ftinitupload', dict(good, **change))
        assign = dict(sgid='9', permsid='i_icon_id', permvalue=permission_value('crown'), permnegated=0, permskip=0)
        validate_write('servergroupaddperm', assign)
        with self.assertRaises(ValueError):
            validate_write('servergroupaddperm', dict(assign, permvalue=12345))

    def test_upload_sends_key_and_file_then_confirms(self):
        data = png('shield')
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        listener.settimeout(5)
        self.addCleanup(listener.close)
        received = []

        def serve():
            connection, _ = listener.accept()
            with connection:
                while chunk := connection.recv(4096):
                    received.append(chunk)
        thread = threading.Thread(target=serve)
        thread.start()
        q = object.__new__(Query)
        q.host = '127.0.0.1'
        q.sent = []

        def exchange(command):
            q.sent.append(command)
            if command.startswith('ftinitupload'):
                return f'clientftfid=1 serverftfid=2 ftkey=abc123 port={listener.getsockname()[1]}'
            return f'cid=0 name={escape("/icon_" + str(icon_id("shield")))} size={len(data)}'
        q._exchange = exchange
        q.upload_icon(data)
        thread.join(5)
        self.assertEqual(b''.join(received), b'abc123' + data)
        self.assertTrue(q.sent[0].startswith('ftinitupload '))
        self.assertIn('cpw= ', q.sent[0])

    def test_rejected_upload_stops(self):
        q = object.__new__(Query)
        q.host = '127.0.0.1'
        q._exchange = lambda command: r'clientftfid=1 status=2050 msg=failed'
        with patch('query.socket.create_connection') as connect, self.assertRaises(ValueError):
            q.upload_icon(png('lock'))
        connect.assert_not_called()


class IconSetupTests(unittest.TestCase):
    # Gleiche Ausgangslage wie die Layout-Tests, ohne deren Tests doppelt auszufuehren.
    setUp = layout.LayoutTests.setUp
    workflow = layout.LayoutTests.workflow
    apply = layout.LayoutTests.apply

    def test_existing_emoji_groups_are_renamed_and_every_group_gets_its_icon(self):
        for index, old in enumerate(GROUP_RENAMES.values()):
            gid = str(20 + index)
            self.q.groups.append(dict(sgid=gid, name=old, type='1', n_member_addp='100'))
            self.q.gp[gid] = {}
            self.q.members[gid] = []
        self.assertEqual(len(self.workflow().preview()['group_renames']), len(GROUP_RENAMES))
        self.apply()
        names = {g['name']: g['sgid'] for g in self.q.groups}
        self.assertFalse(set(GROUP_RENAMES.values()) & set(names))
        self.assertEqual(names['Administrator'], '20')
        for group, icon in GROUP_ICONS.items():
            self.assertEqual(self.q.gp[names[group]]['i_icon_id']['value'], permission_value(icon), group)
        self.assertEqual(len(self.q.uploads), len(GROUP_ICONS))
        again = self.workflow().preview()
        self.assertFalse(again['icon_operations'] or again['group_renames'])

    def test_icon_value_reported_unsigned_counts_as_set(self):
        self.apply()
        for permissions in self.q.gp.values():
            if 'i_icon_id' in permissions:
                permissions['i_icon_id']['value'] %= 2**32
        self.assertFalse(self.workflow().preview()['icon_operations'])

    def test_failed_upload_assigns_nothing(self):
        def fail(data):
            raise ValueError('no file transfer')
        self.q.upload_icon = fail
        with self.assertRaises(Exception):
            self.apply()
        self.assertFalse(any(f.get('permsid') == 'i_icon_id' for _, f in self.q.writes))


if __name__ == '__main__':
    unittest.main()
