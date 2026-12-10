import { PDFDocument } from 'pdf-lib';
import { readFileSync, writeFileSync } from 'node:fs';

const [, , output, qr] = process.argv;
const pdf = await PDFDocument.create();
const page = pdf.addPage([420, 420]);
page.drawText('SYNTHETIC SCAN TEST - NOT FOR VOTING', { x: 25, y: 385, size: 12 });
if (qr) {
    const image = await pdf.embedPng(readFileSync(qr));
    page.drawImage(image, { x: 65, y: 60, width: 290, height: 290 });
}
writeFileSync(output, await pdf.save());
