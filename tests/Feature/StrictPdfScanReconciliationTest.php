<?php

use LBHurtado\BallotPdf\Application\AcceptFinalizedBallot;
use LBHurtado\BallotPdf\Application\CloseElection;
use LBHurtado\BallotPdf\Application\ReconcileScannedBallots;
use LBHurtado\BallotPdf\Contracts\BallotPayloadCodec;
use LBHurtado\BallotPdf\Domain\Ballot\FinalizedBallot;
use LBHurtado\BallotPdf\Domain\Context\ContestDefinition;
use LBHurtado\BallotPdf\Domain\Context\ElectionContext;
use LBHurtado\BallotPdf\Infrastructure\Signing\DeterministicPdfSignatureProvider;
use LBHurtado\BallotPdf\Infrastructure\Signing\DeterministicRecordSigner;
use LBHurtado\BallotPdf\Infrastructure\Signing\DeterministicRecordVerifier;
use LBHurtado\BallotPdf\Infrastructure\Storage\FilesystemAcceptanceLedger;
use LBHurtado\BallotPdf\Infrastructure\Storage\FilesystemWormStore;
use LBHurtado\BallotPdf\Infrastructure\Verification\ZbarPdfQrScanner;
use LBHurtado\TruthQr\Contracts\CandidateCodes;
use LBHurtado\TruthQr\Contracts\SigningKeyProvider;
use LBHurtado\TruthQr\Contracts\TrustedPublicKeyResolver;
use LBHurtado\TruthQr\Core\CanonicalJson;
use LBHurtado\TruthQr\Crypto\Ed25519RecordSigner;
use LBHurtado\TruthQr\Crypto\SigningKey;
use LBHurtado\TruthQr\Election\BallotQrPayload;
use LBHurtado\TruthQr\Election\SignedBallotPayloadEnvelope;
use LBHurtado\TruthQr\Election\SignedBallotQrPayload;
use LBHurtado\TruthQr\Image\StandardQrCode;
use LBHurtado\TruthQr\Image\ZbarPngQrCodeDecoder;

