import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('scenario', Path(__file__).with_name('run-bdt-scenario.py'))
scenario = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scenario)


class ScenarioTests(unittest.TestCase):
    def test_missing_inputs_produce_failure_report(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            result = scenario.run(root / 'missing', root / 'output')
            self.assertEqual(result['status'], 'failed')
            self.assertEqual(result['cases'], [])
            self.assertTrue((root / 'output/report.html').exists())
            self.assertEqual(json.loads((root / 'output/scenario-report.json').read_text())['status'], 'failed')

    def test_existing_output_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with self.assertRaises(FileExistsError):
                scenario.run(root, root)

    def test_altered_design_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'artifact-hashes.json').write_text(json.dumps({'bdt.json': '0' * 64}))
            (root / 'bdt.json').write_text(json.dumps({'template': 'template.pdf'}))
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                scenario.verify_inputs(root)

    def test_report_escapes_failure_text(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            scenario.report(root, {'status': 'failed', 'cases': [], 'error': '<script>bad</script>'})
            text = (root / 'report.html').read_text()
            self.assertNotIn('<script>', text)
            self.assertIn('&lt;script&gt;', text)


if __name__ == '__main__':
    unittest.main()
