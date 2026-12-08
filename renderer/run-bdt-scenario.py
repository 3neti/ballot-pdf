"""Repeatable offline BDT-to-OBT demonstration; no approval or viewer claims."""
import argparse
import hashlib
import html
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from pypdf import PdfReader

spec = importlib.util.spec_from_file_location('bdt', Path(__file__).with_name('national-reference-bdt.py'))
bdt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bdt)

CASES = [
    ('SANTA-TERESITA-ANTIPOLO-10270003', 'SANTA-TERESITA', 254, 9),
    ('SANTA-TERESITA-SINIPIAN-10270021', 'SANTA-TERESITA', 254, 9),
    ('MANILA-1ST-DISTRICT-39010001', 'MANILA-1ST-DISTRICT', 269, 6),
]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(path):
    return json.loads(path.read_text())


def verify_inputs(bundle, cases=CASES):
    manifest = load(bundle / 'artifact-hashes.json')
    required = ['bdt.json'] + sorted({f'{style}-style.json' for _, style, *_ in cases})
    required += [f'{case}-mapping.json' for case, *_ in cases]
    design = load(bundle / 'bdt.json')
    required.append(design['template'])
    for name in required:
        require(Path(name).name == name, 'Unsafe input filename')
        require(name in manifest and bdt.sha((bundle / name).read_bytes()) == manifest[name], f'Input hash mismatch: {name}')
    require(design['schema_version'] == 'programmable-reference-bdt.v1', 'Unsupported BDT schema')
    require(bdt.sha((bundle / design['template']).read_bytes()) == design['template_pdf_sha256'], 'BDT PDF mismatch')
    for case, scope, count, contests in cases:
        style = load(bundle / f'{scope}-style.json')
        mapping = load(bundle / f'{case}-mapping.json')
        require(mapping['context']['id'] == case, 'Context identity mismatch')
        require(mapping['bdt_sha256'] == bdt.sha(bdt.canonical(design).encode()), 'Mapping BDT mismatch')
        require(mapping['style_sha256'] == bdt.sha(bdt.canonical(style).encode()), 'Mapping style mismatch')
        require(len(style['contests']) == contests, 'Unexpected contest count')
        require(sum(len(c['candidates']) for c in style['contests']) == count, 'Unexpected candidate count')
        bdt.layout(design, style)
    return design, required


def verify_pdf(path, mapping, style, expected):
    result = subprocess.run(['qpdf', '--check', str(path)], capture_output=True, text=True)
    require(result.returncode == 0, 'qpdf validation failed: ' + result.stdout + result.stderr)
    reader = PdfReader(path)
    fields = reader.get_fields() or {}
    controls = mapping['candidate_controls']
    names = {'choice_' + hashlib.sha256(c['code'].encode()).hexdigest() for c in controls}
    require(len(reader.pages) == 2, 'Unexpected page count')
    require(len(controls) == expected and len(names) == expected, 'Duplicate or missing control identities')
    require(set(fields) == names, 'Field tree does not match candidate mapping')
    require(all(f.get('/V', '/Off') == '/Off' for f in fields.values()), 'Preselected candidate')
    widgets = []
    for page_number, page in enumerate(reader.pages, 1):
        for ref in page.get('/Annots', []):
            widget = ref.get_object()
            if widget.get('/Subtype') != '/Widget':
                continue
            field = widget.get('/Parent', ref).get_object()
            name = field.get('/T')
            require(name in names, 'Orphaned widget')
            control = next(c for c in controls if 'choice_' + hashlib.sha256(c['code'].encode()).hexdigest() == name)
            require(control['page'] == page_number, 'Wrong widget page')
            require(widget.get('/AS') == '/Off', 'Stale checkbox appearance')
            require('/Off' in widget['/AP']['/N'] and '/Yes' in widget['/AP']['/N'], 'Missing checkbox appearance')
            action = widget.get('/A')
            require(action is not None, 'Missing selection-limit activation action')
            action = action.get_object()
            require(action.get('/S') == '/JavaScript' and str(action.get('/JS')) == 'enforceLimits(event.target);', 'Wrong activation script')
            require('/U' not in widget.get('/AA', {}), 'Legacy pre-click action must not coexist')
            widgets.append(name)
    require(len(widgets) == expected and set(widgets) == names, 'Missing or duplicate widgets')
    text = ' '.join(' '.join(p.extract_text().split()) for p in reader.pages)
    context = mapping['context']
    require(context['clustered_precinct_id'] in text, 'Missing cluster heading')
    require(all(p in text for p in context['precincts']), 'Missing constituent precinct')
    for contest in style['contests']:
        require(f'{contest["title"]} / Vote for {contest["maximum_selections"]}' in text, 'Incorrect contest heading or limit')
        for candidate in contest['candidates']:
            require(' '.join(candidate['label'].split()) in text, 'Candidate label missing: ' + candidate['label'])
    if context.get('province', 'present') is None:
        require('PROVINCIAL' not in text and 'SANGGUNIANG BAYAN' not in text, 'Unexpected provincial/municipal contest')
        require('SANGGUNIANG PANLUNGSOD / Vote for 6' in text, 'Wrong Manila council contest')
    return ['PDF syntax', 'two pages', 'candidate labels and limits', 'precinct headings',
            'exact field mapping', 'widget consistency', 'unchecked appearances', 'selection actions present']


