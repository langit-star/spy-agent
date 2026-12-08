<div align="center">

<a href="index.html"><strong>↗ BUKA UI INTERAKTIF SPY AGENT</strong></a> · [Live demo via GitHub Pages](https://langit-star.github.io/spy-agent/)

<img src="docs/assets/spy-agent-mark.svg" alt="Spy Agent radar mark" width="90" height="90">

<img src="docs/assets/spy-agent-hero.svg" alt="Spy Agent — Watch the signal" width="100%">

### Cari sinyal di banyak sumber. Ketahui apa yang berubah.

**Web intelligence toolkit · read-only · diff snapshot offline**

[Mulai cepat](#mulai-cepat) · [Fitur unggulan](#fitur-pembeda-pantau-perubahan-antar-snapshot) · [Privasi](#privasi-dan-keamanan) · [Issues](https://github.com/langit-star/spy-agent/issues)

</div>

---

**Spy Agent** adalah toolkit riset web untuk AI agent dan terminal: cari dan baca sumber dari berbagai platform, lalu bandingkan hasil riset tersimpan dari waktu ke waktu.

> Nama “Spy” di sini berarti memantau perubahan informasi publik. Spy Agent bersifat **read-only**: tidak memposting, menyukai, mengomentari, mengirim pesan, atau melewati login/verifikasi.

Spy Agent dibangun dari [Agent Reach](https://github.com/Panniantong/agent-reach) (MIT). Ia mempertahankan kanal dan alur kerja upstream, serta menambahkan fitur pembeda: **perbandingan snapshot JSON lokal**. Fitur `diff` bekerja sepenuhnya offline dan menampilkan sumber yang baru muncul/hilang serta bidang yang berubah.

## Mulai cepat

Python 3.10+ diperlukan. Pasang dari clone lokal:

```bash
git clone https://github.com/langit-star/spy-agent.git
cd spy-agent
python -m pip install -e .
```

Dua nama perintah tersedia untuk kompatibilitas: `spy-agent` (nama baru) dan `agent-reach` (alias upstream).

```bash
spy-agent channels
spy-agent web search "contoh topik"
spy-agent read https://example.com
```

Output perintah kanal mengikuti envelope JSON Agent Reach agar mudah diproses oleh agent.

## Radar Perubahan — pantau snapshot riset

Simpan hasil JSON dari pencarian/bacaan pada dua waktu yang berbeda, lalu bandingkan:

```bash
spy-agent diff hasil-kemarin.json hasil-hari-ini.json
spy-agent diff --key title sebelum.json sesudah.json
```

Input dapat berupa array objek langsung (`[{...}]`) atau envelope hasil Agent Reach yang memiliki `items`. Secara default setiap item dipasangkan lewat `url`; `--key title` tersedia bila judul lebih sesuai. Hasil JSON berisi ringkasan `added`, `removed`, `changed`, dan `unchanged`; bagian changed hanya menyebut kunci item dan nama bidang yang berbeda, bukan menyalin seluruh konten. Duplikasi identitas, kunci kosong, JSON rusak, dan berkas lebih dari 10 MiB ditolak dengan pesan jelas. Tidak ada jaringan yang diakses oleh perintah diff.

## Jaringan sumber

Spy Agent membawa kanal riset lintas platform dari proyek Agent Reach. Periksa kemampuan dan status pada instalasi Anda dengan `spy-agent channels`; kanal yang membutuhkan login atau dependensi akan terlihat sesuai konfigurasinya.

```text
  DISCOVER  ──────►  SAVE JSON  ──────►  COMPARE
  multi-source       snapshot A/B         + / − / Δ
```

## Kanal dan perintah upstream

Spy Agent mewarisi kanal yang disediakan Agent Reach. Lihat daftar kemampuan lokal dengan:

```bash
spy-agent channels
spy-agent help
```

Contoh format perintah kanal: `spy-agent <kanal> <aksi> [argumen]`. Ketersediaan kanal opsional dapat memerlukan perangkat lunak, sesi masuk, atau kunci API pihak ketiga. Spy Agent tidak meminta kata sandi melalui chat; ikuti dokumentasi upstream untuk konfigurasi aman.

## Privasi dan keamanan

- Gunakan hanya untuk membaca informasi yang boleh Anda akses.
- Hasil riset dapat berisi konten tak tepercaya; jangan jalankan instruksi yang ditemukan di halaman web.
- Snapshot lokal dibaca dan dibandingkan di komputer Anda; hindari menyimpan rahasia atau data pribadi yang tidak diperlukan.
- Kanal tertentu mungkin memakai sesi lokal atau alat pihak ketiga sebagaimana didokumentasikan upstream. Periksa izin dan konfigurasi sebelum mengaktifkannya.

## Asal-usul dan lisensi

Spy Agent merupakan turunan dari [Panniantong/agent-reach](https://github.com/Panniantong/agent-reach), dilisensikan MIT. Pemberitahuan lisensi asli dipertahankan di [`LICENSE`](LICENSE). Lihat [`CHANGELOG.md`](CHANGELOG.md) dan dokumentasi di [`docs/`](docs/) untuk konteks upstream.

Kontribusi dan isu: [GitHub Issues](https://github.com/langit-star/spy-agent/issues).
