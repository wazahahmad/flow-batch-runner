import base64
import tempfile
import unittest
from pathlib import Path
import local_bridge as bridge


class DownloadOnlyTest(unittest.TestCase):
    def test_clip_names_export_without_regeneration(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            bridge.BATCH = dict(output_folder=folder)
            project = 'https://flow.google.com/project/mars'
            session = bridge.start_downloads(dict(projectUrl=project, titles=['N01'], batch_number=1))
            data = b'\0\0\0\x18ftypmp42video contents'
            saved = bridge.save_export(dict(token=session['token'], projectUrl=project, title='N01',
                data=base64.b64encode(data).decode(), bytes=len(data)))
            self.assertEqual(Path(saved['path']).name, 'N01.mp4')
            self.assertEqual(Path(saved['path']).read_bytes(), data)

    def tearDown(self):
        bridge.DOWNLOAD_SESSIONS.clear()
        bridge.BATCH = None

    def test_download_existing_without_generation_and_reuse(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            bridge.BATCH = dict(output_folder=folder)
            project = 'https://flow.google.com/project/existing-project'
            session = bridge.start_downloads(dict(projectUrl=project, titles=['scene 01'], batch_number=1))
            data = b'\0\0\0\x18ftypmp42' + b'video contents'
            request = dict(token=session['token'], projectUrl=project, title='scene 01',
                           data=base64.b64encode(data).decode(), bytes=len(data))
            saved = bridge.save_export(request)
            self.assertEqual(Path(saved['path']).read_bytes(), data)
            self.assertEqual(Path(saved['path']).parent.name, 'Batch_001')
            self.assertEqual(bridge.save_export(request), saved)
            with self.assertRaises(ValueError):
                bridge.save_export(dict(request, projectUrl=project+'-different'))
            with self.assertRaises(ValueError):
                bridge.save_export(dict(request, title='scene 02'))

    def test_invalid_payloads_and_paths_refuse(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            bridge.BATCH = dict(output_folder=folder)
            request = dict(projectUrl='https://flow.google.com/project/existing', titles=['scene 01'], batch_number=1)
            for change in [dict(projectUrl='https://evil.test/project/x'), dict(titles=['../other']), dict(batch_number=0)]:
                with self.assertRaises(ValueError): bridge.start_downloads(dict(request, **change))
            session = bridge.start_downloads(request)
            with self.assertRaises(ValueError):
                bridge.save_export(dict(token=session['token'], projectUrl=request['projectUrl'], title='scene 01', data=base64.b64encode(b'HTML not video').decode(), bytes=14))


if __name__ == '__main__': unittest.main()