def report(output, result):
    bdt.save(output / 'scenario-report.json', result)
    cards = []
    for case in result['cases']:
        images = ''.join(f'<a href="{html.escape(case["pdf"])}"><img alt="{html.escape(case["id"])} page {p}" src="previews/{html.escape(case["id"])}-{p}.png"></a>' for p in (1, 2))
        cards.append(f'<section><h2>{html.escape(case["id"])}</h2><p>{case["contests"]} contests · {case["controls"]} choices · PASS</p><p><a href="{html.escape(case["pdf"])}">Open interactive OBT PDF</a></p><div class="pages">{images}</div><details><summary>Checks and PDF SHA-256</summary><p>{html.escape(", ".join(case["checks"]))}</p><code>{case["sha256"]}</code></details></section>')
    error = f'<p class="error">{html.escape(result["error"])}</p>' if result.get('error') else ''
    content = f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>BDT-to-OBT Scenario</title>
<style>body{{font:15px system-ui;margin:0;color:#202725;background:#f6f8f7}}main{{max-width:1100px;margin:auto;padding:24px}}h1{{font-size:26px}}h2{{font-size:18px;overflow-wrap:anywhere}}section{{border-top:1px solid #bac5bf;padding:24px 0}}a{{color:#126749}}.pages{{display:flex;gap:16px}}img{{width:100%;height:auto}}.pages a{{width:50%}}code{{overflow-wrap:anywhere}}.error{{color:#b42318}}details{{margin-top:16px}}@media(max-width:600px){{main{{padding:16px}}.pages{{display:block}}.pages a{{display:block;width:100%}}}}</style>
<main><h1>BDT → OBT Scenario: {result['status'].upper()}</h1><p>One shared design · Two ballot styles · Three precinct contexts</p>
<p>Research demonstration only. Not approved for official voting.</p>{error}
<p><a href="scenario-report.json">Machine-readable report</a> · <a href="bdt.json">Shared design definition</a></p>
{''.join(cards)}<section><h2>Not tested by this runner</h2><p>Actual Acrobat/Nutrient interaction, physical printing, signatures, Truth QR finalization, and EMS approval. Presence of selection scripts is not proof that a viewer executes them.</p><p>Input hashes establish consistency, not official approval or authenticity.</p></section></main></html>'''
    (output / 'report.html').write_text(content, encoding='utf-8')


def run(bundle, output, cases=CASES):
    output.mkdir(parents=True, exist_ok=False)
    result = {'schema_version': 'bdt-obt-scenario.v1', 'status': 'failed', 'cases': [],
              'viewer_testing': 'not_run', 'physical_printing': 'not_run'}
    try:
        design, inputs = verify_inputs(bundle, cases)
        for name in inputs:
            shutil.copyfile(bundle / name, output / name)
        (output / 'previews').mkdir()
        result['input_hashes'] = {name: bdt.sha((bundle / name).read_bytes()) for name in inputs}
        with tempfile.TemporaryDirectory(prefix='bdt-obt-repeat-') as temp:
            repeat = Path(temp)
            shutil.copyfile(output / design['template'], repeat / design['template'])
            for case, scope, count, contests in cases:
                print(f'Generating {case}', flush=True)
                style = load(bundle / f'{scope}-style.json')
                context = load(bundle / f'{case}-mapping.json')['context']
                name = bdt.render_obt(output, design, style, context)
                mapping = load(output / f'{case}-mapping.json')
                checks = verify_pdf(output / name, mapping, style, count)
                bdt.render_obt(repeat, design, style, context)
                require((output / name).read_bytes() == (repeat / name).read_bytes(), 'PDF regeneration differs')
                require((output / f'{case}-mapping.json').read_bytes() == (repeat / f'{case}-mapping.json').read_bytes(), 'Mapping regeneration differs')
                checks.append('byte-identical regeneration')
                subprocess.run(['pdftoppm', '-scale-to', '1800', '-png', str(output / name), str(output / 'previews' / case)], check=True, capture_output=True)
                result['cases'].append({'id': case, 'pdf': name, 'controls': count, 'contests': contests,
                                       'checks': checks, 'sha256': bdt.sha((output / name).read_bytes())})
                print(f'PASS {case}: {count} controls, {len(checks)} checks', flush=True)
        result['status'] = 'passed'
    except Exception as error:
        result['error'] = str(error)
    report(output, result)
    bdt.save(output / 'run-artifact-hashes.json', {str(p.relative_to(output)): bdt.sha(p.read_bytes()) for p in sorted(output.rglob('*')) if p.is_file()})
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--case', choices=[case[0] for case in CASES])
    args = parser.parse_args()
    result = run(args.bundle, args.output, [case for case in CASES if args.case in (None, case[0])])
    print(f'{result["status"].upper()}: {args.output / "report.html"}')
    if result.get('error'):
        print(result['error'])
    raise SystemExit(0 if result['status'] == 'passed' else 1)
