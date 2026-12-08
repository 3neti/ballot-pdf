import { PDFDocument, StandardFonts, PDFName, PDFString, rgb } from 'pdf-lib';
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

export const santaTeresitaDesign = JSON.parse(readFileSync(new URL('./designs/santa-teresita/1.0.0.json', import.meta.url), 'utf8'));
const headingPalette = JSON.parse(readFileSync(new URL('./designs/contest-heading-palette.json', import.meta.url), 'utf8'));
function canonical(value) {
    if (Array.isArray(value)) return value.map(canonical);
    if (value && typeof value === 'object') return Object.fromEntries(Object.keys(value).sort().map(key => [key, canonical(value[key])]));
    return value;
}

export function limitScript(contests) {
    return 'function enforceLimits(changed) {' +
        'var groups=' + JSON.stringify(contests) + ';' +
        'for(var g=0;g<groups.length;g++){var group=groups[g],selected=[];' +
        'for(var i=0;i<group.fields.length;i++){var f=this.getField(group.fields[i]);if(f&&f.value==="Yes")selected.push(f);}' +
        'if(selected.length>group.limit){if(changed&&group.fields.indexOf(changed.name)>=0){changed.value="Off";}else{for(var j=group.limit;j<selected.length;j++)selected[j].value="Off";}}' +
        'var count=0;for(var k=0;k<group.fields.length;k++){var a=this.getField(group.fields[k]);if(a&&a.value==="Yes")count++;}' +
        'for(var n=0;n<group.fields.length;n++){var b=this.getField(group.fields[n]);if(b)b.readonly=count>=group.limit&&b.value!=="Yes";}}}' +
        'enforceLimits(null);';
}

