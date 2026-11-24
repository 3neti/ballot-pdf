import test from 'node:test';
import assert from 'node:assert/strict';
import { PDFDocument, PDFName } from 'pdf-lib';
import { attachReferenceControls } from './attach-reference-controls.mjs';

test('adds a mapped interactive checkbox without painting over the reference face', async () => {
    const pdf = await PDFDocument.create();
    pdf.addPage([600, 1800]);
    const design = { schema_version: 'reference-bdt.v1', candidate_controls: [{code:'RND-C1',contest_id:'C',maximum_selections:1,page:1,circle:{x:40,y:400,width:10,height:10}}] };
    const bytes = await attachReferenceControls(await pdf.save(), design);
    const result = await PDFDocument.load(bytes);
    const fields = result.getForm().getFields();
    assert.equal(fields.length, 1);
    const box = result.getForm().getCheckBox(fields[0].getName());
    assert.equal(box.isReadOnly(), false);
    assert.equal(box.isChecked(), false);
    const widget = box.acroField.getWidgets()[0];
    const action = widget.dict.lookup(PDFName.of('A'));
    assert.equal(action.lookup(PDFName.of('S')).toString(), '/JavaScript');
    assert.equal(action.lookup(PDFName.of('JS')).decodeText(), 'enforceLimits(event.target);');
    assert.equal(widget.dict.has(PDFName.of('AA')), false);
    const normal = widget.dict.lookup(PDFName.of('AP')).lookup(PDFName.of('N'));
    assert.ok(normal.has(PDFName.of('Off')) && normal.has(PDFName.of('Yes')));
    box.check();
    assert.equal(box.isChecked(), true);
    await assert.rejects(attachReferenceControls(bytes, design), /already contains fields/);
});
