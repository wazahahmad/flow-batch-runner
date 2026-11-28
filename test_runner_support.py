import tempfile
import unittest
from pathlib import Path
from FlowBatchRunner.runner_support import choose_profile, original_payload
from FlowBatchRunner.app import App
import local_bridge as bridge


class RunnerTest(unittest.TestCase):
    def setUp(self):
        bridge.RUN = None

    def tearDown(self):
        bridge.RUN = None

    def test_profile_display_number_is_not_internal_directory(self):
        profiles = [dict(name='Ahmad 11', directory='Profile 1'), dict(name='1', directory='Profile 6'),
                    dict(name='Wazah 2', directory='Profile 8')]
        self.assertEqual(choose_profile(profiles, '1')['directory'], 'Profile 6')
        with self.assertRaises(ValueError): choose_profile(profiles + [dict(name='Ahmad 1', directory='Default')], '1')

    def test_original_prompt_and_newlines_are_preserved(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            image = Path(folder) / 'still.jpg'
            image.write_bytes(b'x')
            batch = dict(title='Batch 1', info='Original\ninstructions', scenes=['scene 01\nExact prompt'])
            payload = original_payload(batch, 0, [('scene 01', [image])], folder, folder)
            self.assertEqual(payload['prompt'], 'Original\ninstructions\n\nscene 01\nExact prompt')

    def test_old_bridge_cannot_silently_drop_minimized_setting(self):
        status=dict(desktop_run=True,automated_queue=True,clip_titles=True)
        with self.assertRaisesRegex(RuntimeError,'minimized-browser support'):
            App.ensure_bridge(lambda _:status)
        status['browser_minimized']=True
        status['partial_recovery']=True
        self.assertIs(App.ensure_bridge(lambda _:status),status)

    def test_only_one_job_and_one_bootstrap_claim(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            image = Path(folder) / 'still.jpg'
            image.write_bytes(b'x')
            request = dict(batch=dict(batch_number=1, prompt='original', images=[str(image.resolve())]),
                           profile_number='1', profile_directory='Profile 6',browser_minimized=True)
            run = bridge.start_run(request)
            with self.assertRaises(ValueError): bridge.start_run(request)
            with self.assertRaises(ValueError): bridge.claim_run('wrong')
            claim = bridge.claim_run(run['token'],bridge.EXTENSION_VERSION,loaded_build=bridge.EXTENSION_VERSION)
            self.assertTrue(claim['browser_minimized'])
            self.assertEqual(claim['batch']['prompt'], 'original')
            with self.assertRaises(ValueError): bridge.claim_run(run['token'])
            bridge.run_event(dict(token=run['token'], status='ready', step='Ready', result={'generated':False}))
            self.assertFalse(bridge.active_run())
            self.assertNotEqual(bridge.start_run(request)['token'], run['token'])

    def test_startup_reload_is_allowed_once_before_claim(self):
        import time
        for directory in ('Profile 6','Default'):
            bridge.RUN=dict(id='reload-test',token='secret',status='queued',created=time.time(),profile_directory=directory)
            if directory != 'Default':
                self.assertEqual(bridge.claim_run('secret','1.2.0',True),{'reload_extension':True})
                self.assertEqual(bridge.RUN['status'],'queued')
            with self.assertRaisesRegex(ValueError,'Reload'):
                bridge.claim_run('secret','1.2.0',True)
        bridge.RUN=dict(id='reload-test',token='secret',status='queued',created=time.time(),profile_directory='Profile 6')
        bridge.claim_run('secret','1.2.0',True)
        self.assertEqual(bridge.claim_run('secret',bridge.EXTENSION_VERSION,True,bridge.EXTENSION_VERSION)['status'],'running')

    def test_old_extension_is_rejected_before_preparation(self):
        import time
        bridge.RUN=dict(id='version-test',token='secret',status='queued',created=time.time(),updated=time.time())
        with self.assertRaisesRegex(ValueError,'Reload'):
            bridge.claim_run('secret','0.2.0')
        self.assertEqual(bridge.RUN['status'],'error')

    def test_current_manifest_without_loaded_build_requests_reload(self):
        import time
        bridge.RUN=dict(id='stale-code',token='secret',status='queued',created=time.time(),profile_directory='Profile 5')
        self.assertEqual(bridge.claim_run('secret',bridge.EXTENSION_VERSION,True),{'reload_extension':True})
        self.assertEqual(bridge.RUN['status'],'queued')


if __name__ == '__main__': unittest.main()
