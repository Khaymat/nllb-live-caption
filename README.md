# NLLB-200 Live Caption (Windows CPU)

Aplikasi desktop live caption dan terjemahan real-time berbasis **Faster-Whisper (INT8)** dan **Meta NLLB-200 distilled 600M (INT8)** lewat **CTranslate2**. Dirancang untuk Windows tanpa GPU NVIDIA dan tanpa PyTorch.

Cocok untuk menonton YouTube, Twitch, Netflix, VLC, anime, atau siaran langsung yang tidak menyediakan subtitle bawaan.

## Arsitektur Pipeline

```text
Audio Sistem Windows (WASAPI Loopback / PyAudioWPatch)
        |
        v
Resampler 16 kHz Mono Float32 (anti-aliasing)
        |
        v
Streaming VAD Segmenter (pre-roll, cut hening, split micro-pause, timeout flush)
        |
        v
Faster-Whisper INT8 CPU (Silero VAD + filter halusinasi)
        |
        v
NLLB-200 distilled 600M INT8 CPU (202 bahasa FLORES-200 + cache LRU 512)
        |
        v
Overlay Transparan Always-on-Top Click-Through (PySide6)
```

- **WASAPI Loopback**: menangkap output speaker/headset Windows tanpa kabel virtual.
- **VAD Timeout Flush**: mencegah kalimat terakhir tersangkut saat WASAPI menghentikan callback ketika audio hening.
- **Antrean Terbatas**: otomatis melewati segmen lama jika antrean penuh agar subtitle tidak tertinggal dari siaran.
- **Tanpa PyTorch**: kedua model berjalan di CTranslate2 INT8 sehingga instalasi lebih kecil dan hemat RAM.

## Fitur Utama

- Tangkap audio sistem Windows (`WASAPI Loopback`) atau mikrofon.
- 202 bahasa target NLLB-200 (default `ind_Latn` / Bahasa Indonesia) dengan dropdown pencarian.
- Auto-detect bahasa sumber Whisper atau kunci manual ke bahasa tertentu.
- Overlay transparan *always-on-top*, bisa digeser/diubah ukuran, dan mendukung mode tembus klik (`WS_EX_TRANSPARENT`).
- Tes cepat teks NLLB-200 tanpa audio dan mode uji file `.wav`.
- Ekspor transkrip ke clipboard, `.srt`, atau `.txt`.
- Ikon System Tray (`CC`) untuk menyembunyikan panel kontrol saat menonton.
- *Hot-update* pengaturan bahasa, tampilan overlay, VAD, dan beam size saat live berjalan.

## Persyaratan Sistem

- **OS**: Windows 10 / 11 (64-bit).
- **Python**: 3.10 sampai 3.13 (64-bit), dengan opsi `Add python.exe to PATH` aktif.
- **RAM**: minimal 4 GB kosong (rekomendasi 8 GB+).
- **Disk**: sekitar 1 GB untuk dependensi Python dan cache model.
- **Internet**: diperlukan sekali saat unduhan model pertama kali.

## Instalasi & Menjalankan

### 1. Unduh Proyek

Clone via Git:

```bash
git clone https://github.com/Khaymat/nllb-live-caption.git
cd nllb-live-caption
```

Atau unduh ZIP langsung dari GitHub lalu ekstrak.

### 2. Instal Dependensi

Klik dua kali `setup_windows.bat`. Script ini akan:
1. Memeriksa Python 3.10+.
2. Membuat virtual environment `.venv`.
3. Memasang paket dari `requirements.txt`.
4. Memverifikasi import `ctranslate2`, `faster_whisper`, `sentencepiece`, `PySide6`, dan `pyaudiowpatch`.

Instalasi manual (opsional):

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 3. Jalankan Aplikasi

- **`run_windows.bat`**: menjalankan aplikasi tanpa jendela CMD (pemakaian normal).
- **`run_windows_console.bat`**: menjalankan dengan jendela CMD (untuk melihat log/error).

### 4. Unduhan Model Pertama Kali