it('reconciles real PDF scans without manifest fallback or double counting', function (): void {
    foreach (['node', 'pdftoppm', 'zbarimg'] as $tool) {
        if (trim((string) shell_exec('command -v '.escapeshellarg($tool))) === '') {
            $this->markTestSkipped("{$tool} is required for real PDF read-back.");
        }
    }
    $renderer = dirname(__DIR__, 2).'/renderer';
    if (! is_file($renderer.'/node_modules/pdf-lib/package.json')) {
        $this->markTestSkipped('Install renderer Node dependencies for real PDF read-back.');
    }
    $pair = sodium_crypto_sign_keypair();
    $keys = new class($pair) implements SigningKeyProvider, TrustedPublicKeyResolver {
        public function __construct(private string $pair) {}
        public function forRecord(string $purpose, string $electionId, string $precinctId): SigningKey { return new SigningKey('scan-test', sodium_crypto_sign_secretkey($this->pair)); }
        public function resolve(string $keyId, string $purpose, string $electionId, string $precinctId): ?string {
            return $keyId === 'scan-test' && $electionId === 'DEMO' && $precinctId === 'P1' ? sodium_crypto_sign_publickey($this->pair) : null;
        }
    };
    $codes = new class implements CandidateCodes {
        public function codesForPayload(array $payload): array { return $payload['candidate_codes']; }
        public function selectionsForCodes(array $codes): array { return ['senator' => $codes]; }
        public function codeTotalsForTally(array $tally): array { return []; }
        public function tallyForCodeTotals(array $codeTotals): array { return []; }
    };
    $signed = new SignedBallotQrPayload(new BallotQrPayload(new CanonicalJson, $codes), new Ed25519RecordSigner($keys, $keys));
    $codec = new class($signed) implements BallotPayloadCodec {
        public function __construct(private SignedBallotQrPayload $signed) {}
        public function encode(array $payload): array { return [(new SignedBallotPayloadEnvelope)->wrap($this->signed->encode($payload))]; }
        public function decode(array $scans): array { return $this->signed->decode((new SignedBallotPayloadEnvelope)->unwrap($scans[0])); }
    };
    $root = sys_get_temp_dir().'/ballot-pdf-strict-'.bin2hex(random_bytes(8));
    mkdir($root, 0700);
    $context = new ElectionContext('DEMO', 'P1', 'STYLE', hash('sha256', 'mapping'), 'pdf-authoritative');
    $payload = $context->toArray() + [
        'paper_ballot_serial' => 'SERIAL-1',
        'document_profile' => ['type' => 'official-ballot', 'id' => 'OBT', 'hash' => hash('sha256', 'obt'), 'asset_bundle_id' => 'ASSETS', 'asset_bundle_hash' => hash('sha256', 'assets')],
        'candidate_codes' => ['C1'],
    ];
    $scans = $codec->encode($payload);
    file_put_contents($root.'/qr.png', (new StandardQrCode(new ZbarPngQrCodeDecoder))->renderPng($scans[0], true));
    foreach (['qr' => $root.'/qr.png', 'blank' => null] as $name => $qr) {
        $process = proc_open(['node', $renderer.'/strict-scan-fixture.mjs', $root.'/'.$name.'.pdf', ...($qr === null ? [] : [$qr])], [], $pipes);
        expect(is_resource($process) && proc_close($process) === 0)->toBeTrue();
    }
    $provider = new DeterministicPdfSignatureProvider;
    $signer = new DeterministicRecordSigner;
    $verifier = new DeterministicRecordVerifier;
    $scanner = new ZbarPdfQrScanner;
    $rules = hash('sha256', 'rules');
    $roster = hash('sha256', 'roster');
    $contests = [new ContestDefinition('senator', 1, ['C1', 'C2'])];
    $closeAt = '2025-05-12T19:00:00+08:00';
    $run = function (string $name, ?string $input) use ($root, $provider, $signer, $verifier, $scanner, $codec, $context, $payload, $scans, $rules, $roster, $closeAt): array {
        $ledger = new FilesystemAcceptanceLedger($root.'/'.$name.'/ledger');
        $store = new FilesystemWormStore($root.'/'.$name.'/worm');
        $pdf = $root.'/'.$name.'/worm/pdf/SERIAL-1.pdf';
        if ($input !== null) {
            $bytes = file_get_contents($input);
            (new AcceptFinalizedBallot($provider, $signer, $ledger, $store))->execute(
                new FinalizedBallot('SERIAL-1', $bytes, $payload, $scans, hash('sha256', $bytes)), 'test-request', '2025-05-12T08:00:00+08:00',
            );
        }
        $close = (new CloseElection($ledger, $store, $signer))->execute('DEMO', 'P1', $closeAt, $rules, $roster);

        return [new ReconcileScannedBallots($codec, $scanner, $ledger, $store, $verifier, $provider), $close, $pdf];
    };

    [$strict, $close, $pdf] = $run('genuine', $root.'/qr.pdf');
    $result = $strict->execute([$pdf, $pdf], $context, $close, $contests, $rules, $roster);
    expect($result['reconciled'])->toBeTrue()
        ->and($result['election_return']['tally'])->toBe(['C1' => 1])
        ->and(array_column($result['events'], 'classification'))->toBe(['verified', 'duplicate_exact']);
    expect(fn () => $strict->execute([$pdf], $context, $close, $contests, hash('sha256', 'different'), $roster))->toThrow(RuntimeException::class, 'frozen ledger');
    $conflict = $root.'/conflict.pdf';
    file_put_contents($conflict, file_get_contents($pdf)."\n% modified artifact\n");
    $result = $strict->execute([$pdf, $conflict], $context, $close, $contests, $rules, $roster);
    expect($result['reconciled'])->toBeFalse()->and($result['election_return'])->toBeNull()
        ->and($result['events'][1]['classification'])->toBe('conflicting');

    [$strict, $close, $blank] = $run('unreadable', $root.'/blank.pdf');
    $result = $strict->execute([$blank], $context, $close, $contests, $rules, $roster);
    expect($result['missing_serials'])->toBe(['SERIAL-1'])->and($result['election_return'])->toBeNull()
        ->and($result['events'][0]['classification'])->toBe('unreadable');

    [$strict, $close] = $run('unaccepted', null);
    $result = $strict->execute([$pdf], $context, $close, $contests, $rules, $roster);
    expect($result['election_return']['eligible_ballot_count'])->toBe(0)
        ->and($result['events'][0]['classification'])->toBe('unaccepted');
});
