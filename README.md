# NetConfig-Scanner

Periksa tabel alamat IPv4 sebelum memasukkannya ke Cisco Packet Tracer. NetConfig-Scanner membaca CSV lokal dan menunjukkan baris yang perlu diperbaiki, termasuk baris lain yang terlibat dalam konflik. Jalankan dengan Python 3.11 atau lebih baru. Tidak ada paket tambahan yang wajib dipasang.

[English quick start](#english-quick-start) · [Panduan lengkap](docs/README.md) · [Template CSV](data/template.csv) · [Lisensi MIT](LICENSE)

## Coba di terminal

```bash
git clone https://github.com/munk23zzz/NetConfig-Scanner.git
cd NetConfig-Scanner
python3 src/netconfig_scanner.py data/samples/invalid.csv
python3 src/netconfig_scanner.py data/samples/valid.csv
```

Di Windows, gunakan `py -3` sebagai pengganti `python3`. Contoh pertama sengaja menghasilkan kode keluar `1` untuk menandai temuan. Contoh kedua menghasilkan `0`.

## Contoh hasil

Pada [tabel bermasalah](data/samples/invalid.csv), PC-A memakai IP `192.168.10.70/26`. Alamat tersebut masuk ke subnet `192.168.10.64/26`. Gateway `192.168.10.1` berada di luar subnet itu. Antarmuka R1-LAN dalam tabel memakai `192.168.10.65`, sehingga PC-A dapat menggunakan alamat tersebut sebagai gateway.

| Baris CSV | Temuan | Perbaikan pada [tabel pembanding](data/samples/valid.csv) |
| --- | --- | --- |
| 3 | Gateway PC-A di luar subnet | Gunakan `192.168.10.65` |
| 4 | PC-B memakai IP PC-A di baris 3 | Ubah IP PC-B menjadi `192.168.10.71` |
| 5 | Subnet Lab-B berada di dalam Lab-A | Pindahkan Lab-B ke `192.168.10.128/27` dan sesuaikan gateway |
| 6 | Mask PC-D memiliki bit yang terputus | Gunakan `255.255.255.224` untuk Lab-C |

## Periksa tabel sendiri

Salin [template](data/template.csv), isi satu baris per antarmuka, lalu simpan sebagai CSV UTF-8. Contoh berikut berisi dua perangkat dalam satu subnet.

```csv
device,ip,mask,gateway,segment,scope
R1-LAN,192.168.10.65,255.255.255.192,,Lab-A,Kampus
PC-A,192.168.10.70,/26,192.168.10.65,Lab-A,Kampus
```

```bash
python3 src/netconfig_scanner.py lab.local.csv
python3 src/netconfig_scanner.py lab.local.csv --lang en --json > report.json
```

Alamat IP dapat memuat prefix langsung, misalnya `192.168.10.70/26`. Dalam hal itu, kolom `mask` boleh kosong. Pakai `segment` untuk memberi nama subnet dan `scope` untuk memisahkan ruang alamat yang independen, seperti VRF berbeda.

Alat ini memeriksa rencana alamat secara lokal. Ia tidak membuka berkas `.pkt`, menghubungi router, mengubah konfigurasi, atau menguji konektivitas. Hasil bersih hanya mencakup aturan yang dijelaskan di [dokumentasi](docs/README.md).

## English quick start

NetConfig-Scanner checks a local IPv4 address plan for duplicate addresses, malformed or inconsistent masks, unusable host addresses, invalid gateways and overlapping VLSM allocations. It reports the original CSV line numbers and keeps independent address spaces separate. No access to network devices is required.

```bash
python3 src/netconfig_scanner.py data/samples/invalid.csv --lang en
python3 src/netconfig_scanner.py data/samples/valid.csv --lang en --json
```

Use UTF-8 CSV with an `ip` column. Supply either a CIDR suffix or a `mask` column. The optional columns are `device`, `gateway`, `segment` and `scope`. Each segment represents one subnet within a scope. Exit codes are `0` for a clean plan, `1` for findings and `2` for input errors. See the [rule reference](docs/README.md#rule-reference) for details.

## Instalasi opsional dan pengujian

Perintah langsung di atas dapat dijalankan tanpa instalasi. Untuk memasang perintah `netconfig-scanner` di lingkungan virtual Linux atau macOS, jalankan langkah berikut dari direktori proyek.

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
netconfig-scanner data/samples/valid.csv --lang en
```

Jalankan seluruh pengujian dari direktori utama dengan perintah ini.

```bash
python3 -m unittest discover -s tests -v
```

Jika menemukan kesalahan, sertakan contoh CSV sintetis, hasil yang diharapkan, dan versi Python pada [issue](https://github.com/munk23zzz/NetConfig-Scanner/issues). Hindari menyertakan konfigurasi jaringan asli atau kredensial.

## Lisensi

[MIT](LICENSE) © 2026 munk23zzz
