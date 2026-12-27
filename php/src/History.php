<?php

declare(strict_types=1);

namespace Nirabal;

/**
 * Riwayat kiriman yang diindeks. Panggil add() setelah tiap kiriman dinilai.
 *
 * Di PHP-FPM objek ini hilang setelah permintaan selesai, jadi isi ulang dari basis data,
 * cukup dengan kiriman tujuh hari terakhir ditambah kiriman beridentitas sama.
 */
final class History implements \Countable
{
    public const ENOUGH = 5;
    private const HOUR = 3600;
    private const IP_WINDOW = 24 * self::HOUR;
    private const NAME_WINDOW = 7 * 24 * self::HOUR;
    private const BASELINE_HOURS = 7 * 24;
    private const MIN_BASELINE_HOURS = 3 * 24;
    private const SIMILAR = 0.5;
    private const RECENT = 2000;
    private const KEYS = ['email', 'phone', 'nib', 'npwp', 'device'];
    private const ISO = '/^([0-9]{4})-([0-9]{2})-([0-9]{2})(?:[T ]([0-9]{2}):([0-9]{2})'
        . '(?::([0-9]{2})(\.[0-9]{1,9})?)?(Z|[+-][0-9]{2}:?[0-9]{2})?)?$/D';

    private int $size = 0;
    /** @var array<string|int, int> */
    private array $names = [];
    /** @var list<array<string|int, true>> */
    private array $grams = [];
    /** @var list<list<float>> */
    private array $seen = [];
    /** @var array<string|int, list<int>> */
    private array $byGram = [];
    /** @var array<string, list<int>> */
    private array $byKey = [];
    /** @var array<string, array{list<float>, list<int>}> */
    private array $byIp = [];
    /** @var list<float> */
    private array $times = [];

    /** @param iterable<array<string, mixed>> $records */
    public function __construct(iterable $records = [])
    {
        foreach ($records as $record) {
            $this->add($record);
        }
    }

    public function count(): int
    {
        return $this->size;
    }

    /** @param array<string, mixed> $record */
    public function add(array $record): void
    {
        $this->size++;
        $name = self::company($record);
        $number = $this->names[$name] ?? null;
        if ($number === null) {
            $number = $this->names[$name] = count($this->grams);
            $this->grams[] = Bukti::distinctive($name);
            $this->seen[] = [];
            foreach ($this->grams[$number] as $gram => $_) {
                $this->byGram[$gram][] = $number;
            }
        }
        foreach (self::KEYS as $key) {
            $value = self::identity($record, $key);
            if ($value === '') {
                continue;
            }
            $owners = $this->byKey["$key\0$value"] ?? [];
            // Satu lebih banyak dari yang dibutuhkan, karena usaha sendiri tidak dihitung.
            if (count($owners) <= self::ENOUGH && !in_array($number, $owners, true)) {
                $this->byKey["$key\0$value"][] = $number;
            }
        }
        $time = self::parseTime($record['submitted_at'] ?? null);
        if ($time === null) {
            return;
        }
        self::insert($this->times, $time);
        self::insert($this->seen[$number], $time);
        $ip = self::network(Bukti::field($record, 'ip'));
        if ($ip !== '') {
            $this->byIp[$ip] ??= [[], []];
            $at = self::insert($this->byIp[$ip][0], $time);
            array_splice($this->byIp[$ip][1], $at, 0, [$number]);
        }
    }

    /**
     * Jumlah usaha lain yang memakai identitas yang sama, per field (paling banyak 5).
     *
     * @internal
     * @param array<string, mixed> $record
     * @return array<string, int>
     */
    public function shared(array $record): array
    {
        $me = $this->names[self::company($record)] ?? -1;
        $result = [];
        foreach (self::KEYS as $key) {
            $value = self::identity($record, $key);
            $owners = $value === '' ? [] : $this->byKey["$key\0$value"] ?? [];
            $others = count(array_diff($owners, [$me]));
            if ($others > 0) {
                $result[$key] = min($others, self::ENOUGH);
            }
        }

        return $result;
    }

