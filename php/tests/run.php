<?php

declare(strict_types=1);

// Tes tanpa PHPUnit: php php/tests/run.php
foreach (['Evidence', 'Result', 'Bukti', 'History', 'Scorer'] as $class) {
    require __DIR__ . "/../src/$class.php";
}

use Nirabal\Evidence;
use Nirabal\History;
use Nirabal\Result;
use Nirabal\Scorer;

set_error_handler(static function (int $level, string $message, string $file, int $line): never {
    throw new ErrorException($message, 0, $level, $file, $line);
});

$checks = $failed = 0;
function same(mixed $actual, mixed $expected, string $where): void
{
    global $checks, $failed;
    $checks++;
    if ($actual !== $expected && ++$failed <= 10) {
        echo "GAGAL $where\n  dapat ", json_encode($actual), "\n  harus ", json_encode($expected), "\n";
    }
}

function check(Result $actual, array $item): void
{
    $where = json_encode($item['record'], JSON_UNESCAPED_UNICODE);
    same([$actual->score, $actual->level], [$item['score'], $item['level']], $where);
    same($actual->pValue, $item['p_value'] === null ? null : (float) $item['p_value'], $where);
    $names = array_map(static fn (Evidence $e): array => [$e->kind, $e->text], $actual->evidence);
    same($names, array_map(static fn (array $e): array => [$e[0], $e[2]], $item['evidence']), $where);
    foreach ($actual->evidence as $i => $e) {
        same(abs($e->bits - ($item['evidence'][$i][1] ?? INF)) < 1e-8, true, "$where bit $e->kind");
    }
}

$cases = json_decode(file_get_contents(__DIR__ . '/../../spec/cases.json'), true, 32, JSON_THROW_ON_ERROR);
foreach ($cases['times'] as [$value, $expected]) {
    same(History::parseTime($value), $expected === null ? null : (float) $expected, "waktu $value");
}
foreach ($cases['addresses'] as [$value, $expected]) {
    same(History::network($value), $expected, "alamat $value");
}
same(History::parseTime(new DateTimeImmutable('2026-12-27 22:02:36+07:00')), 1798383756.0, 'DateTime');

$scorer = new Scorer();
foreach ($cases['single'] as $item) {
    check($scorer->score($item['record']), $item);
}
$history = new History();
foreach ($cases['stream'] as $item) {
    check($scorer->score($item['record'], $history), $item);
    $history->add($item['record']);
}
same(count($history), count($cases['stream']), 'ukuran riwayat');

['learned' => $learned, 'accepted' => $accepted, 'model' => $model, 'probes' => $probes] = $cases['trained'];
foreach ($learned as [$record, $spam]) {
    $scorer->learn($record, $spam);
}
$scorer->calibrate($accepted, $accepted);
$state = json_decode($scorer->toJson(), true);
foreach (['asli', 'spam'] as $side) {
    ksort($state[$side]);
    ksort($model[$side]);
    same($state[$side], $model[$side], "model $side");
}
$loaded = Scorer::fromJson(json_encode($cases['trained']['model']));
$history = new History($accepted);
foreach ($probes as $item) {
    check($scorer->score($item['record'], $history), $item);
    check($loaded->score($item['record'], $history), $item);
}
same((new Scorer())->toJson(), '{"asli":{},"spam":{},"calibration":[]}', 'model kosong');

$fields = ['company', 'nib', 'npwp', 'email', 'phone', 'ip', 'submitted_at'];
$start = microtime(true);
foreach (['a1. @', "\xff\xfe@."] as $unit) {
    $record = array_fill_keys($fields, str_repeat($unit, 20_000));
    (new Scorer())->learn($record, true);
    (new Scorer())->score($record, [$record]);
}
same(microtime(true) - $start < 5, true, 'input panjang');

echo $failed ? "$failed dari $checks gagal\n" : "$checks pemeriksaan lolos di PHP " . PHP_VERSION . "\n";
exit($failed ? 1 : 0);
