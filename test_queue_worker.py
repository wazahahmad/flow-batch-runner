import queue
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from FlowBatchRunner.app import App
from FlowBatchRunner.queue_plan import QueueCursor
from FlowBatchRunner.run_history import History


class WorkerTests(unittest.TestCase):
    def test_missing_profile_closure_acknowledgement_prevents_next_profile(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            root=Path(folder).resolve();source=root/'input.html';source.write_text('test')
            history=History(source,root,root/'history')
            path=root/'scene_01.mp4';path.write_bytes(b'\0\0\0\x18ftypmp42video')
            payload=dict(batch_number=1,scenes=['scene 01'])
            def request(route,data=None):
                if route=='/runner/start':return dict(id='1',token='test',connect_url='http://localhost/test')
                return dict(status='complete',step='Downloaded',submission_approved=True,cleanup_done=False,
                    result=dict(projectUrl='https://flow.google.com/project/one',downloads=[dict(path=str(path),bytes=path.stat().st_size)]))
            app=SimpleNamespace(bridge_request=request,ensure_bridge=lambda _:dict(generation_queue=True),
                queue_mode=True,auto_queue=True,queue_close_profiles=True,queue_delay=0,queue_limit=0,
                queue_cursor=QueueCursor(),history=history,run_events=queue.Queue(),stop_requested=threading.Event(),
                stop_after_batch=threading.Event(),next_queue_item=lambda:self.fail('Next profile must not open'))
            ticks=iter(range(100))
            with patch('FlowBatchRunner.app.subprocess.Popen'),patch('FlowBatchRunner.app.time.sleep'),patch('FlowBatchRunner.app.time.monotonic',side_effect=lambda:next(ticks)):
                App.run_worker(app,payload,dict(directory='Profile 6',name='1'),'chrome','1')
            self.assertTrue(history.verified(1))
            self.assertEqual(list(app.run_events.queue)[-1][0],'paused')

    def test_automated_queue_persists_before_send_and_moves_after_download_and_cleanup(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            root=Path(folder).resolve();source=root/'input.html';source.write_text('test')
            history=History(source,root,root/'history')
            payloads=[dict(batch_number=n,scenes=[f'scene {n:02d}']) for n in [1,2]]
            downloads=[]
            for n in [1,2]:
                path=root/f'scene_{n:02d}.mp4';path.write_bytes(b'\0\0\0\x18ftypmp42video')
                downloads.append([dict(path=str(path),bytes=path.stat().st_size)])
            state=dict(batch=0,poll=0,commands=[])
            def request(path,data=None):
                if path=='/runner/start':
                    state['batch']+=1;state['poll']=0
                    n=state['batch'];return dict(id=str(n),token='test',connect_url='http://localhost/test',batch_number=n)
                if path.startswith('/runner/status'):
                    state['poll']+=1;n=state['batch']
                    status='awaiting_approval' if state['poll']==1 else 'complete'
                    return dict(status=status,step=status,cleanup_done=True,submission_approved=state['poll']>1,
                        result=dict(projectUrl=f'https://flow.google.com/project/{n}',downloads=downloads[n-1]))
                if path=='/runner/command':
                    self.assertTrue(history.record(state['batch'])['submitted'])
                    state['commands'].append(data['command']);return dict(ok=True)
                raise AssertionError(path)
            app=SimpleNamespace(bridge_request=request,ensure_bridge=lambda _:dict(generation_queue=True),
                queue_mode=True,auto_queue=True,queue_close_profiles=True,queue_delay=0,queue_limit=2,
                queue_cursor=QueueCursor(),history=history,run_events=queue.Queue(),stop_requested=threading.Event(),
                stop_after_batch=threading.Event())
            def next_item():
                self.assertTrue(history.verified(1))
                return payloads[1],dict(directory='Profile 8',name='2')
            app.next_queue_item=next_item
            with patch('FlowBatchRunner.app.subprocess.Popen'),patch('FlowBatchRunner.app.time.sleep'):
                App.run_worker(app,payloads[0],dict(directory='Profile 6',name='1'),'chrome','1')
            self.assertEqual(state['commands'],['generate','generate'])
            self.assertTrue(history.verified(1));self.assertTrue(history.verified(2))
            self.assertEqual(history.record(2)['profile'],2)
            self.assertEqual(list(app.run_events.queue)[-1][0],'finished')
