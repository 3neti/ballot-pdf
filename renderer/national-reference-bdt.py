"""R&D: one programmable design, source-extracted ballot styles, separate context.

No official candidate identifiers or jurisdiction approvals are inferred here.
Requires reportlab, pdfplumber, pypdf and Pillow. See the companion test module.
"""
import argparse
import hashlib
import io
import json
import math
from pathlib import Path
import re
import subprocess

import pdfplumber
from PIL import Image
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader


TITLES = {
    'SENATOR': 'SENATOR',
    'MEMBER, HOUSE OF REPRESENTATIVES': 'HOUSE',
    'PROVINCIAL GOVERNOR': 'GOVERNOR',
    'PROVINCIAL VICE-GOVERNOR': 'VICE_GOVERNOR',
    'MEMBER, SANGGUNIANG PANLALAWIGAN': 'PROVINCIAL_BOARD',
    'MAYOR': 'MAYOR', 'VICE-MAYOR': 'VICE_MAYOR',
    'MEMBER, SANGGUNIANG BAYAN': 'MUNICIPAL_COUNCIL',
    'MEMBER, SANGGUNIANG PANLUNGSOD': 'CITY_COUNCIL',
    'PARTY LIST': 'PARTY_LIST',
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def save(path, value):
    path.write_text(canonical(value), encoding='utf-8')


def extract_style(source, scope):
    contests = []
    with pdfplumber.open(source) as pdf:
        for page_number, page in enumerate(pdf.pages, 1):
            headers = sorted({round(r['top'], 3): r for r in page.rects
                              if r['width'] > 500 and 47 < r['height'] < 48}.values(), key=lambda r: r['top'])
            sections = []
            for header in headers:
                text = page.crop((header['x0'], header['top'], header['x1'], header['bottom'])).extract_text()
                match = re.match(r'^(.+?)\s*/\s*Vote for (\d+)', text or '')
                if not match or match[1] not in TITLES:
                    raise ValueError(f'Unknown contest heading: {text}')
                contest = {'id': TITLES[match[1]], 'title': match[1], 'maximum_selections': int(match[2]), 'candidates': []}
                contests.append(contest)
                sections.append((header['bottom'], contest))
            for circle in page.curves:
                if not (9 < circle['width'] < 11 and 9 < circle['height'] < 11):
                    raise ValueError('Unexpected source curve')
                cx, cy = circle['x0'] + circle['width'] / 2, circle['top'] + circle['height'] / 2
                cells = [r for r in page.rects if r['x0'] < cx < r['x1'] and r['top'] < cy < r['bottom'] and 125 < r['width'] < 140 and r['height'] < 40]
                if not cells:
                    raise ValueError('Candidate circle has no grid cell')
                cell = min(cells, key=lambda r: r['width'] * r['height'])
                text = page.crop((circle['x1'], cell['top'], cell['x1'], cell['bottom'])).extract_text(x_tolerance=1, y_tolerance=2)
                match = re.match(r'^(\d+)\.?\s+(.+)', (text or '').replace('\n', ' '))
                if not match:
                    raise ValueError(f'Unparsed candidate: {text}')
                contest = max((s for s in sections if s[0] < cy), key=lambda s: s[0])[1]
                authority = 'NATIONAL' if contest['id'] in ('SENATOR', 'PARTY_LIST') else scope
                contest['candidates'].append({'code': f'RND-2025-{authority}-{contest["id"]}-{int(match[1]):03}',
                    'number': int(match[1]), 'label': match[2], 'source_page': page_number})
    for contest in contests:
        contest['candidates'].sort(key=lambda c: c['number'])
        if len({c['number'] for c in contest['candidates']}) != len(contest['candidates']):
            raise ValueError('Duplicate candidate number')
    return {'schema_version': 'research-ballot-style.v1', 'scope': scope,
            'source_sha256': sha(source.read_bytes()), 'candidate_codes': 'synthetic R&D, not approved registry identifiers', 'contests': contests}


def layout(design, style):
    placements = []
    ids = [c['id'] for c in style['contests']]
    codes = [c['code'] for contest in style['contests'] for c in contest['candidates']]
    if len(ids) != len(set(ids)) or len(codes) != len(set(codes)):
        raise ValueError('Duplicate contest or candidate identity')
    if any(not c['candidates'] or not 1 <= c['maximum_selections'] <= len(c['candidates']) for c in style['contests']):
        raise ValueError('Invalid contest selection limit or empty contest')
    for page in (1, 2):
        top = design['body_top']
        sections = [c for c in style['contests'] if (c['id'] == 'PARTY_LIST') == (page == 2)]
        for contest in sections:
            rows = math.ceil(len(contest['candidates']) / design['columns'])
            height = design['section_height'] + rows * design['row_height']
            if top + height > design['body_bottom']:
                raise ValueError('Ballot exceeds approved two-page layout; explicit new design required')
            placements.append((page, top, rows, contest))
            top += height
    return placements


def draw_text(c, text, x, y, width, size=9, font='Helvetica-Bold'):
    # Two-line fitting is bounded; illegible text fails rather than being clipped.
    words, lines, line = text.split(), [], ''
    for word in words:
        trial = f'{line} {word}'.strip()
        if c.stringWidth(trial, font, size) > width and line:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    if len(lines) > 2 or any(c.stringWidth(line, font, size) > width for line in lines):
        if size <= 7:
            raise ValueError(f'Candidate label cannot fit: {text}')
        return draw_text(c, text, x, y, width, size - 0.25, font)
    c.setFont(font, size)
    for n, line in enumerate(lines):
        if c.stringWidth(line, font, size) > width:
            raise ValueError(f'Unbreakable label cannot fit: {text}')
        c.drawString(x, y - n * (size + 0.5), line)


def render_obt(output, design, style, context):
    if sha((output / design['template']).read_bytes()) != design['template_pdf_sha256']:
        raise ValueError('Template integrity failure')
    context = {**context, 'bdt_sha256': sha(canonical(design).encode()), 'ballot_style_sha256': sha(canonical(style).encode())}
    width, height = design['page_size']
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=(width, height), invariant=1)
    controls = []
    positions = layout(design, style)
    for page_number in (1, 2):
        c.setFillColorRGB(0, 0, 0)
        draw_text(c, context['election_title'], 223, height - 109, 270, 8)
        draw_text(c, context['heading'], 223, height - 133, 270, 8)
        c.setFont('Helvetica', 9)
        context_offset = 22 if page_number == 2 else 0
        c.drawRightString(571, height - 183 - context_offset, 'Clustered Precinct ID: ' + context['clustered_precinct_id'])
        c.drawRightString(571, height - 196 - context_offset, 'Precincts in Cluster:')
        precinct_lines = [', '.join(context['precincts'][i:i + 4]) for i in range(0, len(context['precincts']), 4)]
        for n, line in enumerate(precinct_lines):
            c.drawRightString(571, height - 209 - context_offset - n * 11, line)
        section_index = 0
        for page, top, rows, contest in positions:
            if page != page_number:
                continue
            x, w, sh, rh = design['body_left'], design['body_width'], design['section_height'], design['row_height']
            c.setFillColorRGB(*design['header_colors'][section_index % 2])
            c.setStrokeColorRGB(0, 0, 0)
            c.setLineWidth(0.65)
            c.rect(x, height - top - sh, w, sh, fill=1, stroke=1)
            c.setFillColorRGB(0, 0, 0)
            c.setFont('Helvetica-Bold', 9)
            c.drawCentredString(x + w / 2, height - top - 19, f'{contest["title"]} / Vote for {contest["maximum_selections"]}')
            c.drawCentredString(x + w / 2, height - top - 34, f'(Bumoto ng hindi hihigit sa {contest["maximum_selections"]})')
            cw = w / design['columns']
            for row in range(rows):
                for col in range(design['columns']):
                    left, rowtop = x + col * cw, top + sh + row * rh
                    c.rect(left, height - rowtop - rh, cw, rh, fill=0, stroke=1)
            for index, candidate in enumerate(contest['candidates']):
                col, row = divmod(index, rows)
                left, rowtop = x + col * cw, top + sh + row * rh
                cx, cy = left + 10.4, height - rowtop - rh / 2
                c.setStrokeColorRGB(1, 0.25, 0.2)
                c.circle(cx, cy, 5.1, fill=0, stroke=1)
                c.setStrokeColorRGB(0, 0, 0)
                draw_text(c, f'{candidate["number"]}. {candidate["label"]}', left + 18, height - rowtop - 9, cw - 20)
                controls.append({'code': candidate['code'], 'contest_id': contest['id'],
                    'maximum_selections': contest['maximum_selections'], 'page': page_number,
                    'circle': {'x': cx - 5.1, 'y': cy - 5.1, 'width': 10.2, 'height': 10.2}})
            section_index += 1
        c.showPage()
    c.save()
    writer = PdfWriter(clone_from=output / design['template'])
    overlay = PdfReader(buffer)
    for p, extra in zip(writer.pages, overlay.pages):
        p.merge_page(extra)
    writer.add_metadata({'/Title': f'RESEARCH OBT - {context["id"]}', '/Subject': canonical(context), '/Keywords': 'UNAPPROVED DEMONSTRATION; NOT FOR OFFICIAL VOTING'})
    name = f'OBT-{context["id"]}-DEMO.pdf'
    with (output / name).open('wb') as f:
        writer.write(f)
    mapping = {'schema_version': 'reference-bdt.v1', 'bdt_id': design['id'], 'bdt_sha256': sha(canonical(design).encode()),
               'style_sha256': sha(canonical(style).encode()), 'context': context, 'candidate_controls': controls}
    map_path = output / f'{context["id"]}-mapping.json'
    save(map_path, mapping)
    subprocess.run(['node', str(Path(__file__).with_name('attach-reference-controls.mjs')), str(map_path), str(output / name)], check=True)
    return name


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('santa_source', type=Path)
    parser.add_argument('manila_source', type=Path)
    parser.add_argument('prior_bundle', type=Path)
    parser.add_argument('background_prefix', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    prior = json.loads((args.prior_bundle / 'bdt.json').read_text())
    template = args.prior_bundle / 'BDT-SANTA-TERESITA-v1.0.0.pdf'
    if sha(template.read_bytes()) != prior['template_pdf_sha256']:
        raise ValueError('Prior BDT hash mismatch')
    design = {'schema_version': 'programmable-reference-bdt.v1', 'id': 'BDT-2025-NATIONAL-ELECTIONS',
        'version': '1.0.0', 'status': 'research-demonstration', 'template': 'BDT-2025-NATIONAL-ELECTIONS-v1.0.0.pdf',
        'page_size': [612.28345, 1913.3859], 'columns': 4, 'body_left': 40.22,
        'body_width': 532.0, 'body_top': 279.07, 'body_bottom': 1760,
        'section_height': 47.622, 'row_height': 23.811,
        'header_colors': [[0.85, 0.9, 0.8], [0.61, 0.76, 0.77]],
        'base_bdt_sha256': sha(template.read_bytes()), 'artwork_mode': '180dpi raster header/footer, vector body and selection controls',
        'repeat': 'contest sections and candidate rows from style; party list on page two',
        'slots': ['election_title', 'heading', 'clustered_precinct_id', 'precincts', 'contests', 'candidates']}
    width, height = design['page_size']
    c = canvas.Canvas(str(args.output / design['template']), pagesize=(width, height), invariant=1)
    c.setTitle('RESEARCH BDT 2025 NATIONAL ELECTIONS v1.0.0 - unmerged programmable background')
    for page in (1, 2):
        image = Image.open(f'{args.background_prefix}-{page}.png')
        scale = image.width / width
        top = image.crop((0, 0, image.width, round(270 * scale)))
        bottom = image.crop((0, round(1760 * scale), image.width, image.height))
        c.drawImage(ImageReader(top), 0, height - 270, width, 270)
        c.drawImage(ImageReader(bottom), 0, 0, width, height - 1760)
        # Preserve the original side registration marks without carrying old contest text.
        for start, end in [(0, 32), (580, width)]:
            strip = image.crop((round(start * scale), round(270 * scale), round(end * scale), round(1760 * scale)))
            c.drawImage(ImageReader(strip), start, height - 1760, end - start, 1490)
        c.showPage()
    c.save()
    design['template_pdf_sha256'] = sha((args.output / design['template']).read_bytes())
    save(args.output / 'bdt.json', design)
    santa = extract_style(args.santa_source, 'SANTA-TERESITA')
    manila = extract_style(args.manila_source, 'MANILA-1ST-DISTRICT')
    expected = {'SENATOR': 66, 'HOUSE': 4, 'MAYOR': 11, 'VICE_MAYOR': 7, 'CITY_COUNCIL': 26, 'PARTY_LIST': 155}
    if {c['id']: len(c['candidates']) for c in manila['contests']} != expected:
        raise ValueError('Manila extraction does not match inspected reference')
    for style in (santa, manila):
        save(args.output / f'{style["scope"]}-style.json', style)
    election_title = 'MAY 12, 2025 NATIONAL, LOCAL AND BARMM PARLIAMENTARY ELECTIONS'
    for barangay in ('ANTIPOLO', 'SINIPIAN'):
        context = json.loads((args.prior_bundle / f'context-{barangay}.json').read_text())
        context.update({'id': f'SANTA-TERESITA-{barangay}-{context["clustered_precinct_id"]}',
                        'heading': f'{barangay}, SANTA TERESITA, BATANGAS', 'election_title': election_title})
        render_obt(args.output, design, santa, context)
    context = {'id': 'MANILA-1ST-DISTRICT-39010001', 'election_id': '2025NLE', 'province': None,
        'city': 'CITY OF MANILA', 'legislative_district': '1ST DISTRICT', 'barangay': 'BARANGAY 1',
        'heading': 'BARANGAY 1, TONDO, NATIONAL CAPITAL REGION - MANILA',
        'election_title': election_title, 'clustered_precinct_id': '39010001',
        'precincts': ['0001A', '0001B', '0002A', '0002B', '0003A'],
        'context_source': 'Supplied Manila reference PDF, not independently approved POP lookup',
        'source_sha256': sha(args.manila_source.read_bytes())}
    render_obt(args.output, design, manila, context)
    save(args.output / 'artifact-hashes.json', {p.name: sha(p.read_bytes()) for p in sorted(args.output.iterdir()) if p.is_file()})


if __name__ == '__main__':
    main()
