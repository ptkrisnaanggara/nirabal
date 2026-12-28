<?php

namespace Tests\Feature;

use App\Http\Controllers\MerchantApplicationController;
use App\Models\MerchantApplication;
use App\Services\SpamScorer;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Illuminate\Support\Facades\File;
use Illuminate\Support\Facades\Route;
use Tests\TestCase;

class NirabalTest extends TestCase
{
    use RefreshDatabase;

    protected function setUp(): void
    {
        parent::setUp();
        // Model dari pemakaian lokal tidak ikut terbaca atau tertimpa.
        $this->app->useStoragePath($storage = sys_get_temp_dir().'/nirabal-'.uniqid());
        $this->beforeApplicationDestroyed(fn () => File::deleteDirectory($storage));
        Route::middleware('web')->post('/uji-pengajuan', [MerchantApplicationController::class, 'store']);
    }

    private function submit(array $data, array $headers = ['User-Agent' => 'Mozilla/5.0']): MerchantApplication
    {
        $response = $this->postJson('/uji-pengajuan', $data, $headers)->assertCreated()->assertCookie('device');
        $this->assertSame(['id'], array_keys($response->json()));

        return MerchantApplication::findOrFail($response->json('id'));
    }

    private function kinds(MerchantApplication $application): array
    {
        return array_column($application->spam_evidence, 'kind');
    }

    public function test_dummy_data_is_scored_but_never_rejected(): void
    {
        $dummy = $this->submit([
            'company' => 'PT Probe Merchant', 'nib' => '1234567890123', 'npwp' => '1234567890123456',
            'email' => 'uji@contoh.id', 'status' => 'accepted', 'spam_score' => 0,
        ]);
        $this->assertSame(100, $dummy->spam_score);
        $this->assertSame('tinggi', $dummy->spam_level);
        $this->assertSame('pending', $dummy->status);

        $normal = $this->submit([
            'company' => 'PT Sinar Kopi Nusantara', 'nib' => '9120304718265', 'email' => 'halo@sinarkopi.co.id',
        ]);
        $this->assertSame('rendah', $normal->spam_level);
    }

    public function test_old_submission_with_the_same_gmail_is_found(): void
    {
        $this->travel(-60)->days();
        $this->submit(['company' => 'CV Mitra Tani Abadi', 'email' => 'budi.karya@gmail.com', 'phone' => '0812 7364 9182']);
        $this->travelBack();
        $new = $this->submit([
            'company' => 'PT Laut Biru Sentosa', 'email' => 'b.udikarya+2@gmail.com', 'phone' => '+62 812-7364-9182',
        ]);
        $texts = array_column($new->spam_evidence, 'text');
        $this->assertContains('email juga dipakai 1 usaha lain', $texts);
        $this->assertContains('nomor HP juga dipakai 1 usaha lain', $texts);
    }

    public function test_missing_or_broken_user_agent_is_recorded(): void
    {
        $data = ['company' => 'PT Sinar Kopi Nusantara', 'email' => 'halo@sinarkopi.co.id'];
        $this->assertContains('agen', $this->kinds($this->submit($data, ['User-Agent' => ''])));
        $broken = $this->submit($data, ['User-Agent' => "Mozilla\xff".str_repeat('a', 900)]);
        $this->assertSame(500, mb_strlen($broken->user_agent));
    }

    public function test_training_needs_labels_then_calibrates(): void
    {
        $this->artisan('nirabal:train')->assertFailed();
        $this->assertFileDoesNotExist(SpamScorer::modelPath());

        $names = ['Sinar', 'Mitra', 'Karya', 'Laut', 'Bumi', 'Tani', 'Kopi', 'Batik', 'Jaya', 'Rejeki', 'Abadi', 'Makmur'];
        mt_srand(7);
        for ($i = 0; $i < 230; $i++) {
            $spam = $i % 4 === 0;
            $word = $names[$i % 12].' '.$names[intdiv($i, 12) % 12];
            $application = new MerchantApplication([
                'company' => $spam ? "Zenvora Global $i" : "PT $word",
                'email' => $spam ? "zenvora$i@gmail.com" : "kontak@usaha$i.co.id",
                'nib' => (string) mt_rand(1_000_000_000_000, 9_999_999_999_999),
            ]);
            $application->forceFill(['status' => $spam ? 'spam' : 'accepted', 'created_at' => now()->subHours(1000 - $i)]);
            $application->save();
        }
        $this->artisan('nirabal:train')->assertSuccessful();
        $model = json_decode(File::get(SpamScorer::modelPath()), true);
        $this->assertCount(100, $model['calibration']);

        $spam = $this->submit(['company' => 'Zenvora Global Prima', 'email' => 'zenvora.prima@gmail.com']);
        $this->assertSame('tinggi', $spam->spam_level);
        $this->assertContains('belajar', $this->kinds($spam));
        $spam->forceFill(['status' => 'spam'])->save();
        $this->artisan('nirabal:report')->assertSuccessful()->expectsOutputToContain('1 (100.0%)');
    }
}
