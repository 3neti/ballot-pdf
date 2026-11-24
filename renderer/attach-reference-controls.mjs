import { readFileSync, writeFileSync } from 'node:fs';
import { PDFDocument, PDFName, PDFString } from 'pdf-lib';
import { createHash } from 'node:crypto';
import { pathToFileURL } from 'node:url';
import { limitScript } from './render-obt.mjs';

export async function attachReferenceControls(bytes, design) {
    const pdf = await PDFDocument.load(bytes, { updateMetadata: false });
    const form = pdf.getForm();
    if (form.getFields().length) throw new Error('Reference PDF already contains fields');
    if (design.schema_version !== 'reference-bdt.v1') throw new Error('Unsupported reference design');
    const groups = new Map();
    const names = new Set();
    for (const control of design.candidate_controls) {
        const name = 'choice_' + createHash('sha256').update(control.code).digest('hex');
        if (names.has(name)) throw new Error('Duplicate candidate control');
        names.add(name);
        const page = pdf.getPages()[control.page - 1];
        const { x, y, width, height } = control.circle;
        if (!page || x < 0 || y < 0 || x + width > page.getWidth() || y + height > page.getHeight()) throw new Error('Invalid candidate control bounds');
        const field = form.createCheckBox(name);
        field.addToPage(page, { x, y, width, height, borderWidth: 0 });
        const appearance = content => pdf.context.register(pdf.context.flateStream(content, {
            Type: 'XObject', Subtype: 'Form', BBox: [0, 0, width, height], Resources: {},
        }));
        const off = appearance('');
        const cx = width / 2, cy = height / 2, r = Math.min(width, height) * 0.3, k = r * 0.5522847498;
        const on = appearance(`q 0 g ${cx+r} ${cy} m ${cx+r} ${cy+k} ${cx+k} ${cy+r} ${cx} ${cy+r} c ${cx-k} ${cy+r} ${cx-r} ${cy+k} ${cx-r} ${cy} c ${cx-r} ${cy-k} ${cx-k} ${cy-r} ${cx} ${cy-r} c ${cx+k} ${cy-r} ${cx+r} ${cy-k} ${cx+r} ${cy} c f Q`);
        for (const widget of field.acroField.getWidgets()) {
            widget.dict.set(PDFName.of('H'), PDFName.of('N'));
            widget.dict.set(PDFName.of('AP'), pdf.context.obj({ N: { Off: off, Yes: on } }));
            widget.dict.set(PDFName.of('AS'), PDFName.of('Off'));
            widget.dict.set(PDFName.of('A'), pdf.context.obj({ S: PDFName.of('JavaScript'), JS: PDFString.of('enforceLimits(event.target);') }));
        }
        form.markFieldAsClean(field.ref);
        const group = groups.get(control.contest_id) ?? { limit: control.maximum_selections, fields: [] };
        if (group.limit !== control.maximum_selections) throw new Error('Conflicting contest limits');
        group.fields.push(name);
        groups.set(control.contest_id, group);
    }
    pdf.addJavaScript('reference-contest-limits', limitScript([...groups.values()]));
    return pdf.save({ useObjectStreams: false, updateFieldAppearances: false });
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
    const [designPath, ...files] = process.argv.slice(2);
    const design = JSON.parse(readFileSync(designPath, 'utf8'));
    for (const file of files) {
        const bytes = await attachReferenceControls(readFileSync(file), design);
        const check = await PDFDocument.load(bytes);
        if (check.getForm().getFields().length !== design.candidate_controls.length) throw new Error('Control round trip failed');
        writeFileSync(file, bytes);
        console.log(`${file}: ${check.getForm().getFields().length} interactive choices`);
    }
}
