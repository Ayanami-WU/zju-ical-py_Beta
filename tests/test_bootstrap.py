import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server.bootstrap import prepare, private_bytes


class BootstrapTests(unittest.TestCase):
    def test_root_requires_explicit_opt_in(self):
        with patch("os.geteuid", return_value=0), patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            prepare()

    def test_injected_files_reject_symlinks_and_oversize(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "original").write_bytes(b"synthetic-secret")
            (root / "link").symlink_to(root / "original")
            with self.assertRaises(OSError):
                private_bytes(root / "link")
            (root / "oversize").write_bytes(b"x" * 65537)
            with self.assertRaises(ValueError):
                private_bytes(root / "oversize")

    @unittest.skipUnless(sys.platform == "linux" and os.geteuid() == 0, "needs disposable Linux root test process")
    def test_root_owned_secret_handoff_drops_privileges_and_preserves_input(self):
        with tempfile.TemporaryDirectory(dir="/dev/shm") as folder:
            original = Path(folder) / "injected"
            original.write_bytes(b"synthetic-secret")
            original.chmod(0o400)
            script = '''
import json,os,shutil
from pathlib import Path
from server.bootstrap import prepare
folder=prepare(); path=Path(os.environ['ZJUICAL_KEY_FILE'])
assert path.read_bytes()==b'synthetic-secret'
assert os.getuid()==10001 and os.getgid()==10001 and os.getgroups()==[]
assert path.stat().st_uid==10001 and path.stat().st_mode&0o777==0o600
assert folder.stat().st_mode&0o777==0o700
assert os.environ['PGSSLKEY']==str(path)
assert 'NoNewPrivs:\\t1' in Path('/proc/self/status').read_text()
print(json.dumps({'uid':os.getuid(),'private_input_readable':True}))
shutil.rmtree(folder)
'''
            env = {**os.environ, "ZJUICAL_BOOTSTRAP_SECRETS": "true", "ZJUICAL_KEY_FILE": str(original), "PGSSLKEY": str(original)}
            result = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, "Isolated bootstrap failed; details suppressed")
            self.assertEqual(json.loads(result.stdout), {"uid": 10001, "private_input_readable": True})
            self.assertEqual(original.read_bytes(), b"synthetic-secret")
            self.assertEqual(original.stat().st_mode & 0o777, 0o400)
