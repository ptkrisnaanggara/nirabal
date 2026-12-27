<?php

declare(strict_types=1);

namespace Nirabal;

/** Penilai data pendaftaran. Tanpa pelatihan pun sudah bisa dipakai. */
final class Scorer implements \JsonSerializable
{
    private const PRIOR_BITS = -6.0;
    private const SHARED_IP = 0.5;
    private const JUNK_SHARE = 0.3;
    private const SLOTS = 65_536;
    private const SMOOTHING = 0.1;
    private const MAX_LEARNED = 15.0;
    private const OVERLAP = 3;
    private const LINKS = [
        'email' => 'email', 'phone' => 'nomor HP', 'nib' => 'NIB', 'npwp' => 'NPWP', 'device' => 'perangkat',
    ];

    /** @var array{array<int, int>, array<int, int>} asli, spam */
    private array $counts = [[], []];
    /** @var array{int, int} */
    private array $totals = [0, 0];
    /** @var list<float> */
    private array $calibration = [];

    /**
     * @param array<string, mixed> $record
     * @param History|iterable<array<string, mixed>> $history
     */
    public function score(array $record, iterable|History $history = []): Result
    {
        [$total, $evidence] = $this->bits($record, self::index($history));
        $score = (int) floor(100 / (1 + 2 ** -self::clip($total + self::PRIOR_BITS, -50, 50)) + 0.5);
        $pValue = null;
        $level = $score >= 90 ? 'tinggi' : ($score >= 30 ? 'sedang' : 'rendah');
        if ($this->calibration !== []) {
            $above = count(array_filter($this->calibration, static fn (float $x): bool => $x >= $total));
            $pValue = (1 + $above) / (1 + count($this->calibration));
            $level = $pValue <= 0.01 ? 'tinggi' : ($pValue <= 0.05 ? 'sedang' : 'rendah');
        }
        usort($evidence, static fn (Evidence $a, Evidence $b): int => abs($b->bits) <=> abs($a->bits));

        return new Result($score, $level, $pValue === null ? null : (float) $pValue, $evidence);
    }

    /**
     * Catat satu keputusan reviewer. Panggil calibrate() lagi sesudahnya.
     *
     * @param array<string, mixed> $record
     */
    public function learn(array $record, bool $spam): void
    {
        $side = (int) $spam;
        foreach (self::pieces($record) as $slot) {
            $this->counts[$side][$slot] = ($this->counts[$side][$slot] ?? 0) + 1;
            $this->totals[$side]++;
        }
        $this->calibration = [];
    }

    /**
     * Atur batas dari merchant asli yang TIDAK dipakai di learn().
     *
     * @param iterable<array<string, mixed>> $accepted
     * @param History|iterable<array<string, mixed>> $history
     */
    public function calibrate(iterable $accepted, iterable|History $history = []): void
    {
        $index = self::index($history);
        $values = [];
        foreach ($accepted as $record) {
            $values[] = $this->bits($record, $index)[0];
        }
        sort($values);
        $this->calibration = $values;
    }

    /** Modelnya bisa dibaca versi Python, JavaScript, dan Go. */
    public function toJson(): string
    {
        return json_encode($this, JSON_THROW_ON_ERROR | JSON_PRESERVE_ZERO_FRACTION);
    }

    public static function fromJson(string $json): self
    {
        $state = json_decode($json, true, 16, JSON_THROW_ON_ERROR);
        $scorer = new self();
        $scorer->counts = [$state['asli'], $state['spam']];
        $scorer->totals = [array_sum($state['asli']), array_sum($state['spam'])];
        $scorer->calibration = array_map('floatval', $state['calibration']);
        sort($scorer->calibration);

        return $scorer;
    }

    /** @return array<string, mixed> */
    public function jsonSerialize(): array
    {
        return [
            'asli' => (object) $this->counts[0],
            'spam' => (object) $this->counts[1],
            'calibration' => $this->calibration,
        ];
    }

