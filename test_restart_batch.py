import tempfile
import unittest
from pathlib import Path
from FlowBatchRunner.run_history import History,select_next


class RestartTests(unittest.TestCase):
    def test_restart_preserves_old_attempt_and_allows_only_selected_profile(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            root=Path(folder);source=root/'input.html';source.write_text('prompts')
            h=History(source,root,root/'history')
            h.update(1,status='paused',submitted=True,profile=2,projectUrl='old-project')
            h.restart_batch(1,2)
            self.assertEqual(h.used_profiles(),{2})
            self.assertEqual(h.data['attempts']['1'][0]['projectUrl'],'old-project')
            self.assertEqual(select_next(3,1,2,[2,3],h),(1,2))
            h.update(1,submitted=True,status='submitting',profile=2)
            with self.assertRaisesRegex(ValueError,'submitted previously'):
                select_next(3,1,2,[2,3],h)
            self.assertEqual(select_next(3,2,2,[2,3],h),(2,3))

    def test_restart_persists_without_deleting_downloads(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            root=Path(folder);source=root/'input.html';source.write_text('prompts')
            video=root/'N01.mp4';video.write_bytes(b'\0\0\0\x18ftypmp42video')
            h=History(source,root,root/'history')
            h.complete(1,[dict(path=str(video.resolve()),bytes=video.stat().st_size)],profile=2)
            h.restart_batch(1,3)
            h=History(source,root,root/'history')
            self.assertTrue(video.exists());self.assertFalse(h.verified(1))
            self.assertEqual(h.queue_state()['profile'],3)
            self.assertEqual(len(h.data['attempts']['1'][0]['downloads']),1)
