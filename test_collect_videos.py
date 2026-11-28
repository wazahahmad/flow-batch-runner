import tempfile
import unittest
from pathlib import Path
from FlowBatchRunner.collect_videos import collect_videos
from FlowBatchRunner.run_history import History


class CollectionTests(unittest.TestCase):
    def test_verified_partial_repeat_conflict_and_changed_file(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent/'.runtime') as temporary:
            root=Path(temporary)
            prompt=root/'prompt.txt';prompt.write_text('batch')
            output=root/'videos';output.mkdir()
            batch=output/'Batch_001';batch.mkdir()
            video=batch/'N01.mp4';video.write_bytes(b'0000ftyp0000payload')
            history=History(prompt,output,root/'history')
            history.failure(1,'N02 failed',[dict(path=str(video),bytes=video.stat().st_size,title='N01')])
            target=root/'edit'
            self.assertEqual(collect_videos(history,[['N01','N02']],target),(1,0,[]))
            self.assertTrue(video.exists())
            self.assertEqual(collect_videos(history,[['N01','N02']],target),(0,1,[]))
            (target/'001_N01.mp4').write_bytes(b'other')
            copied,existing,errors=collect_videos(history,[['N01','N02']],target)
            self.assertEqual((copied,existing),(0,0));self.assertEqual(len(errors),1)
            self.assertEqual((target/'001_N01.mp4').read_bytes(),b'other')
            video.write_bytes(b'changed')
            self.assertEqual(len(collect_videos(history,[['N01','N02']],root/'other')[2]),1)
            self.assertEqual(len(collect_videos(history,[['N02']],root/'other')[2]),1)


if __name__=='__main__':unittest.main()
