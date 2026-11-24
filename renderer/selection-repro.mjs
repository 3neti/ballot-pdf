import { PDFDocument, PDFName, PDFString } from 'pdf-lib';
import { createHash } from 'node:crypto';
import { mkdirSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { limitScript } from './render-obt.mjs';

// Keep legacy modes for comparison with the vendor-supported activation binding.
export async function selectionRepro(mode) {
    if (!['mouse-up', 'validation', 'activation'].includes(mode)) throw new Error('Unknown reproduction mode');
    const pdf = await PDFDocument.create();
    pdf.setCreationDate(new Date('2000-01-01T00:00:00Z'));
    pdf.setModificationDate(new Date('2000-01-01T00:00:00Z'));
    const page = pdf.addPage();
    const codes = ['TEST-C1', 'TEST-C2', 'TEST-C3'];
    const names = codes.map(code => 'choice_' + createHash('sha256').update(code).digest('hex'));
    page.drawText('DEMONSTRATION ONLY - selection event reproduction', { x: 40, y: 780, size: 14 });
    page.drawText('Choose up to two | ' + mode, { x: 40, y: 750, size: 12 });
    for (const [index, name] of names.entries()) {
        const field = pdf.getForm().createCheckBox(name);
        field.addToPage(page, { x: 40, y: 680 - index * 50, width: 18, height: 18 });
        page.drawText(codes[index], { x: 70, y: 684 - index * 50, size: 14 });
        if (mode === 'validation') {
            field.acroField.dict.set(PDFName.of('AA'), pdf.context.obj({ V: { S: PDFName.of('JavaScript'), JS: PDFString.of('validateChoice(event);') } }));
        } else if (mode === 'activation') {
            for (const widget of field.acroField.getWidgets()) {
                widget.dict.set(PDFName.of('A'), pdf.context.obj({ S: PDFName.of('JavaScript'), JS: PDFString.of('enforceLimits(event.target);') }));
            }
        } else {
            for (const widget of field.acroField.getWidgets()) {
                widget.dict.set(PDFName.of('AA'), pdf.context.obj({ U: { S: PDFName.of('JavaScript'), JS: PDFString.of('enforceLimits(event.target);') } }));
            }
        }
    }
    const script = mode !== 'validation' ? limitScript([{ limit: 2, fields: names }])
        : `function validateChoice(e){var names=${JSON.stringify(names)},count=0;for(var i=0;i<names.length;i++){var v=names[i]===e.target.name?e.value:this.getField(names[i]).value;if(v==='Yes')count++;}if(count>2){e.rc=false;app.alert('Select no more than 2 candidates. Deselect a candidate before choosing another.');}}`;
    pdf.addJavaScript('selection-repro', script);
    const mapping = { candidate_controls: codes.map(code => ({ code, contest_id: 'TEST', maximum_selections: 2 })) };
    return { pdf: await pdf.save({ useObjectStreams: false }), mapping };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
    if (!process.argv[2]) throw new Error('Supply a new output directory');
    const directory = resolve(process.argv[2]);
    mkdirSync(directory, { recursive: false });
    for (const mode of ['mouse-up', 'validation', 'activation']) {
        const result = await selectionRepro(mode);
        writeFileSync(resolve(directory, mode + '.pdf'), result.pdf, { flag: 'wx' });
        writeFileSync(resolve(directory, mode + '.json'), JSON.stringify(result.mapping, null, 2), { flag: 'wx' });
    }
}
