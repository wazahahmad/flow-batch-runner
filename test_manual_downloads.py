import tempfile
import unittest
from pathlib import Path
from FlowBatchRunner.run_history import existing_downloads


class ManualDownloadsTests(unittest.TestCase):
    def test_suffixes_and_number_guard(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            for name in ['N01_abcd.mp4', 'N010_abcd.mp4', 'N02.mp4']:
                (Path(folder)/name).write_bytes(b'video')
            rows=existing_downloads(folder,['N01','N02'])
            self.assertEqual([Path(r['path']).name for r in rows],['N01_abcd.mp4','N02.mp4'])

    def test_ambiguous_or_missing_downloads_refuse(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            for name in ['N01_a.mp4','N01_b.mp4']:
                (Path(folder)/name).write_bytes(b'video')
            for title in ['N01','N02']:
                with self.assertRaises(ValueError):existing_downloads(folder,[title])
