import base64
import tempfile
import unittest
from pathlib import Path
import local_bridge as bridge


class AssetsTest(unittest.TestCase):
    def test_only_current_batch_assets_and_unchanged_bytes(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            image = Path(folder).resolve() / 'test.jpg'
            image.write_bytes(b'image bytes')
            batch, paths = bridge.prepare_batch(dict(prompt='Original', images=[str(image)], image_folder=str(image.parent)))
            bridge.BATCH, bridge.ASSETS = batch, paths
            self.assertEqual(base64.b64decode(bridge.read_asset(batch['batch_id'], 0)['data']), b'image bytes')
            for batch_id, index in [('wrong', 0), (batch['batch_id'], -1), (batch['batch_id'], 1)]:
                with self.assertRaises(LookupError):
                    bridge.read_asset(batch_id, index)
            image.write_bytes(b'other bytes')
            with self.assertRaises(ValueError):
                bridge.read_asset(batch['batch_id'], 0)

    def test_outside_folder_and_unsupported_files_refuse(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            root = Path(folder).resolve()
            (root / 'images').mkdir()
            image = root / 'other.jpg'
            image.write_bytes(b'x')
            with self.assertRaises(ValueError):
                bridge.prepare_batch(dict(prompt='x', images=[str(image)], image_folder=str(root / 'images')))
            image = root / 'no.txt'
            image.write_text('x')
            with self.assertRaises(ValueError):
                bridge.prepare_batch(dict(prompt='x', images=[str(image)]))

    def test_duplicate_paths_are_deduplicated_but_duplicate_names_refuse(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            root = Path(folder).resolve()
            image = root / 'same.jpg'
            image.write_bytes(b'one')
            batch, paths = bridge.prepare_batch(dict(prompt='x', images=[str(image), str(image)]))
            self.assertEqual(len(paths), 1)
            (root / 'nested').mkdir()
            other = root / 'nested' / 'same.jpg'
            other.write_bytes(b'two')
            with self.assertRaises(ValueError):
                bridge.prepare_batch(dict(prompt='x', images=[str(image), str(other)]))


if __name__ == '__main__':
    unittest.main()
