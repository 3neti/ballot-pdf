<?php

namespace LBHurtado\BallotPdf\Domain\Obt;

use LBHurtado\BallotPdf\Support\CanonicalJson;

final readonly class RenderedObt
{
    public function __construct(public string $pdf, public array $mapping)
    {
        if (! str_starts_with($pdf, '%PDF-')) {
            throw new \InvalidArgumentException('Renderer did not return a PDF.');
        }
    }

    public function pdfHash(): string
    {
        return hash('sha256', $this->pdf);
    }

    public function mappingHash(): string
    {
        return hash('sha256', CanonicalJson::encode($this->mapping));
    }
}