    /**
     * @param array<string, mixed> $record
     * @return array{float, list<Evidence>}
     */
    private function bits(array $record, History $history): array
    {
        $evidence = self::gather($record, $history);
        $learned = $this->learned($record);
        if (abs($learned) >= 0.1) {
            $kind = $learned > 0 ? 'spam' : 'asli';
            $evidence[] = new Evidence('belajar', $learned, "mirip data yang ditandai $kind");
        }
        $total = 0.0;
        foreach ($evidence as $e) {
            $total += $e->bits;
        }

        return [floor($total * 1e9 + 0.5) / 1e9, $evidence];
    }

    /** @param array<string, mixed> $record */
    private function learned(array $record): float
    {
        [$good, $bad] = $this->totals;
        if ($good === 0 || $bad === 0) {
            return 0.0;
        }
        $perGood = $good + self::SMOOTHING * self::SLOTS;
        $perBad = $bad + self::SMOOTHING * self::SLOTS;
        $ratio = 0.0;
        foreach (self::pieces($record) as $slot) {
            $g = ($this->counts[0][$slot] ?? 0) + self::SMOOTHING;
            $b = ($this->counts[1][$slot] ?? 0) + self::SMOOTHING;
            $ratio += log($b * $perGood / ($g * $perBad), 2);
        }

        return self::clip($ratio / self::OVERLAP, -self::MAX_LEARNED, self::MAX_LEARNED);
    }

    /**
     * @param array<string, mixed> $record
     * @return list<Evidence>
     */
    private static function gather(array $record, History $history): array
    {
        $found = [];
        $add = static function (string $kind, float $bits, string $text) use (&$found): void {
            $found[] = new Evidence($kind, $bits, $text);
        };

        $nib = Bukti::digits(Bukti::field($record, 'nib'));
        $npwp = Bukti::digits(Bukti::field($record, 'npwp'));
        $body = str_ends_with($npwp, '000') ? substr($npwp, 0, -3) : $npwp;
        foreach (
            [['nib', $nib, ltrim($nib, '0'), [13]], ['npwp', $npwp, ltrim($body, '0'), [15, 16]]]
            as [$kind, $raw, $number, $widths]
        ) {
            if ($raw === '') {
                continue;
            }
            if (!in_array(strlen($raw), $widths, true)) {
                $add($kind, 4.0, strlen($raw) . ' digit, seharusnya ' . implode(' atau ', $widths));
            } elseif (strlen($number) < 4) {
                $add($kind, 20.0, 'hampir semuanya nol');
            } elseif (($bits = Bukti::digitBits($number)) > 3) {
                $add($kind, min($bits, 20.0), 'angkanya berpola, bukan acak');
            }
        }
        $bits = Bukti::digitBits(substr(Bukti::nationalPhone(Bukti::field($record, 'phone')), 3));
        if ($bits > 5) {
            $add('phone', self::clip($bits / 4, 0, 4), 'nomor HP berpola');
        }

        $name = self::name($record);
        if ($name !== '') {
            $ratio = 2 ** self::clip(Bukti::nameBits($name), -50, 12);
            $bits = log(self::JUNK_SHARE * $ratio + 1 - self::JUNK_SHARE, 2);
            $add('nama', $bits, $bits > 0 ? 'nama mirip ketikan asal' : 'nama wajar');
            if (($bits = Bukti::wordBits($name)) > 0) {
                $add('kata', $bits, 'nama memakai kata uji coba');
            }
        }

        [$local, $domain] = Bukti::splitEmail(Bukti::field($record, 'email'));
        $parts = explode('.', $local);
        if ($domain === 'gmail.com' && count($parts) >= 3) {
            $lengths = array_map(static fn (string $x): int => count(self::characters($x)), $parts);
            if (min($lengths) <= 2) {
                $add('email', 2.0, 'titik Gmail tidak wajar');
            }
        }
        $free = in_array($domain, Bukti::data('free_domains'), true);
        if ($domain !== '' && explode('.', $domain)[0] === $local && !$free) {
            $add('email', 3.0, 'nama email sama dengan domainnya');
        }

        foreach ($history->shared($record) as $key => $n) {
            $text = self::LINKS[$key] . ' juga dipakai ' . self::countText($n) . ' usaha lain';
            $add('tautan', min(4.0 + 2 * $n, 12.0), $text);
        }
        if (($n = $history->similar($record)) >= 2) {
            $add('tautan', 2.0 * $n, 'namanya mirip ' . self::countText($n) . ' kiriman lain');
        }

        if (isset($record['user_agent'])) {
            $agent = Bukti::lower(Bukti::strip(Bukti::field($record, 'user_agent')));
            $scripts = array_filter(
                Bukti::data('script_agents'),
                static fn (string $tool): bool => str_contains($agent, $tool),
            );
            if ($agent === '') {
                $add('agen', 3.0, 'user agent kosong');
            } elseif ($scripts !== []) {
                $add('agen', 5.0, 'dikirim skrip, bukan browser biasa');
            }
        }
        if (($n = $history->sameIp($record)) > 0) {
            $bits = min(History::poissonBits($n, self::SHARED_IP), 10.0);
            $add('ip', $bits, self::countText($n) . ' usaha lain dari IP yang sama dalam 24 jam');
        }
        [$now, $bits] = $history->surge($record);
        if ($bits > 7) {
            $add('lonjakan', 3.0, "$now kiriman dalam satu jam, jauh di atas biasanya");
        }

        return $found;
    }

