import unittest
from pathlib import Path

from FlowBatchRunner.app import find_matches, required_ref_ids
from FlowBatchRunner.runner_support import original_payload


class ImageMatchingTests(unittest.TestCase):
    def test_scene_naming_formats(self):
        for stem in ('STILL-M01', 'STILL-T01', 'STILL R01', 'scene-01',
                     'scene 01', 'scene_01', 'still-01', 'still-M01',
                     'STILL_M_001', 'scene 1_final'):
            with self.subTest(stem=stem):
                path = Path(stem + '.png')
                self.assertEqual(find_matches([path], '1', is_scene=True), [path])

    def test_reference_formats_and_prompt_extraction(self):
        batch = {'info': '', 'scenes': ['Scene 01 [REF: R-01, R02, T01, T02]']}
        self.assertEqual(required_ref_ids(batch), ['R-01', 'R02', 'T01', 'T02'])
        for asset, stem in [('R-01', 'R01'), ('R02', 'R-002'), ('T01', 'T01'),
                            ('T02', 'T-02'), ('M-01', 'm_1 portrait')]:
            path = Path(stem + '.jpg')
            self.assertEqual(find_matches([path], asset), [path])

    def test_numbers_roles_and_prefixes_do_not_collide(self):
        files = [Path(s + '.png') for s in
                 ('M01', 'STILL-M010', 'STILL-M02', 'scene_010', 'scene_11')]
        self.assertEqual(find_matches(files, '1', is_scene=True), [])
        self.assertEqual(find_matches([Path('T01.png')], 'R01'), [])
        self.assertEqual(find_matches([Path('R010.png')], 'R01'), [])

    def test_duplicate_scene_candidates_still_block_submission(self):
        matches = find_matches([Path('STILL-M01.png'), Path('scene_01.jpg')],
                               '1', is_scene=True)
        self.assertEqual(len(matches), 2)
        with self.assertRaises(ValueError):
            original_payload({'title': 'Batch 1'}, 0, [('scene 01', matches)], '.', '.')


if __name__ == '__main__':
    unittest.main()
