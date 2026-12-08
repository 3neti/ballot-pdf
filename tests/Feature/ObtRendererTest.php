<?php

use LBHurtado\BallotPdf\Domain\Obt\ObtDefinition;
use LBHurtado\BallotPdf\Domain\Obt\BallotDesignTemplate;
use LBHurtado\BallotPdf\Infrastructure\Pdf\NodeObtRenderer;

it('renders deterministic OBT bytes and a hashable field mapping through the PHP port', function () {
    $definition = new ObtDefinition('DEMO', 'STYLE-DEMO', 'Synthetic precinct-independent OBT', [
        ['contest_id' => 'SEN-PH', 'title' => 'Senator', 'maximum_selections' => 1, 'candidates' => [['code' => 'S1', 'name' => 'Sample Candidate']]],
    ]);
    $renderer = new NodeObtRenderer;
    $first = $renderer->render($definition);
    $second = $renderer->render($definition);
    expect($first->pdfHash())->toBe($second->pdfHash())->toHaveLength(64);
    expect($first->mappingHash())->toBe($second->mappingHash())->toHaveLength(64);
    expect($first->mapping['fields'][0]['candidate_code'])->toBe('S1');
});

it('rejects invalid resolved OBT content before invoking a renderer', function () {
    expect(fn () => new ObtDefinition('E', 'S', 'Synthetic', []))->toThrow(InvalidArgumentException::class);
    expect(fn () => new ObtDefinition('E', 'S', 'Synthetic', [
        ['contest_id' => 'C', 'title' => 'Office', 'maximum_selections' => 2, 'candidates' => [['code' => 'A', 'name' => 'A']]],
    ]))->toThrow(InvalidArgumentException::class);
});

it('reports renderer startup failures instead of returning fabricated PDF bytes', function () {
    $definition = new ObtDefinition('E', 'S', 'Synthetic', [
        ['contest_id' => 'C', 'title' => 'Office', 'maximum_selections' => 1, 'candidates' => [['code' => 'A', 'name' => 'A']]],
    ]);
    expect(fn () => (new NodeObtRenderer(script: '/no-such-obt-script.mjs'))->render($definition))->toThrow(RuntimeException::class, 'renderer failed');
});

it('binds the same canonical BDT identity in PHP and the rendered mapping', function () {
    $design = BallotDesignTemplate::santaTeresita();
    $definition = new ObtDefinition('E', 'S', 'Santa Teresita demonstration', [
        ['contest_id' => 'C', 'title' => 'Office', 'maximum_selections' => 1, 'candidates' => [['code' => 'A', 'name' => 'Sample Candidate']]],
    ], design: $design, electionTitle: 'Synthetic Election');
    $result = (new NodeObtRenderer)->render($definition);
    expect($result->mapping['bdt'])->toBe($design->identity());
    expect($result->mapping['reserved_regions'])->toHaveCount(3);
    expect($definition->toArray()['election_title'])->toBe('Synthetic Election');
    expect(BallotDesignTemplate::fromArray($design->toArray())->hash())->toBe($design->hash());
    $changed = $design->toArray();
    $changed['candidate']['font_size'] = 99;
    expect(fn () => BallotDesignTemplate::fromArray($changed))->toThrow(InvalidArgumentException::class);
});
