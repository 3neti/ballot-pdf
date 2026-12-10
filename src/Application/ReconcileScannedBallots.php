<?php

namespace LBHurtado\BallotPdf\Application;

use LBHurtado\BallotPdf\Contracts\BallotPayloadCodec;
use LBHurtado\BallotPdf\Contracts\FrozenAcceptanceLedger;
use LBHurtado\BallotPdf\Contracts\PdfQrScanner;
use LBHurtado\BallotPdf\Contracts\PdfSignatureVerifier;
use LBHurtado\BallotPdf\Contracts\RecordVerifier;
use LBHurtado\BallotPdf\Contracts\WormStore;
use LBHurtado\BallotPdf\Domain\Context\ContestDefinition;
use LBHurtado\BallotPdf\Domain\Context\ElectionContext;
use LBHurtado\BallotPdf\Domain\Evidence\AcceptanceRecord;
use LBHurtado\BallotPdf\Domain\Evidence\ElectionCloseCertificate;
use LBHurtado\BallotPdf\Support\CanonicalJson;
use RuntimeException;

/** The manifest authenticates read-back evidence; it is never a source of tally votes. */
final readonly class ReconcileScannedBallots
{
    public function __construct(
        private BallotPayloadCodec $codec,
        private PdfQrScanner $scanner,
        private FrozenAcceptanceLedger $ledger,
        private WormStore $store,
        private RecordVerifier $records,
        private PdfSignatureVerifier $pdfSignatures,
    ) {}

    /**
     * @param iterable<string> $paths PDF scan attempts, in order
     * @param list<ContestDefinition> $contests Approved ballot mapping
     * @return array{reconciled: bool, accepted_count: int, scanned_count: int, missing_serials: list<string>, events: list<array>, provisional_tally: array, election_return: ?array}
     */
    public function execute(iterable $paths, ElectionContext $context, ElectionCloseCertificate $close, array $contests, string $expectedRulesHash, string $expectedRosterHash): array
    {
        $accepted = $this->frozenSet($context, $close, $expectedRulesHash, $expectedRosterHash);
        $mapping = [];
        $limits = [];
        foreach ($contests as $contest) {
            if (isset($limits[$contest->contestId])) {
                throw new RuntimeException('Duplicate contest in the approved scan mapping.');
            }
            $limits[$contest->contestId] = $contest->maximumSelections;
            foreach ($contest->candidateCodes as $code) {
                if (isset($mapping[$code])) {
                    throw new RuntimeException('Candidate code is not unique in the approved scan mapping.');
                }
                $mapping[$code] = $contest->contestId;
            }
        }
        if ($mapping === []) {
            throw new RuntimeException('An approved contest mapping is required.');
        }

        $events = [];
        $verified = [];
        $tally = [];
        $conflicting = false;
        foreach ($paths as $path) {
            $serial = null;
            try {
                $pdf = @file_get_contents($path);
                if ($pdf === false) {
                    throw new RuntimeException('PDF cannot be read.');
                }
                $scans = $this->scanner->scans($path);
                if ($scans === []) {
                    $events[] = ['classification' => 'unreadable', 'ballot_serial' => null];
                    continue;
                }
                if (hash_file('sha256', $path) !== hash('sha256', $pdf)) {
                    throw new RuntimeException('PDF changed during read-back.');
                }
                $payload = $this->codec->decode($scans);
                if (($payload['truth_signature_valid'] ?? false) !== true) {
                    throw new RuntimeException('Read-back Truth QR signature is not verified.');
                }
                foreach ($context->toArray() as $key => $value) {
                    if (($payload[$key] ?? null) !== $value) {
                        $events[] = ['classification' => 'wrong_context', 'ballot_serial' => null];
                        continue 2;
                    }
                }
                $serial = $payload['paper_ballot_serial'] ?? null;
                if (! is_string($serial) || ! isset($accepted[$serial])) {
                    $events[] = ['classification' => 'unaccepted', 'ballot_serial' => is_string($serial) ? $serial : null];
                    continue;
                }
                $record = $accepted[$serial];
                $this->authenticateReadBack($record, $context, $pdf, $scans);
                $codes = $payload['candidate_codes'] ?? null;
                if (! is_array($codes) || ! array_is_list($codes)) {
                    throw new RuntimeException('Scanned candidate codes are not a list.');
                }
                $seen = [];
                $counts = [];
                foreach ($codes as $code) {
                    if (! is_string($code) || ! isset($mapping[$code]) || isset($seen[$code])) {
                        throw new RuntimeException('Scanned candidate code is unknown or repeated.');
                    }
                    $seen[$code] = true;
                    $contest = $mapping[$code];
                    $counts[$contest] = ($counts[$contest] ?? 0) + 1;
                    if ($counts[$contest] > $limits[$contest]) {
                        throw new RuntimeException('Scanned selections exceed the contest limit.');
                    }
                }
                if (isset($verified[$serial])) {
                    $events[] = ['classification' => 'duplicate_exact', 'ballot_serial' => $serial];
                    continue;
                }
                foreach ($codes as $code) {
                    $tally[$code] = ($tally[$code] ?? 0) + 1;
                }
                $verified[$serial] = ['ballot_serial' => $serial, 'pdf_sha256' => $record->pdfSha256, 'payload_sha256' => $record->payloadSha256];
                $events[] = ['classification' => 'verified', 'ballot_serial' => $serial];
            } catch (\Exception $error) {
                $conflict = is_string($serial) && isset($accepted[$serial]);
                $conflicting = $conflicting || $conflict;
                $events[] = ['classification' => $conflict ? 'conflicting' : 'invalid_scan', 'ballot_serial' => $serial, 'reason' => $error->getMessage()];
            }
        }

        ksort($tally, SORT_STRING);
        ksort($verified, SORT_STRING);
        $missing = array_values(array_map('strval', array_diff(array_keys($accepted), array_keys($verified))));
        sort($missing, SORT_STRING);
        $reconciled = $missing === [] && ! $conflicting;

        return [
            'reconciled' => $reconciled,
            'accepted_count' => count($accepted),
            'scanned_count' => count($verified),
            'missing_serials' => $missing,
            'events' => $events,
            'provisional_tally' => $tally,
            'election_return' => $reconciled ? [
                'artifact_type' => 'election-return',
                'artifact_version' => 'strict-scan-v1',
                'election_context' => $context->toArray(),
                'close_certificate_sha256' => $close->hash(),
                'eligible_ballot_count' => count($verified),
                'eligible_ballots' => array_values($verified),
                'tally' => $tally,
            ] : null,
        ];
    }

    /** @return array<string, AcceptanceRecord> */
    private function frozenSet(ElectionContext $context, ElectionCloseCertificate $close, string $rulesHash, string $rosterHash): array
    {
        $records = $this->ledger->records();
        $expected = (new BuildElectionCloseCertificate)->execute($context->electionId, $context->precinctId, $close->closedAt, $records, $rulesHash, $rosterHash, $close->reconciliation);
        $unsigned = $close->toArray();
        $unsigned['signature'] = [];
        $bytes = CanonicalJson::encode($unsigned);
        if ($this->ledger->closeCertificateHash() !== $close->hash() || $bytes !== CanonicalJson::encode($expected->toArray())
            || $close->signature === [] || ! $this->records->verify('election-close-certificate', $context->electionId, $context->precinctId, $bytes, $close->signature)) {
            throw new RuntimeException('Signed close certificate does not match the frozen ledger.');
        }
        $accepted = [];
        foreach ($records as $record) {
            if (isset($accepted[$record->serial]) || $record->status !== 'accepted'
                || ($record->context['election_id'] ?? null) !== $context->electionId
                || ($record->context['precinct_id'] ?? null) !== $context->precinctId
                || ($record->context['ballot_style_id'] ?? null) !== $context->ballotStyleId) {
                throw new RuntimeException('Frozen ledger contains a duplicate or out-of-scope record.');
            }
            $accepted[$record->serial] = $record;
        }

        return $accepted;
    }

    private function authenticateReadBack(AcceptanceRecord $record, ElectionContext $context, string $pdf, array $scans): void
    {
        $manifest = $this->store->manifest($record->serial);
        if ($manifest === null || $manifest->hash() !== $record->manifestSha256 || hash('sha256', $pdf) !== $record->pdfSha256) {
            throw new RuntimeException('PDF or acceptance manifest does not match the frozen record.');
        }
        $data = $manifest->toArray();
        (new ValidateAcceptanceManifest)->execute($data);
        $signature = $data['manifest_signature'];
        unset($data['manifest_signature']);
        $expected = $data['truth_qr_scans'];
        sort($expected, SORT_STRING);
        sort($scans, SORT_STRING);
        if ($scans !== $expected || $data['payload_sha256'] !== $record->payloadSha256
            || ($data['truth_qr_payload_sha256'] ?? null) !== $record->payloadSha256
            || $data['pdf_sha256'] !== $record->pdfSha256 || $data['ballot_serial'] !== $record->serial
            || $data['acceptance_id'] !== $record->acceptanceId || $data['acceptance_sequence'] !== $record->sequence
            || $data['status'] !== 'accepted' || CanonicalJson::encode($data['context']) !== CanonicalJson::encode($record->context)
            || ! $this->records->verify('ballot.acceptance-manifest', $context->electionId, $context->precinctId, CanonicalJson::encode($data), $signature)
            || ! $this->pdfSignatures->verify($pdf, $context->electionId, $context->precinctId, $data['pdf_signature'])) {
            throw new RuntimeException('Read-back QR, PDF signature or acceptance evidence does not agree.');
        }
    }
}
