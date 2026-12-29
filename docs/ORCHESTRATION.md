# Orkestrasi Dot

- Satu workspace Windows sesuai PROMPT_START_DOT.txt. Jangan membuat repo bersarang; audit pekerjaan yang sudah ada.
- Dot memimpin tepat enam subagent per wave. Bagi tugas berdasarkan dependensi dan kepemilikan file. Jika kapasitas platform terbatas, antrikan enam tugas tersebut dan laporkan jumlah subagent aktif secara akurat.
- Setiap laporan agent berisi item yang dikerjakan, file yang disentuh, perintah tes, hasil asli, dan blocker. Jangan membuat klaim keberhasilan tanpa bukti.
- Dot review perubahan, jalankan tes integrasi, perbarui checkpoint, backlog dan matriks bukti. Wave berikutnya melanjutkan pekerjaan dari checkpoint terbaru.
- Jangan mengulang pekerjaan yang sudah lulus kecuali ada regresi atau bukti baru.
- Tidak ada kewajiban model/effort tertentu, push, deploy atau laporan berkala. Laporan saat diminta atau keputusan pengguna benar-benar diperlukan.
