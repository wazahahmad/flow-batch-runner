import tempfile
import unittest
from pathlib import Path

from FlowBatchRunner.app import parse_html, scene_number, required_ref_ids, find_matches
from FlowBatchRunner.runner_support import batch_assets, original_payload


class BatchTextTests(unittest.TestCase):
    def test_card_copy_boxes_preserve_grouping_and_scene_headers(self):
        from html import escape
        first=('BATCH 1\nRename to "scene 01"\n- R2 - Person\n'
               '- scene 01: still "scene 01" + R2\n\n'
               'scene 01 [REF: R2]\nVideo prompt: Original & exact\n\n'
               'scene 02 [REF: none]\nVideo prompt: Second\nEND OF BATCH 1')
        last='BATCH 2\nscene 03 [REF: L7]\nVideo prompt: Third\nEND OF BATCH 2'
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            path=Path(folder)/'cards.html'
            path.write_text(''.join(f'<div class="card"><div class="card-head"><h2>Batch {i+1}</h2>'
                f'<button>Copy</button></div><pre id="batch-{i}">{escape(text)}</pre>'
                '<div class="scene-btns"><button>Copy scene</button></div></div>'
                for i,text in enumerate([first,last])),encoding='utf-8')
            batches=parse_html(path)
        self.assertEqual([b['clip_ids'] for b in batches],[['scene 01','scene 02'],['scene 03']])
        self.assertEqual([b['original_prompt'] for b in batches],[first,last])
        self.assertEqual(required_ref_ids(batches[0]),['R2'])
        rows=batch_assets(batches[0],[Path('scene-01.png'),Path('scene_02.jpg'),Path('R2.png')],scene_number,required_ref_ids,find_matches)
        payload=original_payload(batches[0],0,rows,'.','.')
        self.assertEqual(payload['scenes'],['scene 01','scene 02'])
        self.assertEqual(payload['prompt'],first)
        self.assertEqual(len(payload['images']),3)

    def test_copy_box_preserves_batch_and_clip_names(self):
        content = ('Instructions & locks\n\n[N01] 0:00–0:08 (8s)\n'
                   'ATTACH IN ORDER: STILL-M01 · M-01P (portrait) · M-02 (suit)\n'
                   'ANIMATE: SCENE 0–4s: move\n\n[N02] 0:08–0:16 (8s)\n'
                   'ATTACH IN ORDER: STILL-M02 · M-02 (suit)\nEND OF BATCH')
        from html import escape
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            path = Path(folder) / 'prompts.html'
            path.write_text('<section class="batch"><h2>Batch 1</h2>'
                            '<pre class="batch-text">' + escape(content) + '</pre></section>', encoding='utf-8')
            batch, = parse_html(path)
        self.assertEqual(batch['clip_ids'], ['N01', 'N02'])
        self.assertEqual([scene_number(s) for s in batch['scenes']], [1, 2])
        self.assertEqual(required_ref_ids(batch), ['M-01P', 'M-02'])
        files = [Path(s+'.png') for s in ['STILL-M01', 'STILL-M02', 'M-01P', 'M-02']]
        rows = batch_assets(batch, files, scene_number, required_ref_ids, find_matches)
        payload = original_payload(batch, 0, rows, '.', '.')
        self.assertEqual(payload['scenes'], ['N01', 'N02'])
        self.assertEqual(payload['prompt'], content)
        self.assertEqual(len(payload['images']), 4)

    def test_portrait_suffix_is_distinct(self):
        self.assertEqual(find_matches([Path('M-01P.png')], 'M-01'), [])

    def test_two_stills_and_offset_numbers_are_required_independently(self):
        batch=dict(title='Batch 14',info='',clip_ids=['N53','N54'],scenes=[
            '[N53]\nATTACH IN ORDER: STILL-M54 · M-10 (connector)',
            '[N54]\nATTACH IN ORDER: STILL-M55 · STILL-M56 · M-10 (connector)'])
        files=[Path(s+'.jpg') for s in ['STILL-M53_wrong','STILL-M54_a','STILL-M55_b','STILL-M56_c','M-10']]
        rows=batch_assets(batch,files,scene_number,required_ref_ids,find_matches)
        payload=original_payload(batch,13,rows,'.','.')
        self.assertEqual(payload['scenes'],['N53','N54'])
        self.assertEqual([Path(p).stem for p in payload['images']],['STILL-M54_a','STILL-M55_b','STILL-M56_c','M-10'])
        files.remove(Path('STILL-M56_c.jpg'))
        with self.assertRaisesRegex(ValueError,'STILL-M56: 0 matches'):
            original_payload(batch,13,batch_assets(batch,files,scene_number,required_ref_ids,find_matches),'.','.')

    def test_explicit_still_prefix_does_not_match_other_letter_prefix(self):
        batch=dict(title='Batch',info='',clip_ids=['N01'],scenes=['[N01]\nATTACH IN ORDER: STILL-M02'])
        rows=batch_assets(batch,[Path('STILL-T02.jpg')],scene_number,required_ref_ids,find_matches)
        self.assertEqual(rows,[('N01 / STILL-M02',[])])

    def test_partial_attachment_lists_never_fall_back_to_scene_numbers(self):
        batch=dict(title='Batch',info='',clip_ids=['N01','N02'],scenes=[
            '[N01]\nATTACH IN ORDER: STILL-M03','[N02]\nAnimation instructions'])
        files=[Path('STILL-M03.jpg'),Path('STILL-M02.jpg')]
        rows=batch_assets(batch,files,scene_number,required_ref_ids,find_matches)
        with self.assertRaisesRegex(ValueError,'explicit still attachment list missing'):
            original_payload(batch,0,rows,'.','.')