    /**
     * Jumlah usaha terbaru lain yang namanya mirip (paling banyak 5).
     *
     * @internal
     * @param array<string, mixed> $record
     */
    public function similar(array $record): int
    {
        $name = self::company($record);
        $grams = Bukti::distinctive($name);
        $oldest = count($this->grams) - self::RECENT;
        $time = self::parseTime($record['submitted_at'] ?? null);
        $me = $this->names[$name] ?? -1;
        // Nama yang mirip pasti memuat salah satu dari beberapa potongan terlangka.
        $needed = count($grams) - (int) ceil(self::SIMILAR * count($grams)) + 1;
        $rarest = array_keys($grams);
        usort($rarest, fn ($a, $b): int => count($this->byGram[$a] ?? []) <=> count($this->byGram[$b] ?? [])
            ?: strcmp((string) $a, (string) $b));
        $checked = [];
        $found = 0;
        foreach (array_slice($rarest, 0, $needed) as $gram) {
            $numbers = $this->byGram[$gram] ?? [];
            for ($i = count($numbers) - 1; $i >= 0 && $numbers[$i] >= $oldest; $i--) {
                $number = $numbers[$i];
                if ($number === $me || isset($checked[$number])) {
                    continue;
                }
                $checked[$number] = true;
                if (
                    $this->active($number, $time)
                    && Bukti::similarity($grams, $this->grams[$number]) >= self::SIMILAR
                    && ++$found === self::ENOUGH
                ) {
                    return $found;
                }
            }
        }

        return $found;
    }

    /**
     * Jumlah usaha lain dari IP yang sama dalam 24 jam terakhir (paling banyak 5).
     *
     * @internal
     * @param array<string, mixed> $record
     */
    public function sameIp(array $record): int
    {
        $time = self::parseTime($record['submitted_at'] ?? null);
        $ip = self::network(Bukti::field($record, 'ip'));
        if ($time === null || !isset($this->byIp[$ip])) {
            return 0;
        }
        [$times, $numbers] = $this->byIp[$ip];
        $me = $this->names[self::company($record)] ?? -1;
        $others = [];
        for ($i = self::search($times, $time, true) - 1; $i >= 0; $i--) {
            if ($times[$i] < $time - self::IP_WINDOW || count($others) === self::ENOUGH) {
                break;
            }
            if ($numbers[$i] !== $me) {
                $others[$numbers[$i]] = true;
            }
        }

        return count($others);
    }

    /**
     * Jumlah kiriman satu jam terakhir dan keanehannya dalam bit.
     *
     * @internal
     * @param array<string, mixed> $record
     * @return array{int, float}
     */
    public function surge(array $record): array
    {
        $time = self::parseTime($record['submitted_at'] ?? null);
        if ($time === null || $this->times === []) {
            return [0, 0.0];
        }
        $hours = min(self::BASELINE_HOURS, (int) (($time - $this->times[0]) / self::HOUR) - 1);
        if ($hours < self::MIN_BASELINE_HOURS) {
            return [0, 0.0];
        }
        $past = [];
        $edge = self::search($this->times, $time);
        for ($h = 1; $h < $hours + 2; $h++) {
            $next = self::search($this->times, $time - $h * self::HOUR);
            $past[] = $edge - $next;
            $edge = $next;
        }
        $now = array_shift($past);
        $mean = max(array_sum($past) / count($past), 0.1);
        $variance = array_sum(array_map(static fn (int $c): float => ($c - $mean) ** 2, $past)) / count($past);

        return [$now, -log(max(self::tail($now, $mean, $variance), 1e-12), 2)];
    }

    /**
     * Baca ISO 8601, DateTimeInterface, atau detik epoch. Waktu tanpa zona dianggap UTC.
     *
     * @internal
     */
    public static function parseTime(mixed $value): ?float
    {
        if ($value instanceof \DateTimeInterface) {
            return (float) $value->format('U.u');
        }
        if (is_float($value)) {
            return is_finite($value) ? $value : null;
        }
        $text = Bukti::strip(is_scalar($value) || $value instanceof \Stringable ? (string) $value : '');
        if (preg_match('/^-?[0-9]{1,15}(?:\.[0-9]{1,9})?$/D', $text) === 1) {
            return (float) $text;
        }
        if (preg_match(self::ISO, $text, $match) !== 1) {
            return null;
        }
        [$year, $month, $day] = [(int) $match[1], (int) $match[2], (int) $match[3]];
        [$hour, $minute, $second] = [(int) ($match[4] ?? 0), (int) ($match[5] ?? 0), (int) ($match[6] ?? 0)];
        // checkdate() menolak tahun 0, seperti versi Python.
        if (!checkdate($month, $day, $year) || $hour > 23 || $minute > 59 || $second > 59) {
            return null;
        }
        $midnight = new \DateTimeImmutable("$match[1]-$match[2]-$match[3]T00:00:00+00:00");
        $seconds = $midnight->getTimestamp() + $hour * self::HOUR + $minute * 60 + $second
            + (float) ('0' . ($match[7] ?? ''));
        $zone = $match[8] ?? '';
        if ($zone !== '' && $zone !== 'Z') {
            $offset = (int) substr($zone, 1, 2) * self::HOUR + (int) substr($zone, -2) * 60;
            $seconds -= $zone[0] === '+' ? $offset : -$offset;
        }

        return (float) $seconds;
    }

