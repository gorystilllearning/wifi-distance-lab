# Wi-Fi + Bluetooth Distance Lab

Eksperimen jarak antara Lenovo LOQ (Windows 10/11, pemancar dan pencatat) dan MacBook Air M4 (macOS, penerima). Mengukur **RSSI, throughput, packet loss dan RTT** pada Wi-Fi 2,4 GHz serta Bluetooth LE secara paralel. Satu sesi per jarak, tidak ada tiga repetisi. Tidak perlu ESP32, LoRa, atau internet saat pengujian.

## 1. Windows (Lenovo LOQ)

1. Download ZIP dari branch `main` dan ekstrak. Pasang Python 3.11–3.13 (sertakan Python Launcher `py`).
2. Jalankan `setup.bat` sekali saat internet tersedia. Script membuat virtual environment, memasang Bleak dan menjalankan tes. Untuk grafik PNG, jalankan juga `setup_grafik.bat` sekali.
3. Aktifkan Wi-Fi Mobile Hotspot **2,4 GHz** dan Bluetooth. Pastikan hotspot dapat berjalan offline, matikan sleep selama uji.
4. Jalankan `mulai.bat`. Masukkan SSID hotspot persis. Catat IP:port (biasanya `192.168.137.1:8765`) dan `TOKEN SESI` yang muncul. Jika IP berbeda dari default, jalankan dari CMD: `mulai.bat --bind IP_HOTSPOT --port 8765`.
5. Jika Windows menampilkan permintaan firewall, izinkan Python untuk jaringan lokal hotspot. Jangan menonaktifkan firewall seluruhnya.

## 2. MacBook

1. Hubungkan Mac ke hotspot LOQ, aktifkan Bluetooth. Pasang Python 3.11+ dan Apple Command Line Tools (`xcode-select --install`, satu kali) jika belum ada.
2. Dari Terminal di folder versi terbaru:

   ```bash
   zsh macos/jalankan.command
   ```

   Launcher otomatis mengompilasi helper di folder sementara. Tidak perlu menjalankan build manual.
3. Masukkan SSID yang sama dan IP:port dari Windows (Enter untuk default). Masukkan token 32 karakter dari Windows; ketikan token sengaja tidak terlihat.
4. Izinkan Location Services, akses Bluetooth dan Local Network jika diminta. Jendela helper menampilkan RSSI Wi-Fi native dan `BLE receiver ready`. Biarkan helper dan Terminal berjalan.
5. Windows akan menampilkan status `Terhubung: macbook`. Mac akan menunggu perintah pengujian.

## 3. Pengukuran

- LOQ tetap di posisi awal. MacBook dipindahkan ke 1 m, 2 m, dan seterusnya di tempat terbuka. Ukur jarak secara fisik, pertahankan orientasi perangkat dan kondisi radio.
- Pada prompt jarak Windows, ketik angka jarak. Kedua link akan dipersiapkan dan transfer dijalankan paralel. Tunggu hingga **kedua** hasil selesai sebelum memindahkan MacBook.
- Default masing-masing payload 10.000.000 byte. BLE lebih lambat; progres dicetak, batas waktu default 1800 detik. Untuk cek awal cepat gunakan `mulai.bat --ble-bytes 100000` pada sesi pilot yang terpisah. Pertahankan konfigurasi yang sama selama eksperimen resmi.
- Jarak yang sudah dicatat tidak diulang. Jika Wi-Fi gagal, sambungkan kembali bila mungkin atau masukkan `f 12` pada prompt setelah timeout (contoh 12 meter; mengganti 12 sesuai jarak) untuk mencatat gagal Wi-Fi dan tetap menguji BLE. `r` reconnect, `p` ekspor grafik, `q` selesai. Data sudah dicatat setiap sesi.

## 4. Hasil

`hasil/<sesi>/macbook_pengujian.csv` memuat satu baris per jarak. `records/` berisi JSON mentah, `sampel_rssi.csv` dan `sampel_rtt.csv` memuat pengukuran Wi-Fi, serta `ringkasan.json` menunjukkan jarak keberhasilan/kegagalan. Informasi token sesi dan laporan pending tetap lokal dan diabaikan Git.

| Parameter | Wi-Fi | Bluetooth BLE |
|---|---|---|
| RSSI (dBm) | `rssi_mean_dbm`, native CoreWLAN pada Mac | `ble_rssi_dbm`, sinyal iklan Mac yang diterima LOQ (arah terbalik dari payload) |
| Throughput (Mbps) | `throughput_mbps`, payload TCP diterima × 8 / durasi / 10^6 | `ble_throughput_mbps`, payload GATT unik diterima × 8 / durasi penerimaan / 10^6 |
| Packet loss (%) | `wifi_packet_loss_pct`, 20 ICMP echo bolak-balik tanpa respons sukses | `ble_packet_loss_pct`, (paket diserahkan ke API − paket unik diterima) / paket diserahkan × 100 |
| Delay (ms) | `rtt_mean_ms`, RTT echo aplikasi sebelum transfer, dari satu sesi | `ble_rtt_ms`, GATT write-with-response RTT |

Pengukuran bersifat level aplikasi. TCP dan BLE dapat melakukan retransmisi internal; loss bukan kehilangan frame radio mentah. Delay adalah RTT, bukan delay satu arah. Nilai kosong berarti pengukuran tidak tersedia; jangan menggantinya dengan nol. Pengukuran RSSI Wi-Fi dan RTT dapat menggunakan sampel dalam satu sesi, tetapi tidak ada rata-rata dari tiga pengujian per meter. Bila kedua transfer tidak dapat tumpang tindih karena salah satu link gagal, hasil link yang masih tersedia tetap dicatat.

Grafik terbaru memuat empat PNG (`jarak_rssi.png`, `jarak_throughput.png`, `jarak_rtt.png`, `jarak_packet_loss.png`) yang membandingkan Wi-Fi dan BLE. `grafik.bat` dapat membuat ulang PNG dari folder sesi. CSV lama tetap dapat dibaca.

## 5. Masalah koneksi

- IP:port yang salah ditolak sebelum koneksi. Jika koneksi timeout/refused, cek program Windows sudah berjalan, IP hotspot benar, perangkat terhubung, port sama, dan firewall mengizinkan koneksi. Untuk mengetahui IP hotspot Windows gunakan `ipconfig`.
- Jika RSSI kosong, cek Location Services dan SSID. Jika BLE belum siap, cek status Bluetooth di jendela helper serta izin Bluetooth; tutup helper lama sebelum membuka ulang program.
- Jika Windows tidak menemukan receiver BLE, pastikan helper mengiklankan layanan dan hanya ada satu Mac receiver. Bila perlu `mulai.bat --ble-address ALAMAT_BLE` untuk memilih perangkat yang benar.
- Jika Wi-Fi putus, laporan dapat tersimpan lokal di `pending/macbook/`. Jangan hapus laporan pending; jalankan Windows dengan `mulai.bat --resume "hasil\NAMA_SESI"` dan token sesi asli untuk menyinkronkannya kembali.
- Ctrl+C menghentikan pengujian; data yang sudah selesai tidak dihapus. Jangan buka CSV aktif di Excel ketika eksperimen berjalan.

## 6. Validasi

Tes software: `python -m unittest discover -s tests -v`. Uji pilot pada kedua laptop sebelum eksperimen resmi; kode tidak menghasilkan data lapangan sintetis. Tes lokal tidak membuktikan kesiapan radio atau driver perangkat.
