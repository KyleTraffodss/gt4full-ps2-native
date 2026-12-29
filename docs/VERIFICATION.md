# Matriks bukti

| ID | Uji | Syarat PASS |
|---|---|---|
| V01 | ISO lokal | BOOT2 dan SHA-256 dicatat tanpa perubahan file |
| V02 | Toolchain | Build ulang dari checkout bersih dengan versi dependency tercatat |
| V03 | AOT | Homebrew sintetis menjadi kode host ARM64 dan lulus tes semantic; tidak bergantung CPU interpreter/JIT pada jalur yang diklaim |
| V04 | Runtime | Grafik, input, timer, I/O dan sinkronisasi homebrew dibuktikan per subsistem |
| V05 | Android | APK debug arm64-v8a dapat dipasang dan dibuka pada perangkat yang diizinkan |
| V06 | Save roundtrip | Import, backup, restore, ekspor dan hash/payload sesuai ekspektasi, per format |
| V07 | Input buruk | File rusak/region salah, path berbahaya, penyimpanan penuh tidak menyebabkan kehilangan save |
| V08 | Performa | Pengukuran pada Dimensity 6300 aktual; laporkan FPS median, 1% low, p95/p99 frame time, resolusi, suhu dan durasi |
| V09 | Lifecycle | Suspend/resume, rotasi jika didukung, cold restart dan kehilangan fokus |
| V10 | Deliverable | README, hasil tes, log build, checkpoint, APK prototipe bila build berhasil, tanpa media game atau rahasia |

Target perangkat: 30 FPS dengan frametime 33,3 ms sebagai sasaran, 60 FPS dengan frametime 16,7 ms sebagai opsi. Ukur skenario yang sama selama minimal 15 menit, termasuk kondisi panas jika aman. Laporkan konfigurasi, driver, RAM fisik dan RAM virtual terpisah. Hasil homebrew tidak membuktikan FPS GT4. Bedakan hasil desktop, emulator Android development, dan HP fisik.

Jangan mengklaim kompatibilitas suatu judul, FPS atau fitur tanpa bukti langsung. Status awal semua pengujian integrasi adalah NOT RUN. Tes unit pemeriksa ISO hanya memakai fixture sintetis.