    /**
     * Potongan 2-4 huruf dari nama dan email, di-hash supaya teks aslinya tidak disimpan.
     *
     * @param array<string, mixed> $record
     * @return list<int>
     */
    private static function pieces(array $record): array
    {
        [$local, $domain] = Bukti::splitEmail(Bukti::canonicalEmail(Bukti::field($record, 'email')));
        $words = [];
        foreach (explode(' ', Bukti::cleanName(self::name($record))) as $word) {
            $words[] = ['n', $word];
        }
        $words[] = ['e', $local];
        $slots = [];
        foreach ($words as [$kind, $word]) {
            if ($word === '') {
                continue;
            }
            $characters = self::characters(" $word ");
            foreach ([2, 3, 4] as $n) {
                for ($i = 0; $i + $n <= count($characters); $i++) {
                    $slots[] = crc32("$kind:" . implode('', array_slice($characters, $i, $n))) % self::SLOTS;
                }
            }
        }
        if ($domain !== '' && !in_array($domain, Bukti::data('free_domains'), true)) {
            $slots[] = crc32("d:$domain") % self::SLOTS;
        }

        return $slots;
    }

    /** @param array<string, mixed> $record */
    private static function name(array $record): string
    {
        $merchant = Bukti::field($record, 'merchant');
        $company = Bukti::field($record, 'company');
        if ($merchant !== '' && str_contains(Bukti::cleanName($company), Bukti::cleanName($merchant))) {
            return $merchant;
        }

        return Bukti::strip("$merchant $company");
    }

    /** @return list<string> */
    private static function characters(string $text): array
    {
        $characters = preg_split('//u', $text, -1, PREG_SPLIT_NO_EMPTY);
        if ($characters === false) { // bukan UTF-8 yang sah
            return $text === '' ? [] : str_split($text);
        }

        return $characters;
    }

    /** @param History|iterable<array<string, mixed>> $history */
    private static function index(iterable|History $history): History
    {
        return $history instanceof History ? $history : new History($history);
    }

    private static function countText(int $n): string
    {
        return $n >= History::ENOUGH ? "$n atau lebih" : (string) $n;
    }

    private static function clip(float $value, float $low, float $high): float
    {
        return max($low, min($high, $value));
    }
}
