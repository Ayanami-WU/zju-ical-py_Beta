"""Development bootstrap must never replace an installation's existing secrets."""

import tempfile
import unittest
from pathlib import Path

from cryptography.fernet import Fernet

from tools.init_service import initialize


class DevSetupTests(unittest.TestCase):
    def test_new_installation_and_repeat_preserve_key(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env.example").write_text("PUBLIC_URL=http://localhost:5273\n")
            initialize(root)
            key = (root / ".secrets/zjuical.key").read_bytes().strip()
            Fernet(key)
            password = (root / ".secrets/postgres-password").read_text().strip()
            self.assertIn(password, (root / ".secrets/database-url").read_text())
            with self.assertRaises(ValueError):
                initialize(root)
            self.assertEqual((root / ".secrets/zjuical.key").read_bytes().strip(), key)
            self.assertEqual((root / ".secrets").stat().st_mode & 0o777, 0o700)

    def test_existing_configuration_without_key_is_not_reinitialized(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env").write_text("existing installation")
            with self.assertRaises(ValueError):
                initialize(root)
            self.assertFalse((root / ".secrets").exists())
