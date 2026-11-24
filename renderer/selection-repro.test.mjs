import test from 'node:test';
import assert from 'node:assert/strict';
import { PDFDocument, PDFName } from 'pdf-lib';
import { selectionRepro } from './selection-repro.mjs';

for (const mode of ['mouse-up', 'validation', 'activation']) {
    test('diagnostic ' + mode + ' fixture preserves exact actions and writable fields', async () => {
        const first = await selectionRepro(mode);
        assert.deepEqual(first.pdf, (await selectionRepro(mode)).pdf);
        const pdf = await PDFDocument.load(first.pdf);
        assert.equal(pdf.getForm().getFields().length, 3);
        assert.equal(first.mapping.candidate_controls.length, 3);
        for (const field of pdf.getForm().getFields()) {
            assert.equal(field.isReadOnly(), false);
            assert.equal(field.isChecked(), false);
            if (mode === 'validation') {
                const actions = field.acroField.dict.lookup(PDFName.of('AA'));
                assert.ok(actions.has(PDFName.of('V')));
            } else if (mode === 'activation') {
                for (const widget of field.acroField.getWidgets()) {
                    const action = widget.dict.lookup(PDFName.of('A'));
                    assert.equal(action.lookup(PDFName.of('S')).toString(), '/JavaScript');
                    assert.equal(action.lookup(PDFName.of('JS')).decodeText(), 'enforceLimits(event.target);');
                    assert.equal(widget.dict.has(PDFName.of('AA')), false);
                }
            } else {
                for (const widget of field.acroField.getWidgets()) {
                    assert.ok(widget.dict.lookup(PDFName.of('AA')).has(PDFName.of('U')));
                }
            }
        }
    });
}
test('rejects unsupported diagnostic action modes', async () => {
    await assert.rejects(selectionRepro('unknown'), /Unknown/);
});
