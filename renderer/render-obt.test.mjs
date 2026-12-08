import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import { PDFDocument, PDFName } from 'pdf-lib';
import { renderObt, limitScript, santaTeresitaDesign } from './render-obt.mjs';
const fixture = () => ({
    profile: 'obt-acroform-a4.v1', election_id: 'DEMO', ballot_style_id: 'STYLE-DEMO', label: 'Synthetic Manila District 1', demonstration: true,
    contests: [{ contest_id: 'senate-ph', title: 'Senator', maximum_selections: 2, candidates: [{code:'S1',name:'Sample One'},{code:'S2',name:'Sample Two'},{code:'S3',name:'Sample Three'}] }]
});
test('renders deterministic PDFs with exact, initially unchecked AcroForm mapping', async () => {
    const first = await renderObt(fixture()); const second = await renderObt(fixture());
    assert.deepEqual(first.pdf, second.pdf);
    const pdf = await PDFDocument.load(first.pdf);
    assert.equal(pdf.getForm().getFields().length, 3);
    for (const entry of first.mapping.fields) {
        assert.equal(pdf.getForm().getCheckBox(entry.field_name).isChecked(), false);
        for (const widget of pdf.getForm().getCheckBox(entry.field_name).acroField.getWidgets()) {
            assert.equal(widget.dict.lookup(PDFName.of('A')).lookup(PDFName.of('JS')).decodeText(), 'enforceLimits(event.target);');
            assert.equal(widget.dict.has(PDFName.of('AA')), false);
        }
        assert.ok(entry.y >= 148);
        assert.ok(pdf.getPages()[entry.page-1].node.Annots().size() > 0);
    }
    const changed = fixture(); changed.contests[0].candidates[0].name = 'Changed Name';
    assert.notDeepEqual((await renderObt(changed)).pdf, first.pdf);
});
test('enforces limits and unlocks after deselection without changing highlight preferences', () => {
    const fields = {a:{name:'a',value:'Off'},b:{name:'b',value:'Off'},c:{name:'c',value:'Off'}};
    const context = vm.createContext({getField: name => fields[name]});
    vm.runInContext(limitScript([{limit:2, fields:['a','b','c']}]), context);
    fields.a.value = 'Yes'; fields.b.value = 'Yes'; context.enforceLimits(fields.b);
    assert.equal(fields.c.readonly, true);
    fields.c.value = 'Yes'; context.enforceLimits(fields.c);
    assert.equal(fields.c.value, 'Off');
    fields.a.value = 'Off'; context.enforceLimits(fields.a);
    assert.equal(fields.c.readonly, false);
});
test('repeated replacements unlock alternatives and retain the selection limit', () => {
    const fields = {a:{name:'a',value:'Yes'},b:{name:'b',value:'Yes'},c:{name:'c',value:'Off'}};
    const context = vm.createContext({getField: name => fields[name]});
    vm.runInContext(limitScript([{limit:2, fields:['a','b','c']}]), context);
    for (let cycle = 0; cycle < 100; cycle++) {
        for (const [remove, add] of [['a','c'], ['c','a']]) {
            fields[remove].value = 'Off'; context.enforceLimits(fields[remove]);
            assert.equal(fields[add].readonly, false);
            fields[add].value = 'Yes'; context.enforceLimits(fields[add]);
            assert.equal(fields[remove].readonly, true);
            assert.equal(fields[remove].value, 'Off');
            assert.equal(Object.values(fields).filter(field => field.value === 'Yes').length, 2);
        }
    }
});

test('renders palette-only versions without changing the original design or ballot', async () => {
    const base = { ...fixture(), bdt: santaTeresitaDesign };
    const original = await renderObt(base);
    const derived = structuredClone(base);
    derived.bdt.version = '1.0.1';
    derived.bdt.contest.background = 'blue';
    const revised = await renderObt(derived);
    assert.notDeepEqual(revised.pdf, original.pdf);
    assert.deepEqual(revised.mapping.fields, original.mapping.fields);
    assert.deepEqual(revised.mapping.reserved_regions, original.mapping.reserved_regions);
    assert.deepEqual((await renderObt(base)).pdf, original.pdf);
    const tampered = structuredClone(derived);
    tampered.bdt.page.margin += 1;
    await assert.rejects(() => renderObt(tampered), /Unknown or altered BDT/);
    derived.bdt.contest.background = 'red';
    await assert.rejects(() => renderObt(derived), /Unknown or altered BDT/);
});