    /**
     * Alamat IPv4 apa adanya; IPv6 per /64. Alamat jaringan dalam menjadi teks kosong.
     *
     * @internal
     */
    public static function network(string $value): string
    {
        $text = Bukti::strip($value);
        $packed = filter_var($text, FILTER_VALIDATE_IP) === false ? false : inet_pton($text);
        if ($packed === false) {
            return '';
        }
        if (str_starts_with($packed, "\0\0\0\0\0\0\0\0\0\0\xff\xff")) {
            $packed = substr($packed, 12);
        }
        [$a, $b] = [ord($packed[0]), ord($packed[1])];
        if (strlen($packed) === 4) {
            $internal = in_array($a, [0, 10, 127], true) || ($a === 100 && $b >= 64 && $b < 128)
                || ($a === 169 && $b === 254) || ($a === 172 && $b >= 16 && $b < 32) || ($a === 192 && $b === 168);

            return $internal ? '' : (string) inet_ntop($packed);
        }
        $prefix = substr($packed, 0, 8);
        if ($prefix === str_repeat("\0", 8) || ($a & 0xfe) === 0xfc || ($a === 0xfe && ($b & 0xc0) === 0x80)) {
            return '';
        }

        return bin2hex($prefix) . '/64';
    }

    /** @internal Keanehan $count kejadian jika rata-ratanya $mean, dalam bit. */
    public static function poissonBits(int $count, float $mean): float
    {
        $below = 0.0;
        $term = exp(-$mean);
        for ($k = 0; $k < $count; $k++) {
            $below += $term;
            $term *= $mean / ($k + 1);
        }

        return -log(max(1 - $below, 1e-12), 2);
    }

    /** Peluang mendapat paling sedikit $count pada sebaran binomial negatif. */
    private static function tail(int $count, float $mean, float $variance): float
    {
        $size = $mean * $mean / max($variance - $mean, $mean * 0.01);
        $keep = $size / ($size + $mean);
        $term = $keep ** $size;
        $below = 0.0;
        for ($k = 0; $k < $count; $k++) {
            $below += $term;
            $term *= ($k + $size) / ($k + 1) * (1 - $keep);
            if ($term < 1e-15 && $k > $mean) {
                break;
            }
        }

        return max(0.0, 1 - $below);
    }

    private function active(int $number, ?float $time): bool
    {
        $seen = $this->seen[$number];
        if ($time === null || $seen === []) {
            return true;
        }
        $last = self::search($seen, $time, true);

        return $last > 0 && $seen[$last - 1] >= $time - self::NAME_WINDOW;
    }

    /** @param array<string, mixed> $record */
    private static function company(array $record): string
    {
        $company = Bukti::field($record, 'company');

        return Bukti::cleanName($company === '' ? Bukti::field($record, 'merchant') : $company);
    }

    /** @param array<string, mixed> $record */
    private static function identity(array $record, string $key): string
    {
        $value = Bukti::field($record, $key);

        return match ($key) {
            'email' => Bukti::canonicalEmail($value),
            'phone' => Bukti::nationalPhone($value),
            'device' => Bukti::strip($value),
            default => Bukti::digits($value),
        };
    }

    /**
     * Posisi pertama yang nilainya >= $target (atau > $target jika $after).
     *
     * @param list<float> $list
     */
    private static function search(array $list, float $target, bool $after = false): int
    {
        $low = 0;
        $high = count($list);
        while ($low < $high) {
            $middle = intdiv($low + $high, 2);
            if ($list[$middle] < $target || ($after && $list[$middle] === $target)) {
                $low = $middle + 1;
            } else {
                $high = $middle;
            }
        }

        return $low;
    }

    /** @param list<float> $list */
    private static function insert(array &$list, float $value): int
    {
        $at = self::search($list, $value, true);
        if ($at === count($list)) {
            $list[] = $value;
        } else {
            array_splice($list, $at, 0, [$value]);
        }

        return $at;
    }
}
