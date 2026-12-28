<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Casts\Attribute;
use Illuminate\Database\Eloquent\Model;

class MerchantApplication extends Model
{
    // Status dan skor sengaja tidak ada di sini, supaya tidak bisa diisi lewat formulir.
    protected $fillable = [
        'merchant', 'company', 'nib', 'npwp', 'email', 'phone', 'ip', 'user_agent', 'device',
    ];

    protected $casts = ['spam_evidence' => 'array'];

    protected static function booted(): void
    {
        static::saving(function (self $application) {
            $application->email_key = self::emailKey($application->email);
            $application->phone_key = self::phoneKey($application->phone);
        });
    }

    protected function nib(): Attribute
    {
        return Attribute::set(self::digits(...));
    }

    protected function npwp(): Attribute
    {
        return Attribute::set(self::digits(...));
    }

    private static function digits(?string $value): ?string
    {
        return preg_replace('/[^0-9]/', '', $value ?? '') ?: null;
    }

    private static function emailKey(?string $email): ?string
    {
        [$local, $domain] = explode('@', strtolower(trim($email ?? '')), 2) + ['', ''];
        if (in_array($domain, ['gmail.com', 'googlemail.com'], true)) {
            $local = str_replace('.', '', explode('+', $local)[0]);
            $domain = 'gmail.com';
        }

        return $domain === '' ? null : "$local@$domain";
    }

    private static function phoneKey(?string $phone): ?string
    {
        return preg_replace('/^(0|62)+/', '', self::digits($phone) ?? '') ?: null;
    }
}
