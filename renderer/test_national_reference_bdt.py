import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('bdt', Path(__file__).with_name('national-reference-bdt.py'))
bdt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bdt)


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.design = {'body_top': 279, 'body_bottom': 1760, 'columns': 4, 'section_height': 48, 'row_height': 24}

    def contest(self, name, count=4):
        return {'id': name, 'maximum_selections': 1,
                'candidates': [{'code': f'{name}-{i}'} for i in range(count)]}

    def test_no_inferred_provincial_sections(self):
        style = {'contests': [self.contest(n) for n in ['SENATOR', 'HOUSE', 'MAYOR', 'VICE_MAYOR', 'CITY_COUNCIL', 'PARTY_LIST']]}
        layout = bdt.layout(self.design, style)
        self.assertEqual([p[3]['id'] for p in layout], [c['id'] for c in style['contests']])
        self.assertEqual([p[1] for p in layout[:5]], [279, 351, 423, 495, 567])
        self.assertEqual(layout[-1][:2], (2, 279))
        self.assertEqual(layout, bdt.layout(self.design, style))

    def test_variable_rows_and_provincial_sections(self):
        layout = bdt.layout(self.design, {'contests': [self.contest('MAYOR', 11), self.contest('GOVERNOR')]})
        self.assertEqual(layout[0][2], 3)
        self.assertEqual(layout[1][1], 399)

    def test_overflow_fails_closed(self):
        with self.assertRaisesRegex(ValueError, 'exceeds'):
            bdt.layout(self.design, {'contests': [self.contest('SENATOR', 400)]})

    def test_duplicate_identity_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            bdt.layout(self.design, {'contests': [self.contest('MAYOR'), self.contest('MAYOR')]})

    def test_invalid_limit_rejected(self):
        contest = self.contest('MAYOR')
        contest['maximum_selections'] = 5
        with self.assertRaisesRegex(ValueError, 'limit'):
            bdt.layout(self.design, {'contests': [contest]})


if __name__ == '__main__':
    unittest.main()
