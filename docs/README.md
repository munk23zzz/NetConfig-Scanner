# Panduan NetConfig-Scanner

[Kembali ke README](../README.md) · [Contoh bermasalah](../data/samples/invalid.csv) · [Contoh yang diperbaiki](../data/samples/valid.csv)

## 1. Menyiapkan data praktikum

1. Salin [template kosong](../data/template.csv) ke berkas `lab.local.csv` di direktori utama.
2. Buat satu baris untuk setiap antarmuka yang memiliki IP. Jika router R1 memiliki dua antarmuka, beri nama yang berbeda, misalnya `R1-G0/0` dan `R1-G0/1`.
3. Salin alamat dari tabel perencanaan atau konfigurasi yang terlihat di Packet Tracer. Simpan sebagai CSV UTF-8. Gunakan koma, titik koma, atau tab secara konsisten.
4. Jalankan pemeriksaan dan cocokkan nomor baris dengan CSV. Header berada di baris 1. Perbaiki data, lalu periksa kembali.

```bash
python3 src/netconfig_scanner.py lab.local.csv
python3 src/netconfig_scanner.py lab.local.csv --lang en
python3 src/netconfig_scanner.py lab.local.csv --json
```

Tidak ada paket eksternal yang diperlukan untuk menjalankan skrip atau pengujian. Instalasi opsional melalui pip mungkin memerlukan akses ke indeks paket untuk mengambil alat build.

## 2. Kolom CSV

Nama kolom tidak membedakan huruf besar dan kecil. Spasi dan tanda hubung pada nama kolom diubah menjadi garis bawah. Misalnya, `IP Address` sama dengan `ip_address`. Kolom tambahan seperti `notes` diabaikan.

| Nama | Cara pengisian | Nama lain yang diterima |
| --- | --- | --- |
| `ip` | Wajib. IPv4 tunggal atau IPv4/prefix | `address`, `ip_address`, `alamat_ip` |
| `mask` | Wajib jika IP tanpa prefix. Contoh `26`, `/26` atau `255.255.255.192` | `netmask`, `subnet_mask`, `prefix`, `prefix_length`, `masker` |
| `device` | Nama perangkat atau antarmuka untuk laporan | `name`, `hostname`, `perangkat`, `nama_perangkat` |
| `gateway` | Alamat IPv4 router yang langsung terhubung. Boleh kosong | `default_gateway`, `gw`, `gerbang` |
| `segment` | Nama satu subnet yang direncanakan, misalnya `Lab-A` | `segmen`, `lan` |
| `scope` | Ruang alamat terpisah, misalnya identitas VRF atau lab mandiri | `vrf`, `domain`, `lingkup` |

Jika satu IP memiliki prefix dan mask terpisah, keduanya harus sama. Label segmen dan lingkup membedakan huruf besar dan kecil. Nama kolom harus unik setelah normalisasi. Kolom kosong tetap memerlukan pemisah. Gunakan tanda kutip ganda jika nama perangkat memuat pemisah.

Contoh format ringkas untuk dua komputer dalam satu subnet.

```csv
perangkat;alamat_ip;gerbang
PC-1;10.5.1.4/24;10.5.1.1
PC-2;10.5.1.5/24;10.5.1.1
```

## 3. Cara membaca hasil

Pada [contoh pertama](../data/samples/invalid.csv), empat temuan muncul pada baris 3 sampai 6.

```text
7 baris diperiksa, 4 temuan.
[GATEWAY_OUTSIDE] baris 3 (PC-A) — Gateway 192.168.10.1 di luar 192.168.10.64/26. Periksa IP, mask, dan gateway.
[DUPLICATE_IP] baris 4 / baris 3 (PC-B) — IP 192.168.10.70 sudah dipakai di lingkup yang sama.
[OVERLAP] baris 5 / baris 2 (PC-C) — 192.168.10.96/27 berada di dalam 192.168.10.64/26. Pisahkan alokasi subnet.
[INVALID_MASK] baris 6 (PC-D) — Gunakan /0 sampai /32 atau mask desimal dengan bit 1 berurutan.
```

**Mengapa baris 5 bermasalah?** Lab-A memakai blok `192.168.10.64/26` yang mencakup alamat .64 hingga .127. Lab-B memakai `192.168.10.96/27` yang mencakup .96 hingga .127. Seluruh blok kedua masuk ke blok pertama. Pada [contoh perbaikan](../data/samples/valid.csv), Lab-B dipindah ke .128 hingga .159 dan Lab-C menggunakan .160 hingga .191.

### Segment dan scope

- Komputer dalam satu LAN biasanya berbagi subnet. Dua IP berbeda pada CIDR yang sama sah jika segmennya sama atau tidak diberi nama.
- Beri nama segmen berbeda pada dua LAN yang seharusnya terpisah. Jika keduanya memakai CIDR yang sama, alat menandai konflik. Jika satu nama segmen dipakai untuk subnet yang berbeda, alat melaporkan `SEGMENT_MISMATCH`.
- Gunakan satu `scope` untuk seluruh topologi yang berbagi ruang alamat. Jika kosong, semua baris dengan lingkup kosong dibandingkan bersama. Dua lingkup berbeda tidak dibandingkan. Memberi nama lingkup berbeda pada setiap LAN dapat menyembunyikan kesalahan.
- Subnet bertumpuk dilaporkan sekali per pasangan CIDR berbeda dalam lingkup yang sama. Hasil menyertakan satu baris perwakilan dari masing-masing subnet.

