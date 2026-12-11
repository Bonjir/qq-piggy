import hashlib
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

import bootstrap


def fake_bundle(root, extra=None):
    root.mkdir()
    output = BytesIO()
    with zipfile.ZipFile(output, 'w') as z:
        for name in bootstrap.REQUIRED:
            z.writestr(name, b'test-fixture')
        if extra:
            z.writestr(extra, b'escape')
    data = output.getvalue()
    parts = []
    for i, chunk in enumerate((data[:50], data[50:]), 1):
        name = f'fixture.zip.part{i:03}'
        (root / name).write_bytes(chunk)
        parts.append(dict(file=name, size=len(chunk), sha256=hashlib.sha256(chunk).hexdigest()))
    with zipfile.ZipFile(BytesIO(data)) as z:
        expanded = sum(i.file_size for i in z.infolist())
    manifest = dict(version='test', size=len(data), unpacked_size=expanded,
                    sha256=hashlib.sha256(data).hexdigest(), parts=parts)
    (root / 'manifest.json').write_text(json.dumps(manifest))
    return data


class BootstrapTests(unittest.TestCase):
    def test_install_offline_and_preserve_existing_state(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            fake_bundle(root / 'bundle')
            target = root / 'napcat'
            bootstrap.install_bundle(target, root / 'bundle')
            private = target / 'local-state.txt'
            private.write_text('do not replace')
            bootstrap.install_bundle(target, root / 'bundle')
            self.assertEqual(private.read_text(), 'do not replace')

    def test_corrupted_part_never_installs(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            fake_bundle(root / 'bundle')
            (root / 'bundle/fixture.zip.part002').write_bytes(b'corrupt')
            with self.assertRaises(ValueError):
                bootstrap.install_bundle(root / 'napcat', root / 'bundle')
            self.assertFalse((root / 'napcat').exists())

    def test_traversal_never_extracts(self):
        for path in ('../escape', 'C:/escape', '..\\escape', 'file:stream'):
            with self.subTest(path=path), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                fake_bundle(root / 'bundle', path)
                with self.assertRaises(ValueError):
                    bootstrap.install_bundle(root / 'napcat', root / 'bundle')
                self.assertFalse((root / 'napcat').exists())
                self.assertFalse((root / 'escape').exists())

    def test_existing_unmanaged_directory_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            fake_bundle(root / 'bundle')
            target = root / 'napcat'
            target.mkdir()
            (target / 'index.js').write_text('custom')
            with self.assertRaises(RuntimeError):
                bootstrap.install_bundle(target, root / 'bundle')
            self.assertEqual((target / 'index.js').read_text(), 'custom')

    def test_new_runtime_is_local_unique_and_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            a = bootstrap.initialize_runtime(Path(d) / 'a')
            b = bootstrap.initialize_runtime(Path(d) / 'b')
            self.assertEqual(a['host'], '127.0.0.1')
            self.assertEqual(a['autoLoginAccount'], '')
            self.assertNotEqual(a['token'], b['token'])
            self.assertEqual(a, bootstrap.initialize_runtime(Path(d) / 'a'))


if __name__ == '__main__':
    unittest.main()
