import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import apply_coding
from lfs_pointer import is_downloaded, is_pointer

POINTER = b'version https://git-lfs.github.com/spec/v1\noid sha256:' + b'0' * 64 + b'\nsize 261873732\n'


class LfsPointerTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_states(self):
        pointer, real = self.folder / 'pointer.ifs', self.folder / 'real.ifs'
        pointer.write_bytes(POINTER)
        real.write_bytes(b'\xeb\x7e\xff\x00' * 64)
        self.assertTrue(is_pointer(pointer))
        self.assertFalse(is_downloaded(pointer))
        self.assertTrue(is_downloaded(real))
        self.assertFalse(is_downloaded(self.folder / 'absent.ifs'))

    def test_cached_coding_pointer_is_rebuilt(self):
        source = self.folder / 'source.ifs'
        source.write_bytes(b'image')

        def fake_repack(_source, output, _files):
            output.write_bytes(b'rebuilt image')
            return {}

        with mock.patch.multiple(apply_coding, BUILD=self.folder, _image_file=lambda *a: b'provider',
                                 coding_stream=lambda ncd: (b'stream', (3, 0, 0), 'hash'),
                                 build_provider=lambda *a: self.folder / 'lib.so', repack=fake_repack):
            output, status = apply_coding.coded_ifs(source)
            self.assertEqual(status, 'rebuilt')
            self.assertEqual(apply_coding.coded_ifs(source), (output, 'cached'))
            output.write_bytes(POINTER)
            self.assertEqual(apply_coding.coded_ifs(source), (output, 'rebuilt'))
            self.assertEqual(output.read_bytes(), b'rebuilt image')


if __name__ == '__main__':
    unittest.main()
