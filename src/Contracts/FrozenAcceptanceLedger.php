<?php

namespace LBHurtado\BallotPdf\Contracts;

interface FrozenAcceptanceLedger extends AcceptanceLedger
{
    /** Hash of the closure actually committed by this ledger, or null while open. */
    public function closeCertificateHash(): ?string;
}
