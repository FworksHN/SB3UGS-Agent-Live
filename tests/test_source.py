"""No network, SB3UGS, or third-party packages needed."""
from pathlib import Path
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT=Path(__file__).resolve().parents[1]

def load(name):
    spec=importlib.util.spec_from_file_location(name,ROOT/(name+'.py'))
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

class TestSources(unittest.TestCase):
    def test_public_tree(self):
        pkg=load('package_source')
        pkg.verify(ROOT)
        with tempfile.TemporaryDirectory() as folder:
            out=Path(folder)/'test.zip'
            pkg.create(out)
            with zipfile.ZipFile(out) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(len(z.namelist()),len(pkg.FILES))
                for k in pkg.FILES:
                    self.assertEqual(z.read(pkg.PREFIX+k),(ROOT/k).read_bytes())
            with self.assertRaises(FileExistsError):
                pkg.create(out)

    def test_reject_extra_and_local_leak(self):
        pkg=load('package_source')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in pkg.FILES:
                dest=root/name
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes((ROOT/name).read_bytes())
            pkg.verify(root)
            extra=root/'hidden.dll'
            extra.write_bytes(b'MZ')
            with self.assertRaises(ValueError):
                pkg.verify(root)
            extra.unlink()
            (root/'README.md').write_text(chr(67)+':'+chr(92)+'Users'+chr(92)+'private')
            with self.assertRaises(ValueError):
                pkg.verify(root)

    def test_dependency_inventory(self):
        build=load('build')
        keys=build.RUNTIME
        self.assertEqual(len(keys),len(set(keys)))
        self.assertIn('plugins/UnityPlugin.dll',keys)
        self.assertFalse(any('bridge' in v.lower() or '..' in v or Path(v).is_absolute() for v in keys))

    def test_missing_inputs_fail_without_creating_output(self):
        with tempfile.TemporaryDirectory() as temp:
            out=Path(temp)/'out'
            p=subprocess.run([sys.executable,'-B',ROOT/'build.py','--source',temp,'--runtime',temp,
                              '--out',out,'--check'],capture_output=True,timeout=30)
            self.assertNotEqual(p.returncode,0)
            self.assertFalse(out.exists())

if __name__=='__main__':
    unittest.main()
