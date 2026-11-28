import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from FlowBatchRunner.queue_plan import QueueCursor
import local_bridge as bridge


class QueueTest(unittest.TestCase):
    def tearDown(self):bridge.RUN=None

    def test_profile_numbers_are_independent_and_do_not_wrap(self):
        cursor=QueueCursor(batch_index=29,profile_number=25)
        self.assertEqual(cursor.availability(40,set(range(1,26))),'ready')
        cursor.advance()
        self.assertEqual((cursor.batch_index,cursor.profile_number),(30,26))
        self.assertEqual(cursor.availability(40,set(range(1,26))),'profiles')
        self.assertEqual(cursor.availability(40,set(range(1,27))),'ready')

    def test_continue_skips_failed_batch_without_counting_it_as_completed(self):
        cursor=QueueCursor(batch_index=0,profile_number=3,pause_reason='error')
        cursor.advance(False)
        self.assertEqual((cursor.batch_index,cursor.profile_number,cursor.completed),(1,4,0))

    def test_generation_approval_is_one_use(self):
        bridge.RUN=dict(token='secret',status='awaiting_approval',submission_approved=False,command=None)
        bridge.runner_command(dict(token='secret',command='generate'))
        self.assertEqual(bridge.runner_command(dict(token='secret'),take=True)['command'],'generate')
        self.assertIsNone(bridge.runner_command(dict(token='secret'),take=True)['command'])
        with self.assertRaises(ValueError):bridge.runner_command(dict(token='secret',command='generate'))

    def test_video_download_rejects_arbitrary_destinations_and_requires_approval(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            bridge.RUN=dict(token='secret',submission_approved=False,batch_number=1,downloads={})
            bridge.BATCH=dict(output_folder=folder)
            request=dict(token='secret',mediaId='12345678-abcd',url='http://127.0.0.1/private')
            with self.assertRaises(ValueError):bridge.save_video(request)
            bridge.RUN['submission_approved']=True
            with self.assertRaises(ValueError):bridge.save_video(request)

    def test_video_is_written_under_selected_folder_and_reused(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            bridge.RUN=dict(token='secret',submission_approved=True,batch_number=1,downloads={})
            bridge.BATCH=dict(output_folder=folder)
            data=b'\x00\x00\x00\x18ftypmp42'+b'example video data'
            response=io.BytesIO(data);response.headers={'Content-Length':str(len(data))}
            opener=type('Opener',(),{'open':lambda *args,**kwargs:response})()
            request=dict(token='secret',mediaId='12345678-abcd',url='https://flow-content.google/video/12345678-abcd?test',title='scene 01')
            with patch.object(bridge.urllib.request,'build_opener',return_value=opener):
                saved=bridge.save_video(request)
            path=Path(saved['path'])
            self.assertTrue(path.is_relative_to(Path(folder).resolve()))
            self.assertEqual(path.read_bytes(),data)
            self.assertEqual(bridge.save_video(request),saved)


if __name__=='__main__':unittest.main()