test('paginates long contests while preserving all candidate identities', async () => {
    const input = fixture(); input.contests[0].candidates = Array.from({length:70}, (_,i)=>({code:'C'+i,name:'Synthetic Candidate '+i}));
    const result = await renderObt(input);
    const pdf = await PDFDocument.load(result.pdf);
    assert.ok(pdf.getPageCount() > 1);
    assert.equal(pdf.getForm().getFields().length, 70);
    assert.equal(new Set(result.mapping.fields.map(f=>f.field_name)).size,70);
});
test('rejects duplicate and unsupported content instead of silently repairing it', async () => {
    const input = fixture(); input.contests[0].candidates.push(input.contests[0].candidates[0]);
    await assert.rejects(()=>renderObt(input), /Invalid candidate/);
    const long = fixture(); long.contests[0].candidates[0].name = 'X'.repeat(300);
    await assert.rejects(()=>renderObt(long), /exceeds/);
});

test('merges one versioned BDT into repeated contests with fixed labels and interactive choices', async () => {
    const input = { ...fixture(), bdt: santaTeresitaDesign, election_title: '2025 Synthetic National Election' };
    input.contests.push({ contest_id: 'mayor', title: 'Municipal Mayor', maximum_selections: 1, candidates: [{code:'M1',name:'A Longer Synthetic Candidate Name For Layout Verification'}, {code:'M2',name:'Another Candidate'}] });
    const result = await renderObt(input);
    const pdf = await PDFDocument.load(result.pdf);
    assert.equal(pdf.getPageCount(), 2);
    assert.equal(result.mapping.bdt.id, 'santa-teresita-a4');
    assert.equal(result.mapping.bdt.version, '1.0.0');
    assert.match(result.mapping.bdt.sha256, /^[a-f0-9]{64}$/);
    assert.equal(result.mapping.reserved_regions.length, 6);
    assert.equal(pdf.getForm().getFields().length, 5);
    for (const entry of result.mapping.fields) {
        const field = pdf.getForm().getCheckBox(entry.field_name);
        assert.equal(field.isReadOnly(), false);
        field.check();
        assert.equal(field.isChecked(), true);
        for (const area of result.mapping.reserved_regions.filter(area => area.page === entry.page)) {
            assert.ok(entry.y >= area.y + area.height, 'selection must not overlap reserved regions');
        }
    }
    assert.deepEqual(result.pdf, (await renderObt(input)).pdf);
    const changed = structuredClone(input);
    changed.label = 'Another jurisdiction';
    changed.contests[0].candidates[0].name = 'Replacement Candidate';
    const other = await renderObt(changed);
    assert.deepEqual(other.mapping.bdt, result.mapping.bdt);
    assert.notDeepEqual(other.pdf, result.pdf);
});

test('paginates a BDT candidate list and reserves all three regions on every page', async () => {
    const input = { ...fixture(), bdt: santaTeresitaDesign };
    input.contests[0].candidates = Array.from({length:70}, (_,i)=>({code:'C'+i,name:'A synthetic candidate with a deliberately longer display name number '+i}));
    const result = await renderObt(input);
    const pdf = await PDFDocument.load(result.pdf);
    assert.ok(pdf.getPageCount() > 2);
    assert.equal(result.mapping.fields.length, 70);
    assert.equal(result.mapping.reserved_regions.length, pdf.getPageCount() * 3);
});

test('rejects mutation or unknown versions of a registered BDT', async () => {
    const bdt = structuredClone(santaTeresitaDesign);
    bdt.page.margin = 1;
    await assert.rejects(renderObt({...fixture(), bdt}), /altered BDT/);
    bdt.version = '2.0.0';
    await assert.rejects(renderObt({...fixture(), bdt}), /altered BDT/);
});