## 4. Rule reference

| Code | Penjelasan dan tindakan | English |
| --- | --- | --- |
| `INVALID_IP` | Gunakan empat oktet IPv4 yang valid. | Invalid or missing IPv4 address. |
| `MISSING_MASK` | Tambahkan prefix ke IP atau isi mask. | Supply the prefix inline or in the mask column. |
| `INVALID_MASK` | Periksa panjang prefix dan urutan bit mask. | Use a prefix from 0 to 32 or a contiguous netmask. |
| `MASK_MISMATCH` | Samakan prefix pada IP dengan mask. | The CIDR suffix conflicts with the separate mask. |
| `RESERVED_HOST` | Pilih alamat host di antara network dan broadcast. | The host is a subnet boundary address. |
| `DUPLICATE_IP` | Cocokkan kedua baris dan ganti salah satu IP. | Two devices share an IP in one address space. |
| `INVALID_GATEWAY` | Masukkan IPv4 tanpa prefix untuk gateway. | The gateway must be an IPv4 address. |
| `GATEWAY_SELF` | Gunakan IP antarmuka router yang sesuai. | The gateway is the host itself. |
| `GATEWAY_OUTSIDE` | Pastikan gateway berada di subnet host. | The gateway is outside the host subnet. |
| `GATEWAY_RESERVED` | Pilih IP router yang dapat dipakai host. | The gateway is a network or broadcast address. |
| `SEGMENT_MISMATCH` | Periksa mask dan nama segmen pada kedua baris. | One segment describes several subnets. |
| `OVERLAP` | Pisahkan dua alokasi VLSM yang bertabrakan. | One subnet contains another, or two named segments use the same CIDR. |

Kedua alamat pada tautan point-to-point `/31` dapat dipakai. Prefix `/32` mewakili satu host. Gateway eksternal untuk `/32` berada di luar cakupan model gateway langsung. Gateway boleh kosong dan boleh digunakan oleh banyak perangkat. Program tidak memastikan gateway itu benar-benar aktif.

Jika sebuah IP tidak valid, pemeriksaan lain pada baris tersebut dilewati. IP valid dengan mask bermasalah tetap diperiksa untuk duplikasi. Perbaiki kesalahan dasar dahulu, lalu jalankan ulang untuk memeriksa relasi antarsubnet.

## 5. Otomasi dan JSON

```bash
python3 src/netconfig_scanner.py data/samples/invalid.csv --json --lang en > report.json
echo $?
```

| Kode keluar | Arti | Status JSON |
| --- | --- | --- |
| 0 | Tidak ada temuan pada aturan yang diperiksa | `ok` |
| 1 | CSV terbaca dan setidaknya ada satu temuan | `issues` |
| 2 | File tidak terbaca, format rusak atau data kosong | `error` |

Laporan berisi `rows` dan daftar `issues`. Setiap temuan memiliki `code`, `line`, `device`, `message` dan `related_line`. Nilai baris pembanding adalah `null` jika tidak diperlukan. Program lain dapat menggunakan kode temuan yang tetap sama dalam kedua bahasa. Kesalahan file atau format menghasilkan `status` dan `message`. Kesalahan argumen CLI ditangani oleh argparse dan dikirim ke stderr.

### Python API

Setelah instalasi dengan `python -m pip install .`, panggil fungsi berikut dari direktori utama.

```python
from netconfig_scanner import audit

with open("data/samples/invalid.csv", encoding="utf-8-sig", newline="") as stream:
    report = audit(stream, lang="en")
for issue in report["issues"]:
    print(issue["line"], issue["code"])
```

## 6. Pengujian dan kontribusi

```bash
python3 -m unittest discover -s tests -v
```

Pengujian mencakup semua prefix IPv4, alias header, karakter pemisah, subnet yang bersebelahan, alamat ganda, keluaran dua bahasa, JSON, dan kode keluar. Pengujian VLSM juga membandingkan hasil dengan pemeriksaan semua pasangan subnet pada data acak yang menggunakan seed tetap.

Untuk usulan aturan baru, sertakan data sintetis kecil yang memicu temuan dan contoh pembanding yang lolos. Tambahkan pesan dalam kedua bahasa, pengujian regresi, dan penjelasan pada tabel aturan.

## 7. Batas penggunaan

Alat ini membaca tabel alamat IPv4. Ia tidak memeriksa file biner Packet Tracer, route, VLAN, ACL, DNS, atau kondisi perangkat. Setiap entri mewakili alamat antarmuka. Hindari mencampur route ringkasan dengan alokasi subnet dalam tabel yang sama. Jangan memasukkan kata sandi atau konfigurasi jaringan produksi ke repo publik.