Saat pertama kali menekan **Mulai Live Caption**, model diunduh otomatis ke `%USERPROFILE%\.cache\huggingface\hub\`:

| Model | Repo Hugging Face | Perkiraan Ukuran |
|---|---|---|
| NLLB-200 distilled 600M INT8 | `mijuanlo/nllb-200-distilled-600M-ct2-int8` | ~600 MB |
| Fallback NLLB-200 INT8 | `mydubber-org/nllb-200-distilled-600M-ct2-int8` | ~600 MB |
| Faster-Whisper `base` (default) | otomatis oleh `faster-whisper` | ~145 MB |

Jika repo utama NLLB gagal diakses, aplikasi otomatis mencoba repo fallback.

## Cara Pakai Saat Streaming

1. Putar video/stream (YouTube, Twitch, Netflix, VLC, dll.).
2. Pilih **Bahasa Sumber (Audio)**: `Auto-Detect` atau kunci ke bahasa spesifik (mis. `en`, `ja`, `ko`).
3. Pilih **Bahasa Target (NLLB-200)**: default `Indonesian (Bahasa Indonesia) | ind_Latn`.
4. Biarkan **Perangkat Audio** pada `Audio Sistem Default (WASAPI Loopback)`.
5. Geser dan ubah ukuran kotak overlay ke posisi yang nyaman.
6. Klik **Kunci Overlay (Tembus Klik)** agar klik mouse tetap menembus ke video di belakangnya.
7. Klik **Mulai Live Caption**, lalu (opsional) klik **Ke Tray**.

**Catatan Fullscreen:**
- Fullscreen browser (`F11` / tombol fullscreen YouTube, Twitch, Netflix) dan mode **Borderless Windowed** menampilkan overlay normal.
- Mode **Exclusive Fullscreen** pada game/pemutar tertentu dapat menutupi overlay; alihkan ke Borderless Windowed.

## Konfigurasi & Tuning Performa CPU

### Pilihan Model Whisper

| Model | Ukuran | Kapan Dipakai |
|---|---|---|
| `tiny` / `tiny.en` | ~75 MB | Paling cepat, cocok untuk CPU 2 sampai 4 core |
| `base` / `base.en` | ~145 MB | Default, seimbang antara kecepatan dan akurasi |
| `distil-small.en` | ~330 MB | Cepat dan akurat khusus audio Bahasa Inggris |
| `small` | ~480 MB | Lebih akurat untuk Jepang, Korea, Mandarin (CPU 6+ core) |
| `medium` | ~1.5 GB | Akurasi tinggi, tapi berat dan lambat di CPU |

### Parameter Utama (`settings.json` / Tab Performa CPU & Model)

| Key | Default | Fungsi | Hot-Update |
|---|---|---|---|
| `source_lang` | `"auto"` | Kode bahasa Whisper (`auto` atau ISO seperti `en`, `ja`, `ko`) | Ya |
| `target_lang` | `"ind_Latn"` | Kode FLORES-200 target NLLB-200 | Ya |
| `whisper_model` | `"base"` | Ukuran model Faster-Whisper | Restart |
| `cpu_threads` | setengah core (2..6) | Jumlah thread inferensi CPU | Restart |
| `nllb_beam_size` | `2` | `1` tercepat, `2` seimbang, `3..4` lebih akurat | Ya |
| `whisper_beam_size` | `1` | Beam size Whisper (`1` disarankan untuk CPU) | Ya |
| `silence_duration_sec` | `0.45` | Durasi hening untuk memotong kalimat (0.25 sampai 1.50 detik) | Ya |
| `max_chunk_sec` | `4.0` | Durasi maks satu potongan ucapan (2.0 sampai 8.0 detik) | Ya |
| `energy_threshold` | `0.010` | Ambang RMS deteksi suara (0.003 sampai 0.040) | Ya |
| `max_queue_size` | `2` | Batas antrean segmen sebelum segmen tertua dilewati | Ya |
| `auto_clear_sec` | `7.0` | Waktu hapus caption otomatis saat hening (`0` = tidak hapus) | Ya |
| `nllb_repo_id` | `mijuanlo/nllb-200-distilled-600M-ct2-int8` | Repo Hugging Face NLLB-200 CT2 INT8 | Restart |
| `nllb_local_path` | `""` | Path folder model lokal (opsional, mode offline) | Restart |

**Hot-Update**: parameter bertanda `Ya` langsung aktif pada kalimat berikutnya tanpa menghentikan capture. Parameter bertanda `Restart` aktif setelah menekan **Hentikan** lalu **Mulai** lagi.

## Mode Model Lokal (Offline)

Untuk memakai model NLLB-200 dari disk lokal:
1. Siapkan satu folder hasil konversi CTranslate2 INT8 berisi 4 file wajib:
   - `config.json`
   - `model.bin`
   - `sentencepiece.bpe.model`
   - `shared_vocabulary.json`
2. Buka tab **Performa CPU & Model** -> klik **Browse...** pada **Folder Model Lokal**.
3. Pilih folder tersebut, lalu tekan **Mulai Live Caption**.

## Struktur Proyek

```text
nllb-live-caption/
├── main.py                   # Entry point PySide6, dark theme, handler SIGINT
├── requirements.txt          # Dependensi Python (tanpa PyTorch)
├── setup_windows.bat         # Instalasi .venv + verifikasi library Windows
├── run_windows.bat           # Launcher tanpa konsol (pythonw.exe)
├── run_windows_console.bat   # Launcher dengan konsol (debug)
├── app/
│   ├── config.py             # Dataclass AppConfig + baca/tulis settings.json atomik
│   ├── languages.py          # 202 kode FLORES-200 + pemetaan ISO Whisper -> NLLB
│   ├── audio_capture.py      # WASAPI Loopback, sumber WAV, resampler 16 kHz mono
│   ├── vad_segmenter.py      # Energy VAD, pre-roll, split micro-pause, timeout flush
│   ├── asr_engine.py         # Engine Faster-Whisper INT8 CPU + filter halusinasi
│   ├── translator_engine.py  # Engine NLLB-200 600M INT8 CPU + cache LRU
│   ├── pipeline.py           # Orkestrasi thread-safe + ekspor SRT/TXT
│   └── ui/
│       ├── main_window.py    # Panel kontrol, searchable combo, quick test, system tray
│       ├── overlay_window.py # Overlay transparan always-on-top click-through
│       └── styles.py         # Stylesheet QSS tema gelap
└── tests/
    ├── test_languages.py       # Validasi 202 kode dan pemetaan Whisper
    ├── test_audio_and_vad.py   # Uji resampler dan logika VAD
    ├── test_translator_nllb.py # Uji kosakata & inferensi nyata NLLB-200 CPU
    ├── test_pipeline_e2e.py    # Uji end-to-end WAV -> Whisper -> NLLB -> SRT/TXT
    └── test_ui_smoke.py        # Smoke test UI PySide6 (offscreen) dan persistensi config
