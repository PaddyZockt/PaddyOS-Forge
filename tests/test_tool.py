"""Das Terminal-Werkzeug: ohne Bestaetigung wird nichts geschrieben."""
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tools'))
import einrichten
from test_layout_profiles import OldLayoutServer


class Server(OldLayoutServer):
    def run(self, command, **fields):
        if command == 'use':
            return []
        return super().run(command, **fields)

    def close(self):
        pass


class ToolTests(unittest.TestCase):
    def start(self, answer):
        server = Server()
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, patch.object(einrichten, 'DATEN', Path(folder)), \
                patch.object(einrichten, 'Query', lambda *a, **kw: server), \
                patch('getpass.getpass', return_value='not-a-production-password'), \
                patch('builtins.input', return_value=answer), redirect_stdout(output):
            code = einrichten.main(['--host', 'test', '--owner-gruppe', '6'])
        return server, code, output.getvalue()

    def test_anything_but_the_confirmation_changes_nothing(self):
        server, code, text = self.start('ja')
        self.assertEqual(code, 0)
        self.assertFalse(server.writes)
        self.assertIn('Server Admin -> 👑 Owner', text)

    def test_confirmed_run_applies_and_never_prints_the_password(self):
        server, code, text = self.start('SETUP+SYNC')
        self.assertEqual(code, 0, text)
        self.assertIn('ERFOLG', text)
        self.assertEqual(server.groups[0]['name'], '👑 Owner')
        self.assertNotIn('not-a-production-password', text)


if __name__ == '__main__':
    unittest.main()
