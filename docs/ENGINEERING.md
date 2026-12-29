# Spesifikasi engineering

## Keputusan lingkup
Bangun perangkat bantu dan runtime kompatibilitas PS2 yang generik dan dapat diuji menggunakan program homebrew sintetis. Evaluasi kelayakan static recompilation untuk input lokal yang sah tanpa membuat ulang game tertentu, level, materi audiovisual, atau kode game hasil rekonstruksi. Jangan mengambil ISO/BIOS atau aset game dari situs unduhan. Simpan material dan save pengguna lokal dan di luar version control. Jangan memakai musik game sebagai bahan rekonstruksi atau sebagai aset distribusi.

## Tahap A — Inventaris dan reproduktibilitas
- Periksa Git, direktori aktif, OS, disk, perangkat pengembangan, compiler, SDK/NDK, Java, Gradle, CMake, adb. Catat versi aktual, pin dependency yang teruji.
- Jalankan pemeriksaan ISO secara read-only. Identifikasi volume, BOOT2, region, hash SHA-256. Ketidakcocokan atau format ISO yang tidak didukung harus dilaporkan.
- Catat ukuran, offset metadata, dan versi alat secara reproduktif tanpa menyalin media. Jangan menyimpulkan dukungan game berdasarkan nama file.
- Verifikasi dokumentasi PS2Recomp terbaru, lisensi, Android/ARM64, dan status upstream. Jangan mengasumsikan dukungan Vulkan/Android atau kompatibilitas spesifik.
- Buat .gitignore untuk media uji, memory cards, dump, kunci signing dan artefak privat; jangan upload otomatis.

## Tahap B — Eksperimen compiler dan runtime
- Uji static recompilation terlebih dahulu pada contoh open-source/homebrew yang lisensinya jelas atau program sintetis sendiri.
- Buat uji referensi terhadap instruksi integer, branch delay slot, alignment, float rounding, exception dan ABI.
- Inventaris kemampuan runtime terhadap layanan platform PS2 (I/O, timer, input, interrupt, sinkronisasi, DMA, VU/GS, IOP, SPU). Ukur status dengan test fixture legal dan dokumentasikan keterbatasan.
- Pisahkan runtime dan frontend, laporkan apakah CPU yang diuji sudah menjadi kode ARM64 AOT. HLE dan emulasi perangkat yang diperlukan harus dinyatakan transparan; jangan menyamakan wrapper emulator dengan native AOT.
- Jangan mengganti konten/physics game dengan hasil perkiraan atau menulis ulang fitur, aset, trek, dan menu sebuah game komersial.

## Tahap C — Android
- Prototipe aplikasi Android ARM64 (arm64-v8a) via NDK/C++ dan Gradle, pilihan renderer sesuai hasil pengukuran Vulkan/GLES dan dukungan upstream.
- Surface lifecycle, suspend/resume, error handling, touch multi-touch, gamepad, audio test tone orisinal, storage menggunakan Android Storage Access Framework, logging dan crash report lokal.
- Profil kualitas 480p, 540p, 720p dan 1080p opsional, sesuai kemampuan runtime. Jaga aspect ratio dan ukuran UI yang nyaman.
- Target pertama adalah menjalankan homebrew/fixture native secara end-to-end.
- Jika perangkat tersedia, rekam bukti ABI, driver, frame timing, RSS/PSS, suhu, stabilitas, dan input latency.
- APK debug untuk pemasangan lokal dan pengujian kompatibilitas. Jangan mengklaim APK sebagai port game yang dapat dimainkan sebelum ada bukti yang sah.

## Tahap D — Save
Implementasikan fitur pengelolaan save generik sebagaimana SAVEGAME.md. UI sederhana: pilih file, tampilkan ID region/format, pilih slot, backup, restore, ekspor, tampilkan hasil. Jangan mengganti data sumber tanpa backup.

## Tahap E — Kelayakan dan batas proyek
- Jalankan matriks bukti. Jika native AOT untuk input target belum dapat dibuktikan, laporkan gap secara konkret dan prioritaskan tes atau investigasi generik berikutnya.
- Catat BUILD.md, CHECKPOINT.md, status dependency, hash input, log tes dan daftar error sebenarnya.
- Tidak ada janji target FPS atau kompatibilitas penuh. Tidak ada pembagian executable/asset komersial.
