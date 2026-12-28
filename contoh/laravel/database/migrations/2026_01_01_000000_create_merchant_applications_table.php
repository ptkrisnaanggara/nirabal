<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        Schema::create('merchant_applications', function (Blueprint $table) {
            $table->id();
            $table->string('merchant')->nullable();
            $table->string('company');
            $table->string('nib', 50)->nullable()->index();
            $table->string('npwp', 50)->nullable()->index();
            $table->string('email')->nullable();
            $table->string('phone', 50)->nullable();
            // Bentuk seragam untuk mencari kiriman lama, misalnya Gmail tanpa titik.
            $table->string('email_key')->nullable()->index();
            $table->string('phone_key', 50)->nullable()->index();

            // Data pribadi: tulis di kebijakan privasi dan hapus berkala.
            $table->string('ip', 45)->nullable();
            $table->string('user_agent', 500)->nullable();
            $table->uuid('device')->nullable()->index();

            // pending, accepted, spam, atau rejected (ditolak karena alasan lain).
            $table->string('status', 20)->default('pending')->index();
            $table->unsignedTinyInteger('spam_score')->nullable()->index();
            $table->string('spam_level', 10)->nullable();
            $table->json('spam_evidence')->nullable();
            $table->timestamps();
            $table->index('created_at');
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('merchant_applications');
    }
};
