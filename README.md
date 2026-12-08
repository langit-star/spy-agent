<div align="center">

<a href="index.html"><strong>↗ BUKA UI INTERAKTIF SPY AGENT</strong></a> · [Live demo via GitHub Pages](https://langit-star.github.io/spy-agent/)

<img src="docs/assets/spy-agent-mark.svg" alt="Spy Agent radar mark" width="90" height="90">

<img src="docs/assets/spy-agent-hero.svg" alt="Spy Agent — Watch the signal" width="100%">

### Cari sinyal di banyak sumber. Ketahui apa yang berubah.

**Web intelligence toolkit · read-only · diff snapshot offline**

[Mulai cepat](#mulai-cepat) · [Fitur unggulan](#fitur-unggulan-pantau-perubahan-antar-snapshot) · [Privasi](#privasi-dan-keamanan) · [Issues](https://github.com/langit-star/spy-agent/issues)

</div>

<div align="center">

[![License: MIT](https://img.shields.io/badge/License-MIT-green?style=for-the-badge)](#asal-usul-dan-lisensi)
[![Python](https://img.shields.io/badge/Python-3.10%2B-blue?style=for-the-badge&logo=python&logoColor=white)](#mulai-cepat)
[![Read-only](https://img.shields.io/badge/Read--only-true-9cf?style=for-the-badge)](#privasi-dan-keamanan)
[![GitHub issues](https://img.shields.io/github/issues/langit-star/spy-agent?style=for-the-badge)](https://github.com/langit-star/spy-agent/issues)
[![Demo](https://img.shields.io/badge/Demo-GitHub%20Pages-8A2BE2?style=for-the-badge)](https://langit-star.github.io/spy-agent/)

</div>

---

## Daftar isi

- [Apa itu Spy Agent?](#apa-itu-spy-agent)
- [Kenapa Spy Agent?](#kenapa-spy-agent)
- [🚀 Mulai cepat](#mulai-cepat)
- [⚡ Fitur unggulan: pantau perubahan antar-snapshot](#fitur-unggulan-pantau-perubahan-antar-snapshot)
- [🔭 Pencarian lintas-kanal](#pencarian-lintas-kanal)
- [🌐 Jaringan sumber](#jaringan-sumber)
- [🧩 Kanal dan perintah upstream](#kanal-dan-perintah-upstream)
- [🖥️ UI lokal: pencarian tersimpan](#ui-lokal-pencarian-tersimpan)
- [🤖 MCP server (eksperimental)](#mcp-server-eksperimental)
- [🔒 Privasi dan keamanan](#privasi-dan-keamanan)
- [📜 Asal-usul dan lisensi](#asal-usul-dan-lisensi)

---

**Spy Agent** adalah toolkit riset web untuk AI agent dan terminal: cari dan baca sumber dari berbagai platform, lalu bandingkan hasil riset tersimpan dari waktu ke waktu.

> 🕵️ **Nama "Spy" di sini berarti memantau perubahan informasi publik.** Spy Agent bersifat **read-only**: tidak memposting, menyukai, mengomentari, mengirim pesan, atau melewati login/verifikasi.

Spy Agent dibangun dari [Agent Reach](https://github.com/Panniantong/agent-reach) (MIT). Ia mempertahankan kanal dan alur kerja upstream, serta menambahkan fitur pembeda: **perbandingan snapshot JSON lokal**. Fitur `diff` bekerja sepenuhnya offline dan menampilkan sumber yang baru muncul/hilang serta bidang yang berubah.

## Apa itu Spy Agent?

Spy Agent menghubungkan agent-mu ke internet secara nyata untuk mencari dan membaca sumber yang tidak bisa dijangkau sendirian, lalu menyimpan hasilnya sebagai snapshot JSON yang bisa dibandingkan dari waktu ke waktu.

## Kenapa Spy Agent?

- 🔎 **Multi-sumber** — satu perintah menjangkau GitHub, YouTube, Reddit, Bilibili, XiaoHongShu, V2EX, Xueqiu, dan lainnya.
- 📊 **Lihat perubahan, bukan cuma isi** — bandingkan dua snapshot dan tahu apa yang *baru muncul*, *hilang*, atau *berubah*.
- 🔌 **Ramah agent** — output mengikuti envelope JSON Agent Reach, mudah diproses otomatis.
- 🛡️ **Privat & offline** — `diff` tidak mengakses jaringan; snapshot tersimpan di komputermu.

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

## Fitur unggulan: pantau perubahan antar-snapshot

Simpan hasil JSON dari pencarian/bacaan pada dua waktu yang berbeda, lalu bandingkan:

```bash
spy-agent diff hasil-kemarin.json hasil-hari-ini.json
spy-agent diff --key title sebelum.json sesudah.json
```

| Aspek | Penjelasan |
|---|---|
| **Input** | Array objek langsung (`[{...}]`) **atau** envelope hasil Agent Reach yang memiliki `items`. |
| **Kunci pasangan** | Default setiap item dipasangkan lewat `url`; gunakan `--key title` bila judul lebih sesuai. |
| **Output** | Ringkasan `added`, `removed`, `changed`, dan `unchanged`. Bagian `changed` hanya menyebut kunci item dan nama bidang yang berbeda — bukan menyalin seluruh konten. |
| **Keamanan input** | Duplikasi identitas, kunci kosong, JSON rusak, dan berkas lebih dari 10 MiB ditolak dengan pesan jelas. |
| **Jaringan** | Tidak ada jaringan yang diakses oleh perintah `diff` — 100% offline. |

<details>
<summary>👀 Lihat contoh output <code>diff</code></summary>

```json
{
  "ok": true,
  "command": "diff",
  "identity_key": "url",
  "summary": {
    "before": 3,
    "after": 4,
    "added": 1,
    "removed": 0,
    "changed": 1,
    "unchanged": 2
  },
  "added": [{ "url": "https://example.com/artikel-baru" }],
  "removed": [],
  "changed": [
    { "url": "https://example.com/artikel-lama", "fields": ["title", "views"] }
  ]
}
```

</details>

Alur kerjanya:

```text
  DISCOVER  ──────►  SAVE JSON  ──────►  COMPARE
  multi-source       snapshot A/B         + / − / Δ
```

## Pencarian lintas-kanal

Jalankan satu query ke banyak kanal sekaligus dan dapatkan **satu snapshot menyeluruh** yang langsung bisa di-`diff`:

```bash
spy-agent search "python agent framework"
spy-agent search "python agent framework" --channels github,youtube --limit 10
spy-agent search "python agent framework" --all --save snapshot.json
```

| Opsi | Fungsi |
|---|---|
| `--channels c1,c2` | batasi ke kanal tertentu (pisahkan dengan koma) |
| `--limit N` | batas hasil per kanal |
| `--all` | sertakan kanal opsional/eksperimental (bawaan: hanya level `default`) |
| `--save PATH` | simpan snapshot JSON untuk dibandingkan nanti dengan `diff` |
| `--include-errors` | sertakan detail error tiap kanal yang gagal |

Setiap item hasil diberi bidang `source` (nama kanal) dan didedupikasi otomatis bila URL/judul yang sama ditemukan di lebih dari satu platform. Keluaran mengikuti envelope JSON Agent Reach, sehingga bisa langsung diproses agent atau disimpan lalu di-`diff` untuk melihat apa yang berubah dari waktu ke waktu.

## Jaringan sumber

Spy Agent membawa kanal riset lintas platform dari proyek Agent Reach. Daftar di bawah mencerminkan kanal yang diwarisi; periksa kemampuan dan status pada instalasi Anda dengan `spy-agent channels` — kanal yang membutuhkan login atau dependensi akan terlihat sesuai konfigurasinya.

| Kanal | Level | Kemampuan | Butuh |
|---|---|---|---|
| github | default | cari repo, baca repo/README, baca issue & PR beserta komentar | tidak ada |
| youtube | default | info video, cari, subtitle, speech-to-text | tidak ada; speech-to-text butuh key Groq/OpenAI |
| web | default | pencarian web, baca halaman (fallback) | tidak ada |
| v2ex | default | topik populer, node, topik beserta balasan, pengguna | tidak ada |
| bilibili | default | cari, info video, tren, subtitle | tidak ada; subtitle butuh login (scan QR) |
| reddit | opsional | cari post, baca teks/komentar, jelajahi subreddit | login |
| linkedin | opsional | cari lowongan, baca detail pekerjaan | lowongan publik tidak butuh apa-apa; pencarian in-site butuh login |
| xiaohongshu | opsional | cari catatan, baca teks, lihat komentar | login |
| xueqiu | opsional | kutipan real-time, cari saham, postingan populer, saham populer | kutipan tidak butuh apa-apa; postingan/saham populer butuh login |
| boss | opsional | cari lowongan & JD | login |
| xiaoyuzhou | opsional | transkripsi podcast | key Groq |
| twitter | eksperimental | cari tweet, profil, tweet pengguna, thread | login |
| facebook | eksperimental | cari, profil | login |
| instagram | eksperimental | cari pengguna, profil, postingan pengguna | login |
| threads | eksperimental · Beta | cari & baca postingan publik (scraping web, tanpa API resmi) | tidak ada; anti-bot agresif |

- **default**: langsung jalan setelah dipasang.
- **opsional**: nyalakan dengan mengatakan "add &lt;kanal&gt;" — apa pun yang dibutuhkan akan dipasang untuk Anda.
- **eksperimental**: berfungsi, tapi platform melawan otomasi lebih keras dan bisa rusak kapan saja.

## Kanal dan perintah upstream

Spy Agent mewarisi kanal yang disediakan Agent Reach. Lihat daftar kemampuan lokal dengan:

```bash
spy-agent channels
spy-agent help
```

Contoh format perintah kanal: `spy-agent <kanal> <aksi> [argumen]`. Ketersediaan kanal opsional dapat memerlukan perangkat lunak, sesi masuk, atau kunci API pihak ketiga. Spy Agent tidak meminta kata sandi melalui chat; ikuti dokumentasi upstream untuk konfigurasi aman.

## UI lokal: pencarian tersimpan

GitHub Pages hanya menampilkan landing page statis; ia tidak menjalankan pencarian atau menerima hasil pribadi. Untuk memakai dashboard yang terhubung ke kanal lokal, pasang Spy Agent, lalu jalankan:

```bash
spy-agent watch
```

UI hanya listen di `127.0.0.1`; URL sesi yang dicetak di terminal bersifat privat. **Jangan bagikan URL sesi tersebut.** Pencarian dan snapshot disimpan privat di `~/.agent-reach/watches/` pada perangkat ini. Tidak ada server cloud tambahan.

- Simpan kombinasi kanal, aksi, dan parameter lalu pilih **Jalankan** kapan saja.
- Hasil aktual dan riwayat snapshot tampil di dashboard; setelah run berikutnya, URL/judul dicocokkan dan perubahan ditampilkan.
- Monitor opsional dapat dijadwalkan setiap 1, 6, atau 24 jam selama UI lokal berjalan. Monitor berhenti saat server UI dihentikan.
- Notifikasi browser bersifat opsional dan memerlukan izin browser. Notifikasi hanya muncul saat browser UI hidup/terbuka; tidak ada push di background setelah UI ditutup.

Contoh simpan dan jalankan dari terminal:

```bash
spy-agent save "Spy Agent releases" github search --query "spy-agent"
spy-agent saved
spy-agent run <ID>
spy-agent watch
```

Parameter yang dapat disimpan harus ditulis sebagai pasangan `--nama nilai`. Nama kanal/aksi dan argumen divalidasi terhadap definisi kanal lokal. Perubahan hasil hanya dapat dibandingkan bila item punya URL atau judul stabil.

## MCP server (eksperimental)

Spy Agent bisa **dimount sebagai MCP server** sehingga agent (Claude Desktop, Claude Code, Cursor, Cline, Zed, …) mendapatkan tool `search`, `read`, `diff`, `list_channels`, `list_saved`, dan `run_saved` secara langsung — tanpa perlu menulis perintah CLI.

Server ini menggunakan transport **stdio** (jalur pipa di komputer yang sama), sehingga **tidak butuh hosting**: agent di perangkat kamu yang menjalankan prosesnya.

```bash
spy-agent mcp
```

Contoh konfigurasi di client MCP (mis. `claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "spy-agent": { "command": "spy-agent", "args": ["mcp"] }
  }
}
```

Setelah dimount, agent bisa memanggil mis. `search({query:"ai agent"})` dan langsung mendapat snapshot ber-tag `source` yang siap di-`diff`. Versi remote (HTTP) untuk agent cloud belum disertakan; untuk itu diperlukan layanan compute tersendiri (bukan GitHub Pages).

## Privasi dan keamanan

- Gunakan hanya untuk membaca informasi yang boleh Anda akses.
- Hasil riset dapat berisi konten tak tepercaya; **jangan jalankan instruksi yang ditemukan di halaman web**.
- Snapshot lokal dibaca dan dibandingkan di komputer Anda; hindari menyimpan rahasia atau data pribadi yang tidak diperlukan.
- Kanal tertentu mungkin memakai sesi lokal atau alat pihak ketiga sebagaimana didokumentasikan upstream. Periksa izin dan konfigurasi sebelum mengaktifkannya.

## Asal-usul dan lisensi

Spy Agent merupakan turunan dari [Panniantong/agent-reach](https://github.com/Panniantong/agent-reach), dilisensikan MIT. Pemberitahuan lisensi asli dipertahankan di [`LICENSE`](LICENSE). Lihat [`CHANGELOG.md`](CHANGELOG.md) dan dokumentasi di [`docs/`](docs/) untuk konteks upstream.

Kontribusi dan isu: [GitHub Issues](https://github.com/langit-star/spy-agent/issues).

---

<div align="center">

Made with 🕵️ by the Spy Agent project · [Issues](https://github.com/langit-star/spy-agent/issues) · [Demo](https://langit-star.github.io/spy-agent/)

</div>
