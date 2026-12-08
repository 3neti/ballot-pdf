<?php

namespace LBHurtado\BallotPdf\Domain\Obt;

final readonly class ObtDefinition
{
    /** @param list<array{contest_id: string, title: string, maximum_selections: int, candidates: list<array{code: string, name: string}>}> $contests */
    public function __construct(public string $electionId, public string $styleId, public string $label, public array $contests, public bool $demonstration = true, public ?BallotDesignTemplate $design = null, public ?string $electionTitle = null)
    {
        if (trim($electionId) === '' || trim($styleId) === '' || trim($label) === '' || $contests === []) {
            throw new \InvalidArgumentException('OBT identity and resolved content are required.');
        }
        $ids = [];
        foreach ($contests as $contest) {
            if (isset($ids[$contest['contest_id']]) || trim($contest['contest_id']) === '' || trim($contest['title']) === '') {
                throw new \InvalidArgumentException('OBT contests require unique IDs and titles.');
            }
            $ids[$contest['contest_id']] = true;
            $codes = [];
            foreach ($contest['candidates'] as $candidate) {
                if (trim($candidate['code']) === '' || trim($candidate['name']) === '' || isset($codes[$candidate['code']])) {
                    throw new \InvalidArgumentException('OBT candidate codes/names must be present and unique per contest.');
                }
                $codes[$candidate['code']] = true;
            }
            if (! is_int($contest['maximum_selections']) || $contest['maximum_selections'] < 1 || $contest['maximum_selections'] > count($codes)) {
                throw new \InvalidArgumentException('Invalid OBT selection limit.');
            }
        }
    }

    public function toArray(): array
    {
        $data = ['profile' => 'obt-acroform-a4.v1', 'election_id' => $this->electionId, 'ballot_style_id' => $this->styleId, 'label' => $this->label, 'demonstration' => $this->demonstration, 'contests' => $this->contests];
        if ($this->design !== null) {
            $data['bdt'] = $this->design->toArray();
            $data['election_title'] = $this->electionTitle ?? $this->electionId;
        }

        return $data;
    }
}
