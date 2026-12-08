<?php

namespace LBHurtado\BallotPdf\Infrastructure\Pdf;

use LBHurtado\BallotPdf\Contracts\ObtRenderer;
use LBHurtado\BallotPdf\Domain\Obt\ObtDefinition;
use LBHurtado\BallotPdf\Domain\Obt\RenderedObt;
use LBHurtado\BallotPdf\Support\CanonicalJson;

final readonly class NodeObtRenderer implements ObtRenderer
{
    public function __construct(private string $node = 'node', private ?string $script = null) {}

    public function render(ObtDefinition $definition): RenderedObt
    {
        $root = sys_get_temp_dir().'/obt-render-'.bin2hex(random_bytes(12));
        if (! mkdir($root, 0700)) {
            throw new \RuntimeException('Cannot create private renderer workspace.');
        }
        try {
            file_put_contents($root.'/input.json', CanonicalJson::encode($definition->toArray()));
            $script = $this->script ?? dirname(__DIR__, 3).'/renderer/render-obt.mjs';
            $process = proc_open([$this->node, $script, $root.'/input.json', $root], [
                0 => ['file', '/dev/null', 'r'],
                1 => ['file', $root.'/stdout', 'w'],
                2 => ['file', $root.'/stderr', 'w'],
            ], $pipes);
            if (! is_resource($process) || proc_close($process) !== 0) {
                throw new \RuntimeException('OBT renderer failed: '.substr((string) @file_get_contents($root.'/stderr'), 0, 2000));
            }

            return new RenderedObt(file_get_contents($root.'/obt.pdf'), json_decode(file_get_contents($root.'/mapping.json'), true, 512, JSON_THROW_ON_ERROR));
        } finally {
            foreach (glob($root.'/*') ?: [] as $file) {
                unlink($file);
            }
            rmdir($root);
        }
    }
}
