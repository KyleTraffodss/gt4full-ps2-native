# Kompatibilitas data save

## Kandidat referensi
- Input target diperkirakan NTSC-U SCUS-97328; baca BOOT2 pada ISO lokal untuk konfirmasi. Gunakan ID sebagai kunci pencocokan.
- Kandidat komunitas di GameFAQs, kategori North America, pengunggah Tsuruke (30 Mei 2008). Deskripsi pengunggah menyebut 100% completion, 9.385.004 credits, semua mobil dan lisensi. Belum memverifikasi hasil import, isi data atau format internal.
- Sumber: https://gamefaqs.gamespot.com/ps2/561066-gran-turismo-4/saves
- Gunakan hanya save komunitas yang boleh dipakai atau save pribadi yang pengguna sediakan. Jangan menyamakan save custom hasil import dengan aset game yang disertakan paket.

## Persyaratan
1. Deteksi format, ukuran, magic/version, ID game dan region sebelum penulisan.
2. Target format bertahap: memory card raw (.ps2), folder data yang diekspor, .psu, .max, .psv, .cbs. Pastikan format didukung melalui tes, jangan percaya ekstensi.
3. Memory card image lama tetap read-only sebagai input. Buat backup dengan hash, slot terpisah, operasi atomik dan rollback setelah gagal.
4. Simpan data virtual card dalam penyimpanan app, akses pengguna melalui SAF. Jangan meminta akses seluruh perangkat jika tidak diperlukan.
5. Gunakan parser/library yang sah dan terdokumentasi; uji batas ukuran, path traversal, duplikasi entry, checksum, input rusak, region mismatch, pemulihan dan ekspor ulang.
6. Utamakan preservasi byte data save. Jangan memodifikasi struktur garasi yang terenkripsi atau menerka kredensial/checksum. GT4 Save Editor mencatat kendala perilaku floating-point PS2 dalam data garage; jangan mengklaim kompatibilitas tanpa bukti.
7. Bila konversi region atau import format tertentu gagal, tampilkan diagnostik, simpan sumber utuh dan tandai unsupported.
8. Uji save 100% dengan file sah yang disediakan pengguna: validasi permukaan format dan identitas; verifikasi completion, garasi, lisensi, reload dan kompatibilitas isi membutuhkan eksekusi pada platform yang mendukungnya. Jangan memberi status lulus hanya karena parser membaca file.
9. Bedakan save in-game (persistent data) dari save state emulator. Jangan menjanjikan konversi save state.

## Acceptance
Setiap format diberi status PASS/FAIL/BLOCKED dengan fixture, source, hash, hasil per-entry dan log. Import -> export harus mempertahankan payload yang diharapkan. Backup dan restore harus lolos pembuktian integritas.
