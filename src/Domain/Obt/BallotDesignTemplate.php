<?php

namespace LBHurtado\BallotPdf\Domain\Obt;

use LBHurtado\BallotPdf\Support\CanonicalJson;

/** A version-pinned prototype design, not an election-content authority. */
final readonly class BallotDesignTemplate
{
    private function __construct(private array $definition) {}

    public static function santaTeresita(): self
    {
        $path = dirname(__DIR__, 3).'/renderer/designs/santa-teresita/1.0.0.json';

        return new self(json_decode(file_get_contents($path), true, 512, JSON_THROW_ON_ERROR));
    }

    public static function fromArray(array $definition): self
    {
        $known = self::santaTeresita();
        $expected = $known->toArray();
        $version = $definition['version'] ?? null;
        $color = $definition['contest']['background'] ?? null;
        if (is_string($version) && preg_match('/\A1\.0\.[1-9][0-9]{0,8}\z/', $version)
            && is_string($color) && array_key_exists($color, self::palette())) {
            $expected['version'] = $version;
            $expected['contest']['background'] = $color;
        }
        if (CanonicalJson::encode($definition) !== CanonicalJson::encode($expected)) {
            throw new \InvalidArgumentException('Unknown or altered BDT version. Register a new reviewed design version.');
        }

        return new self($expected);
    }

    public static function palette(): array
    {
        return json_decode(file_get_contents(dirname(__DIR__, 3).'/renderer/designs/contest-heading-palette.json'), true, 512, JSON_THROW_ON_ERROR);
    }

    public function toArray(): array
    {
        return $this->definition;
    }

    public function hash(): string
    {
        return hash('sha256', CanonicalJson::encode($this->definition));
    }

    public function identity(): array
    {
        return ['id' => $this->definition['id'], 'version' => $this->definition['version'], 'sha256' => $this->hash()];
    }
}
