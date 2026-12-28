<?php

namespace App\Http\Controllers;

use App\Jobs\ScoreMerchantApplication;
use App\Models\MerchantApplication;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Str;

class MerchantApplicationController extends Controller
{
    public function store(Request $request): JsonResponse
    {
        $data = $request->validate([
            'merchant' => ['nullable', 'string', 'max:255'],
            'company' => ['required', 'string', 'max:255'],
            'nib' => ['nullable', 'string', 'max:50'],
            'npwp' => ['nullable', 'string', 'max:50'],
            'email' => ['required', 'email', 'max:255'],
            'phone' => ['nullable', 'string', 'max:50'],
        ]);
        $cookie = $request->cookie('device');
        $device = Str::isUuid($cookie) ? $cookie : (string) Str::uuid();

        $application = MerchantApplication::create([
            ...$data,
            'ip' => $request->ip(),
            // Tanpa header dicatat sebagai teks kosong, karena itu ciri kiriman skrip.
            'user_agent' => mb_substr(mb_scrub($request->userAgent() ?? ''), 0, 500),
            'device' => $device,
        ]);
        ScoreMerchantApplication::dispatch($application);

        // Skornya tidak ikut dikirim, supaya pelaku spam tidak bisa mencoba-coba.
        return response()->json(['id' => $application->id], 201)->cookie('device', $device, 60 * 24 * 365);
    }
}