export async function renderObt(input) {
    if (input.profile !== 'obt-acroform-a4.v1' || !input.election_id || !input.ballot_style_id || !input.label || typeof input.demonstration !== 'boolean' || !Array.isArray(input.contests) || !input.contests.length) throw new Error('Invalid resolved OBT definition');
    const design = input.bdt ?? santaTeresitaDesign;
    const expected = structuredClone(santaTeresitaDesign);
    const background = design.contest?.background;
    if (typeof design.version === 'string' && /^1\.0\.[1-9][0-9]{0,8}$/.test(design.version)
        && typeof background === 'string' && Object.hasOwn(headingPalette, background)) {
        expected.version = design.version;
        expected.contest.background = background;
    }
    if (JSON.stringify(canonical(design)) !== JSON.stringify(canonical(expected))) throw new Error('Unknown or altered BDT version');
    const margin = design.page.margin;
    const textWidth = design.page.width - margin * 2;
    const row = design.candidate;
    const pdf = await PDFDocument.create();
    const date = new Date('2000-01-01T00:00:00Z');
    pdf.setCreationDate(date); pdf.setModificationDate(date);
    pdf.setProducer('3neti OBT renderer obt-acroform-a4.v1');
    pdf.setCreator('3neti/ballot-pdf');
    pdf.setTitle(input.label);
    pdf.setSubject(input.election_id + ' / ' + input.ballot_style_id);
    const font = await pdf.embedFont(StandardFonts.Helvetica);
    const bold = await pdf.embedFont(StandardFonts.HelveticaBold);
    const form = pdf.getForm();
    const mapping = { profile: input.profile, election_id: input.election_id, ballot_style_id: input.ballot_style_id, fields: [] };
    if (input.bdt) {
        mapping.bdt = { id: design.id, version: design.version, sha256: createHash('sha256').update(JSON.stringify(canonical(design))).digest('hex') };
        mapping.reserved_regions = [];
    }
    const groups = [];
    const ids = new Set();
    let page, y;
    function wrap(text, size, width) {
        const words = String(text).split(/\s+/);
        const lines = []; let line = '';
        for (const word of words) {
            if (font.widthOfTextAtSize(word, size) > width) throw new Error('Unbreakable label exceeds layout width');
            const next = line ? line + ' ' + word : word;
            if (font.widthOfTextAtSize(next, size) > width) { lines.push(line); line = word; } else line = next;
        }
        if (line) lines.push(line);
        return lines;
    }
    function addPage(contest, continuation) {
        page = pdf.addPage([design.page.width, design.page.height]);
        page.drawText(input.demonstration ? 'DEMONSTRATION - NOT FOR OFFICIAL VOTING' : 'BALLOT TEMPLATE - REVIEW COPY', { x: margin, y: design.heading.watermark_y, size: 10, font: bold });
        let headingY = design.heading.title_y;
        for (const line of wrap(input.label, design.heading.title_size, input.bdt ? textWidth : 520)) {
            page.drawText(line, { x: margin, y: headingY, size: design.heading.title_size, font: bold }); headingY -= design.heading.title_leading;
        }
        const electionLines = wrap(input.bdt ? (input.election_title ?? input.election_id) : input.election_id, 10, textWidth);
        for (const line of electionLines) {
            page.drawText(line, { x: margin, y: headingY - 4, size: 10, font }); headingY -= 14;
        }
        headingY += 14;
        y = headingY - 38;
        const titleLines = wrap(contest.title + (continuation ? ' (continued)' : ''), design.contest.title_size, input.bdt ? textWidth : 520);
        if (background) {
            const height = (titleLines.length - 1) * design.contest.title_leading + design.contest.title_size + 6;
            page.drawRectangle({ x: margin - 4, y: y + design.contest.title_size + 2 - height, width: textWidth + 8, height, color: rgb(...headingPalette[background]) });
        }
        for (const line of titleLines) {
            page.drawText(line, { x: margin, y, size: design.contest.title_size, font: bold }); y -= design.contest.title_leading;
        }
        page.drawText('Select up to ' + contest.maximum_selections, { x: 36, y, size: 10, font }); y -= 30;
        if (y < 300) throw new Error('Heading exceeds supported layout');
        page.drawText('Page ' + pdf.getPageCount() + ' | Blank template; no vote has been cast.', { x: 36, y: 24, size: 9, font });
        if (input.bdt) {
            for (const [role, bounds] of Object.entries(design.reserved_regions)) {
                mapping.reserved_regions.push({ role, page: pdf.getPageCount(), ...bounds });
                page.drawRectangle({ ...bounds, borderWidth: 0.5, borderColor: rgb(0.4, 0.4, 0.4) });
                page.drawText(role === 'qr' ? 'QR reserved' : `${role === 'precinct' ? 'Precinct' : 'Serial'}: reserved for ACM`, { x: bounds.x + 4, y: bounds.y + (role === 'qr' ? 30 : 6), size: 8, font });
            }
        }
    }
    for (const contest of input.contests) {
        if (!contest.contest_id || ids.has(contest.contest_id) || !contest.title || !Number.isInteger(contest.maximum_selections) || contest.maximum_selections < 1 || contest.maximum_selections > contest.candidates.length) throw new Error('Invalid contest');
        ids.add(contest.contest_id);
        const codes = new Set(); const fields = [];
        addPage(contest, false);
        for (const candidate of contest.candidates) {
            if (!candidate.code || !candidate.name || codes.has(candidate.code)) throw new Error('Invalid candidate mapping');
            codes.add(candidate.code);
            const lines = wrap(candidate.name, row.font_size, input.bdt ? textWidth - row.label_offset : 475);
            const height = Math.max(row.minimum_row_height, lines.length * row.leading + 12);
            if (height > 400) throw new Error('Candidate label exceeds supported layout');
            if (y - height < design.body_bottom) addPage(contest, true);
            if (y - height < design.body_bottom) throw new Error('Candidate row cannot fit below contest heading');
            const name = 'choice_' + createHash('sha256').update(JSON.stringify([contest.contest_id, candidate.code])).digest('hex');
            const field = form.createCheckBox(name);
            field.addToPage(page, { x: margin, y: y - 2, width: row.control_size, height: row.control_size, borderWidth: 1, borderColor: rgb(0,0,0), backgroundColor: rgb(1,1,1) });
            for (const widget of field.acroField.getWidgets()) widget.dict.set(PDFName.of('H'), PDFName.of('N'));
            lines.forEach((line, i) => page.drawText(line, { x: margin + row.label_offset, y: y - i * row.leading, size: row.font_size, font }));
            mapping.fields.push({ field_name: name, contest_id: contest.contest_id, candidate_code: candidate.code, page: pdf.getPageCount(), x: margin, y: y - 2, width: row.control_size, height: row.control_size });
            fields.push(name);
            y -= height;
        }
        groups.push({ limit: contest.maximum_selections, fields });
    }
    pdf.addJavaScript('obt-contest-limits', limitScript(groups));
    const action = pdf.context.obj({ S: PDFName.of('JavaScript'), JS: PDFString.of('enforceLimits(event.target);') });
    for (const entry of mapping.fields) {
        const field = form.getCheckBox(entry.field_name);
        // Activation runs after the checkbox value is committed in Nutrient.
        for (const widget of field.acroField.getWidgets()) widget.dict.set(PDFName.of('A'), action);
    }
    if (!input.bdt) {
        page.drawRectangle({ x: 36, y: 45, width: 72, height: 72, borderWidth: 1, borderColor: rgb(0.4,0.4,0.4) });
        page.drawText('Reserved for authenticated QR on finalization', { x: 120, y: 80, size: 9, font });
    }
    form.updateFieldAppearances(font);
    return { pdf: await pdf.save({ useObjectStreams: false }), mapping };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
    const result = await renderObt(JSON.parse(readFileSync(process.argv[2], 'utf8')));
    writeFileSync(process.argv[3] + '/obt.pdf', result.pdf);
    writeFileSync(process.argv[3] + '/mapping.json', JSON.stringify(result.mapping));
}
