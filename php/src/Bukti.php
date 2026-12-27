<?php

declare(strict_types=1);

namespace Nirabal;

/**
 * Bukti statistik dari isi satu data, dalam bit. Penjelasan metodenya ada di README.
 * Acuannya versi Python (nirabal/bukti.py); hasilnya harus sama.
 *
 * @internal
 */
final class Bukti
{
    private const PREDICTORS = [
        [1, 0], [1, 1], [1, -1], [2, 0], [2, 1], [3, 0], [3, 1], [3, -1], [4, 0], [4, 1], [5, 0],
    ];
    private const HIT = 0.91;
    private const SWITCH = 0.05;
    private const ZERO_RUN = 0.3;
    private const ORDER = 5;
    private const ALPHABET = 38;
    private const ROWS = ['qwertyuiop', 'asdfghjkl', 'zxcvbnm'];

    /** @var array<string, mixed>|null */
    private static ?array $data = null;
    /** @var array<string, array{int, int}> */
    private static array $totals = [];
    /** @var array<string, string> */
    private static array $neighbours = [];

    /** @return array<mixed> */
    public static function data(string $key): array
    {
        self::$data ??= require __DIR__ . '/data.php';

        return self::$data[$key];
    }

    /** Huruf kecil untuk A-Z saja, supaya hasilnya sama di semua bahasa pemrograman. */
    public static function lower(string $text): string
    {
        return strtr($text, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz');
    }

    public static function strip(string $text): string
    {
        return trim($text, " \t\r\n");
    }

    public static function digits(string $text): string
    {
        return (string) preg_replace('/[^0-9]/', '', $text);
    }

    public static function nationalPhone(string $text): string
    {
        $number = self::digits($text);
        for ($i = 0, $n = strlen($number); $i < $n;) {
            if ($number[$i] === '0') {
                $i++;
            } elseif (substr($number, $i, 2) === '62') {
                $i += 2;
            } else {
                break;
            }
        }

        return substr($number, $i);
    }

    /** @param array<string, mixed> $record */
    public static function field(array $record, string $name): string
    {
        $value = $record[$name] ?? '';

        return is_scalar($value) || $value instanceof \Stringable ? (string) $value : '';
    }

    public static function cleanName(string $text): string
    {
        preg_match_all('/[a-z0-9]+/', self::lower($text), $match);

        return implode(' ', array_diff($match[0], self::data('legal_words')));
    }

    /** @return array{string, string} email dipisahkan di tanda @ pertama */
    public static function splitEmail(string $email): array
    {
        $parts = explode('@', self::lower(self::strip($email)), 2);

        return [$parts[0], $parts[1] ?? ''];
    }

    /** Samakan alias Gmail, yang mengabaikan titik dan teks setelah tanda +. */
    public static function canonicalEmail(string $email): string
    {
        [$local, $domain] = self::splitEmail($email);
        if ($domain === 'gmail.com' || $domain === 'googlemail.com') {
            $local = str_replace('.', '', explode('+', $local)[0]);
            $domain = 'gmail.com';
        }

        return $domain === '' ? '' : "$local@$domain";
    }

    /** Penghematan bit jika angka ditulis sebagai pola, bukan digit acak. */
    public static function digitBits(string $number): float
    {
        $length = strlen($number);
        if ($length < 4) {
            return 0.0;
        }
        $size = count(self::PREDICTORS);
        $share = array_fill(0, $size, 1 / $size);
        $bits = $zeros = 0.0;
        for ($i = 1; $i < $length; $i++) {
            $digit = (int) $number[$i];
            $total = 0.0;
            $chance = [];
            foreach (self::PREDICTORS as $k => [$lag, $step]) {
                $chance[$k] = match (true) {
                    $i < $lag => 0.1,
                    ((int) $number[$i - $lag] + $step + 10) % 10 === $digit => self::HIT,
                    default => 0.01,
                };
                $total += $share[$k] * $chance[$k];
            }
            $bits += log($total, 2) + log(10, 2);
            if ($number[$i - 1] === '0') {
                $zeros += log(($digit === 0 ? self::ZERO_RUN : (1 - self::ZERO_RUN) / 9) * 10, 2);
            }
            foreach ($share as $k => $s) {
                $share[$k] = (1 - self::SWITCH) * $s * $chance[$k] / $total + self::SWITCH / $size;
            }
        }

        return $bits - max($zeros, 0.0);
    }

    /** Rasio kemungkinan "ketikan asal" terhadap "nama usaha atau orang Indonesia". */
    public static function nameBits(string $name): float
    {
        $text = '^' . self::cleanName($name) . '$';
        $bits = 0.0;
        for ($i = 1, $n = strlen($text); $i < $n; $i++) {
            $from = max(0, $i - 4);
            $p = self::languageProbability(substr($text, $from, $i - $from), $text[$i]);
            $bits += log(self::junkProbability($text[$i - 1], $text[$i]) / $p, 2);
        }

        return $bits;
    }

    public static function wordBits(string $name): float
    {
        preg_match_all('/[a-z]+/', self::lower($name), $match);

        return match (true) {
            array_intersect($match[0], self::data('strong_words')) !== [] => 7.0,
            array_intersect($match[0], self::data('test_words')) !== [] => 3.0,
            default => 0.0,
        };
    }

    /**
     * Potongan 3 huruf dari kata yang khas. $name sudah melewati cleanName().
     *
     * @return array<string|int, true>
     */
    public static function distinctive(string $name): array
    {
        $words = array_diff(explode(' ', $name), self::data('common_words'), ['']);
        $grams = [];
        if ($words !== []) {
            $text = '  ' . implode(' ', $words) . ' ';
            for ($i = 0, $n = strlen($text) - 2; $i < $n; $i++) {
                $grams[substr($text, $i, 3)] = true;
            }
        }

        return $grams;
    }

    /**
     * @param array<string|int, true> $a
     * @param array<string|int, true> $b
     */
    public static function similarity(array $a, array $b): float
    {
        if ($a === [] || $b === []) {
            return 0.0;
        }
        $both = count(array_intersect_key($a, $b));

        return $both / (count($a) + count($b) - $both);
    }

    /** Peluang satu huruf menurut model nama Indonesia (Witten-Bell). */
    private static function languageProbability(string $history, string $char): float
    {
        $language = self::data('language');
        $length = strlen($history);
        $p = 1 / self::ALPHABET;
        for ($n = 0; $n < min(self::ORDER, $length + 1); $n++) {
            $context = substr($history, $length - $n);
            if (!isset($language[$context])) {
                break;
            }
            [$total, $kinds] = self::$totals[$context]
                ??= [array_sum($language[$context]), count($language[$context])];
            $p = (($language[$context][$char] ?? 0) + $kinds * $p) / ($total + $kinds);
        }

        return $p;
    }

    /** Model ketikan asal: huruf acak, tombol yang berdekatan, atau pengulangan. */
    private static function junkProbability(string $previous, string $char): float
    {
        $near = self::$neighbours[$previous] ??= self::neighbours($previous);
        $p = 0.45 / 38;
        $p += 0.45 * ($near === '' ? 1 / 38 : (int) str_contains($near, $char) / strlen($near));

        return $p + 0.10 * (int) ($char === $previous);
    }

    private static function neighbours(string $char): string
    {
        foreach (self::ROWS as $r => $row) {
            $i = strpos($row, $char);
            if ($i !== false) {
                $from = max(0, $i - 1);
                $near = '';
                foreach ([$r, $r - 1, $r + 1] as $other) {
                    $near .= substr(self::ROWS[$other] ?? '', $from, $i + 2 - $from);
                }

                return $near;
            }
        }

        return '';
    }
}
