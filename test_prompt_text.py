import tempfile
import unittest
from pathlib import Path
from FlowBatchRunner.prompt_text import parse_text,save_text_source
from FlowBatchRunner.run_history import History


class PromptTextTests(unittest.TestCase):
    def test_gaps_in_batches_and_scenes_keep_only_present_prompts(self):
        batches=parse_text('BATCH 1 — scenes 02 to 06\nscene 02 [REF: R1]\nMove\nscene 06 [REF: R2]\nMove\nBATCH 5\nscene 80 [REF: none]\nMove')
        self.assertEqual([b['clip_ids'] for b in batches],[['scene 02','scene 06'],['scene 80']])
        self.assertEqual(len(batches),2)

    def test_duration_heading_keeps_scene_boundaries_and_references(self):
        from FlowBatchRunner.app import required_ref_ids
        text='BATCH 1 — scenes 01 to 02\nscene 01 — 8 seconds [REF: F-09, F-03]\nStart from scene 01.\nscene 02 - 8s [REF: F-01]\nCamera: slow push.'
        batch,=parse_text(text)
        self.assertEqual(batch['clip_ids'],['scene 01','scene 02'])
        self.assertEqual(required_ref_ids(batch),['F-09','F-03','F-01'])
        self.assertEqual(batch['original_prompt'],text)
        self.assertNotIn('scene 02',batch['scenes'][0])

    def test_bracketed_scene_and_parenthesized_attachments(self):
        from FlowBatchRunner.app import scene_number, required_ref_ids, find_matches
        from FlowBatchRunner.runner_support import batch_assets
        text='BATCH 1 OF 22 — scene 01 to scene 04\n• scene 01: summary\n[scene 01] 0:00-0:08 — Chapter 1\nATTACH (in this order): scene 03, scene 04, E-04, E-03\nANIMATE: Scene 1: move'
        batch,=parse_text(text)
        self.assertEqual(batch['clip_ids'],['scene 01'])
        self.assertEqual(required_ref_ids(batch),['E-04','E-03'])
        files=[Path(name) for name in ['scene_03.jpg','scene-04.jpg','scene_01.jpg','E-04.jpg','E-03.jpg']]
        rows=batch_assets(batch,files,scene_number,required_ref_ids,find_matches)
        self.assertEqual([matches[0].name for _,matches in rows],['scene_03.jpg','scene-04.jpg','E-04.jpg','E-03.jpg'])
        self.assertEqual(batch['original_prompt'],text)

    def test_pasted_batches_preserve_text_and_multi_stills(self):
        one='FLOW AGENT INSTRUCTIONS — BATCH 14 OF 23\nRules\n[N53] 0:00\nATTACH IN ORDER: STILL-M54\n[N54] 0:08\nATTACH IN ORDER: STILL-M55 · STILL-M56\nEND OF BATCH 14'
        two='BATCH 15\n[N55] 0:16\nATTACH IN ORDER: STILL-M57'
        batches=parse_text(one+'\n\n'+two)
        self.assertEqual([b['original_prompt'] for b in batches],[one,two])
        self.assertEqual(batches[0]['clip_ids'],['N53','N54'])

    def test_scene_headers_ignore_rename_examples_and_summaries(self):
        text='BATCH 1\nRename to "scene 01"\n- scene 01: still "scene 01"\nscene 01 [REF: R2]\nVideo prompt: Exact words & punctuation.\nscene 02 [REF: none]\nVideo prompt: Next'
        batch,=parse_text(text)
        self.assertEqual(batch['clip_ids'],['scene 01','scene 02'])
        self.assertEqual(batch['original_prompt'],text)

    def test_single_batch_and_duplicate_scene_protection(self):
        self.assertEqual(len(parse_text('[N01] opening\nAnimate: move')),1)
        with self.assertRaisesRegex(ValueError,'Duplicate clip'):
            parse_text('BATCH 1\n[N01] first\nBATCH 2\n[N01] repeated')

    def test_missing_scenes_and_html_are_actionable_errors(self):
        for value in ['BATCH 1\nInstructions only','<html><pre>prompts</pre></html>']:
            with self.assertRaises(ValueError):parse_text(value)

    def test_empty_and_unsupported_clip_names_fail_before_generation(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            with self.assertRaisesRegex(ValueError,'Paste at least one'):
                save_text_source(' ',folder)
        with self.assertRaisesRegex(ValueError,'Unsupported clip name'):
            parse_text('BATCH 1\nscene 1 [REF: none]\nVideo prompt: move')

    def test_stable_source_resumes_and_edits_get_separate_history(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            root=Path(folder);text='BATCH 1\nscene 01 [REF: none]\nVideo prompt: move'
            first=save_text_source(text,root/'prompts')
            h=History(first,root,root/'history');h.update(1,submitted=True,status='paused',profile=2)
            repeated=save_text_source(text.replace('\n','\r\n'),root/'prompts')
            self.assertEqual(first,repeated)
            self.assertTrue(History(repeated,root,root/'history').record(1)['submitted'])
            changed=save_text_source(text+' slowly',root/'prompts')
            self.assertNotEqual(first,changed)
            self.assertEqual(History(changed,root,root/'history').record(1),{})
