import queue
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from FlowBatchRunner.app import App
from FlowBatchRunner.queue_plan import QueueCursor
from FlowBatchRunner.run_history import History,select_next
import local_bridge as bridge


class PartialQueueTests(unittest.TestCase):
    def test_partial_downloads_are_verified_and_not_automatically_regenerated(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            root=Path(folder);source=root/'source.txt';source.write_text('original')
            path=root/'N01.mp4';path.write_bytes(b'\0\0\0\x18ftypmp42video')
            h=History(source,root,root/'history')
            h.failure(1,'One failed clip',[dict(path=str(path.resolve()),bytes=path.stat().st_size,title='N01')],
                      {'N01':{'status':'downloaded'},'N02':{'status':'generation_error','error':'Blocked'}},submitted=True,profile=1)
            loaded=History(source,root,root/'history')
            self.assertEqual(loaded.record(1)['status'],'partial')
            self.assertIn('sha256',loaded.record(1)['downloads'][0])
            self.assertEqual(select_next(2,1,1,{1,2},loaded,skip_failed=True),(2,2))
            loaded.restart_batch(1,2)
            self.assertEqual(select_next(2,1,2,{1,2},loaded,skip_failed=True),(1,2))

    def test_failure_advances_queue_and_preserves_clip_details(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            root=Path(folder).resolve();source=root/'source';source.write_text('original')
            h=History(source,root,root/'history');paths=[]
            for n in (1,2):
                p=root/f'N{n:02d}.mp4';p.write_bytes(b'\0\0\0\x18ftypmp42video');paths.append(dict(path=str(p),bytes=p.stat().st_size,title=f'N{n:02d}'))
            payloads=[dict(batch_number=1,scenes=['N01','N03']),dict(batch_number=2,scenes=['N02'])];state={'batch':0}
            def request(route,data=None):
                if route=='/runner/start':
                    state['batch']+=1;return dict(id=str(state['batch']),token='test',connect_url='http://localhost/test')
                if route.startswith('/runner/status'):
                    n=state['batch'];return dict(status='error' if n==1 else 'complete',step='One clip failed' if n==1 else 'Downloaded',submission_approved=True,cleanup_done=True,
                        result=dict(submitted=True,projectUrl='https://flow.google.com/project/example',downloads=[paths[n-1]],clips={'N01':dict(status='downloaded'),'N03':dict(status='generation_error',error='Blocked')} if n==1 else {'N02':dict(status='downloaded')}))
                raise AssertionError(route)
            app=SimpleNamespace(bridge_request=request,ensure_bridge=lambda _:dict(generation_queue=True),queue_mode=True,auto_queue=True,
                queue_continue_errors=True,queue_close_profiles=True,queue_delay=0,queue_limit=2,queue_cursor=QueueCursor(),history=h,
                run_events=queue.Queue(),stop_requested=threading.Event(),stop_after_batch=threading.Event())
            def next_item():
                self.assertEqual(h.record(1)['status'],'partial');self.assertEqual(app.queue_cursor.processed,1)
                return payloads[1],dict(directory='Profile 2',name='2')
            app.next_queue_item=next_item
            with patch('FlowBatchRunner.app.subprocess.Popen'),patch('FlowBatchRunner.app.time.sleep'):
                App.run_worker(app,payloads[0],dict(directory='Profile 1',name='1'),'chrome','1')
            self.assertTrue(h.verified(2));self.assertEqual(h.record(1)['clips']['N03']['error'],'Blocked')
            self.assertEqual(state['batch'],2);self.assertEqual(list(app.run_events.queue)[-1][0],'finished')

    def test_missing_images_skip_without_submitting_or_consuming_profile(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            root=Path(folder);source=root/'source';source.write_text('original');h=History(source,root,root/'history')
            app=SimpleNamespace(queue_payloads=['Missing STILL-M01',dict(batch_number=2)],queue_cursor=QueueCursor(),history=h,
                queue_skip_batches=set(),queue_skip_profiles=set(),queue_skip_done=True,queue_reuse_profiles=False,queue_continue_errors=True,run_events=queue.Queue())
            with patch('FlowBatchRunner.app.chrome_profiles',return_value=[dict(name='1',directory='Profile 1')]):
                payload,profile=App.next_queue_item(app)
            self.assertEqual(payload['batch_number'],2);self.assertEqual(profile['name'],'1')
            self.assertFalse(h.record(1)['submitted']);self.assertIn('Missing STILL-M01',h.record(1)['error'])

    def test_user_pause_does_not_skip_to_next_batch(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            root=Path(folder);source=root/'source';source.write_text('original');h=History(source,root,root/'history')
            def request(route,data=None):
                if route=='/runner/start':return dict(id='test',token='test',connect_url='http://localhost/test')
                return dict(status='paused',step='User paused',result=dict(user_paused=True,clips={},downloads=[]))
            app=SimpleNamespace(bridge_request=request,ensure_bridge=lambda _:dict(generation_queue=True),queue_mode=True,auto_queue=True,
                queue_continue_errors=True,queue_close_profiles=False,queue_delay=0,queue_limit=0,queue_cursor=QueueCursor(),history=h,
                run_events=queue.Queue(),stop_requested=threading.Event(),stop_after_batch=threading.Event(),next_queue_item=lambda:self.fail('Paused queue advanced'))
            with patch('FlowBatchRunner.app.subprocess.Popen'):
                App.run_worker(app,dict(batch_number=1,scenes=['N01']),dict(directory='Profile 1',name='1'),'chrome','1')
            self.assertEqual(app.queue_cursor.processed,0);self.assertEqual(list(app.run_events.queue)[-1][0],'paused')

    def test_abandon_releases_only_owned_monitor_and_preserves_approval(self):
        previous=bridge.RUN
        try:
            bridge.RUN=dict(token='owned',status='running',submission_approved=True,result={'downloads':[{'title':'N01'}]})
            with self.assertRaises(ValueError):bridge.abandon_run(dict(token='other'))
            bridge.abandon_run(dict(token='owned',reason='Monitor failed'))
            self.assertFalse(bridge.active_run());self.assertTrue(bridge.RUN['submission_approved'])
            self.assertEqual(bridge.RUN['result']['downloads'][0]['title'],'N01')
        finally:bridge.RUN=previous
