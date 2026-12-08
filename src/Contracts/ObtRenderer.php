<?php

namespace LBHurtado\BallotPdf\Contracts;

use LBHurtado\BallotPdf\Domain\Obt\ObtDefinition;
use LBHurtado\BallotPdf\Domain\Obt\RenderedObt;

interface ObtRenderer
{
    public function render(ObtDefinition $definition): RenderedObt;
}