```

## Menjalankan Pengujian

```bash
pip install pytest
QT_QPA_PLATFORM=offscreen pytest -v tests/
```

Catatan:
- `test_translator_nllb.py` dan `test_pipeline_e2e.py` mengunduh model NLLB-200 INT8 dan Whisper `tiny` saat pertama kali dijalankan.
- `test_pipeline_e2e.py` membutuhkan `espeak-ng` untuk membuat file WAV ucapan uji.
- Tangkap audio `WASAPI Loopback` dan gaya jendela Win32 `WS_EX_TRANSPARENT` hanya berjalan di Windows.

## Troubleshooting

- **VU meter diam / audio tidak masuk** -> Pastikan audio diputar ke perangkat output default Windows.
- **Baru ganti headset atau speaker** -> Tekan **Hentikan**, klik **Refresh**, lalu **Mulai Live Caption** lagi.
- **Caption terasa lambat / CPU tinggi** -> Gunakan Whisper `tiny` atau `tiny.en`, kunci **Bahasa Sumber** (bukan `Auto-Detect`), dan set `nllb_beam_size` ke `1`.
- **Kalimat sering terpotong di tengah** -> Naikkan `silence_duration_sec` ke `0.65` sampai `0.85` detik.
- **Overlay tidak terlihat di atas game/video** -> Pastikan mode tampilan aplikasi adalah Borderless Windowed atau fullscreen browser, bukan Exclusive Fullscreen.
- **Error `PyAudioWPatch` saat instalasi** -> Pastikan Python 64-bit versi 3.10 sampai 3.13, lalu jalankan ulang `setup_windows.bat`.
- **Gagal unduh model dari Hugging Face** -> Periksa koneksi/firewall, atau gunakan folder model lokal lewat `nllb_local_path`.

## Lisensi

- Kode aplikasi: bebas digunakan untuk kebutuhan pribadi dan belajar.
- Bobot model **NLLB-200** (Meta AI) dan hasil konversi CTranslate2 INT8-nya tunduk pada lisensi **CC-BY-NC-4.0** (non-komersial).
