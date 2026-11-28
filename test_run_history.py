import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from FlowBatchRunner.run_history import History, parse_numbers, select_next, ProfilesExhausted


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.root = Path(self.temp.name).resolve()
        self.source = self.root/'prompts.html';self.source.write_text('original prompts')
        self.output = self.root/'output';self.output.mkdir()
        self.history = History(self.source,self.output,self.root/'history')

    def tearDown(self):self.temp.cleanup()

    def completed(self,number=1,profile=1):
        path=self.output/f'scene_{number:02d}.mp4';path.write_bytes(b'\0\0\0\x18ftypmp42'+b'test video')
        self.history.complete(number,[dict(path=str(path),bytes=path.stat().st_size)],profile=profile)
        return path

    def test_ranges_and_invalid_skip_values(self):
        self.assertEqual(parse_numbers('1, 3-5,5'),{1,3,4,5})
        for value in ['0','4-2','2-a','1-2-3','-1']:
            with self.assertRaises(ValueError):parse_numbers(value)

    def test_skips_are_independent_and_missing_profile_numbers_are_skipped(self):
        selected=select_next(6,1,1,{1,3,5},self.history,{1,2},{1})
        self.assertEqual(selected,(3,3))

    def test_completed_batches_and_used_profiles_are_persisted(self):
        self.completed()
        loaded=History(self.source,self.output,self.root/'history')
        self.assertTrue(loaded.verified(1))
        self.assertEqual(select_next(3,1,1,{1,2,3},loaded),(2,2))
        self.assertEqual(select_next(3,1,1,{1,2,3},loaded,reuse_profiles=True),(2,1))

    def test_submitted_interrupted_batch_is_never_resubmitted(self):
        self.history.update(1,status='running',submitted=True,profile=1)
        with self.assertRaisesRegex(ValueError,'submitted previously'):
            select_next(3,1,1,{1,2},self.history)
        self.assertEqual(select_next(3,1,1,{1,2},self.history,skip_batches={1}),(2,2))

    def test_tampered_or_missing_download_does_not_count_as_complete(self):
        path=self.completed();path.write_bytes(b'changed')
        self.assertFalse(self.history.verified(1))
        with self.assertRaises(ValueError):select_next(2,1,1,{1,2},self.history)
        path.unlink();self.assertFalse(self.history.verified(1))

    def test_changed_prompt_file_has_independent_history(self):
        self.completed();self.source.write_text('different prompts')
        changed=History(self.source,self.output,self.root/'history')
        self.assertNotEqual(changed.key,self.history.key)
        self.assertEqual(changed.record(1),{})

    def test_profiles_do_not_wrap(self):
        with self.assertRaises(ProfilesExhausted):
            select_next(3,1,4,{1,2,3},self.history)
        self.assertIsNone(select_next(1,2,1,{1},self.history))

    def test_corrupt_history_fails_instead_of_resetting_progress(self):
        self.history.path.write_text('{broken')
        with self.assertRaises(ValueError):History(self.source,self.output,self.root/'history')

    def test_25_profiles_stop_at_26_and_next_day_continue_restarts_profile_1(self):
        with patch('FlowBatchRunner.run_history.local_day',return_value='2026-10-29'):
            for number in range(1,26):self.completed(number,number)
        with self.assertRaises(ProfilesExhausted) as caught:
            select_next(30,1,1,set(range(1,26)),self.history)
        self.assertEqual(caught.exception.batch,26)
        self.history.checkpoint(reason='profiles',batch=26,profile=1)
        loaded=History(self.source,self.output,self.root/'history')
        self.assertEqual(loaded.queue_state(),dict(reason='profiles',batch=26,profile=1))
        with self.assertRaises(ValueError):loaded.begin_next_day('2026-10-29')
        loaded.begin_next_day('2026-10-30')
        self.assertEqual(loaded.used_profiles(),set())
        self.assertEqual(select_next(30,26,1,set(range(1,26)),loaded),(26,1))
        self.assertEqual(loaded.record(1)['profile'],1)
        self.assertTrue(loaded.verified(25))

    def test_reopening_next_day_does_not_reset_or_start_queue(self):
        self.completed()
        self.history.checkpoint(reason='profiles',batch=2,profile=1)
        with patch('FlowBatchRunner.run_history.local_day',return_value='9999-01-01'):
            loaded=History(self.source,self.output,self.root/'history')
        self.assertEqual(loaded.data['cycle'],0)
        self.assertEqual(loaded.used_profiles(),{1})
        self.assertEqual(loaded.queue_state()['reason'],'profiles')
