# 🎓 StudyBuddy AI — Asisten Belajar Cerdas Berbasis Materi

**StudyBuddy AI** adalah aplikasi web asisten belajar berbasis AI yang membantu pelajar SMA/SMK, mahasiswa, dan pembelajar mandiri mengubah kebiasaan membaca pasif menjadi **latihan aktif** dari materi belajar mereka sendiri.

Proyek ini dibuat untuk hackathon **"Build Your First AI App 2026"** di Devpost (kategori **AI Study Assistants**) dengan stack **100% tier gratis** oleh **budi-dev26**.

---

## ✨ Fitur Utama (Versi 1)

1. **Panel Sumber Kanan (Simpan Banyak Sumber · 1 Sumber Aktif per Analisis)**
   - Mendukung penyimpanan hingga 10 sumber per sesi lewat modal **Tambahkan sumber**: file **PDF berbasis teks** (`pypdf`), file **TXT/MD**, **tautan situs web publik**, **video YouTube** (`youtube-transcript-api`), **file audio/video singkat** (`.mp3`, `.wav`, `.m4a`, `.mp4`, `.webm`, maks. 12 MB via AI multimodal gratis), maupun **teks yang disalin**.
   - Dilengkapi seleksi **maksimal 1 sumber aktif** dalam satu waktu (otomatis berganti saat mencentang sumber lain) agar fokus dan batas token gratis tetap optimal, deteksi PDF hasil scan/terkunci, proteksi URL privat, serta pemotongan teks aman hingga batas token gratis.
2. **📝 Ringkasan Catatan, Audio & Video Generator**
   - 3 pilihan gaya: **Ringkas**, **Mendalam**, dan **Siap Ujian**.
   - Format keluaran tetap: **Intisari Utama**, **Poin-Poin Penting**, dan **Istilah Kunci** (berbasis materi unggahan / anti-halusinasi).
   - Dilengkapi tombol **Dengarkan audio** (narasi voice over Neural Bahasa Indonesia Gadis/Ardi via `edge-tts` + unduh `.mp3`), **Buat video** (video **Hi-Bit Pixel Art 540p 30 FPS `.mp4`** yang digerakkan skrip explainer tersembunyi dengan ilustrasi animasi sesuai topik materi — seperti jantung berdetak + EKG, daun fotosintesis + O2, paru-paru bernapas, DNA berputar, sinapsis otak, atom, tata surya, listrik, AI, dan grafik — 6 panggung visual berbeda, transisi piksel dinamis, dan audio yang diselaraskan ke timeline skrip), serta tombol unduh `.md`.
3. **🎯 Kuis Latihan Interaktif**
   - Pengaturan jumlah soal (**3–10 soal**) dan tingkat kesulitan (**Mudah**, **Sedang**, **Sulit**).
   - Keluaran **JSON terstruktur** dari AI lengkap dengan pembersihan markdown & mekanisme fallback.
   - Pengerjaan langsung di halaman, penilaian skor otomatis, serta pembahasan lengkap tiap soal.
4. **💡 Penjelas Konsep Sulit**
   - Penjelasan istilah/topik dengan 3 gaya: **Analogi Pemula**, **Langkah demi Langkah**, dan **Contoh Nyata**.
   - Opsi menjadikan materi unggahan sebagai konteks utama dan riwayat tanya-jawab selama sesi berjalan (`st.session_state`).
5. **🗂️ Sidebar Histori Rapi, Tema Terang/Gelap, & Cache Anti-Render Ulang**
   - Mendukung **Tema Terang & Tema Gelap** lewat konfigurasi ganda `.streamlit/config.toml`, tombol **Mode terang / Mode gelap** 1 klik di header, serta logo adaptif (`assets/logo.png` & `assets/logo_dark.png`).
   - Panel kiri dapat dibuka/tutup dengan rapi tanpa menutupi area utama, menampilkan tombol **Percakapan baru** serta daftar riwayat sesi belajar.
   - Seluruh sumber, ringkasan, audio `.mp3`, video `.mp4`, storyboard, kuis + jawaban/skor, serta tanya-jawab konsep tersimpan otomatis di *workspace cache* terisolasi per browser dan dipulihkan seketika saat berpindah histori maupun saat halaman dimuat ulang (F5), sehingga tidak perlu *generate* atau *render* ulang.
   - Pengaturan tema, penyedia AI, model, serta **API key lepas-pasang** (ganti, lepas sementara, atau kembalikan ke kunci bawaan) berada di tombol **Penyedia & Model** pada bagian bawah sidebar.

### Batasan Lingkup
Untuk menjaga stabilitas demo dan 100% gratis, aplikasi sengaja **tidak** menyertakan:
- Sistem login / akun pengguna
- Database permanen (data disimpan sementara di `st.session_state`)
- OCR untuk PDF hasil scan/foto

---

## 🛠️ Stack Teknologi (100% Gratis)

- **Bahasa:** Python 3.10+
- **Antarmuka Web:** [Streamlit](https://streamlit.io/)
- **Pembaca PDF, Media & Video Generator:** [pypdf](https://pypi.org/project/pypdf/), [youtube-transcript-api](https://pypi.org/project/youtube-transcript-api/), [edge-tts](https://pypi.org/project/edge-tts/), [gTTS](https://pypi.org/project/gTTS/), [Pillow](https://pypi.org/project/Pillow/), dan [imageio-ffmpeg](https://pypi.org/project/imageio-ffmpeg/)
- **AI SDK & Provider Gratis:**
  - SDK resmi [`openai`](https://pypi.org/project/openai/) (kompatibel lintas provider + auto-fallback model)
  - **Utama (Default):** **OpenRouter** (`openrouter/free` sebagai auto-router model gratis, plus cadangan `nvidia/nemotron-3.5-lightning:free`, `google/gemma-4-26b-a4b-it:free`, `google/gemma-4-31b-it:free`)
  - **Cadangan di Sidebar:** **Groq** (`llama-3.3-70b-versatile`, `llama-3.1-8b-instant`)
- **Hosting:** [Streamlit Community Cloud](https://share.streamlit.io/)

---

## 📁 Struktur Proyek

```text
studybuddy-ai/
├── .streamlit/
│   └── config.toml     # Konfigurasi tema ganda (terang & gelap) serta tipografi selaras logo
├── assets/
│   ├── fonts/          # Font Plus Jakarta Sans (ExtraBold & SemiBold) untuk motion grafis
│   ├── logo.png        # Logo utama StudyBuddy AI mode terang (latar transparan)
│   ├── logo_dark.png   # Logo adaptif StudyBuddy AI untuk mode gelap (latar transparan)
│   └── icon.png        # Ikon aplikasi untuk favicon tab & sidebar terlipat
├── app.py              # Kode utama aplikasi Streamlit StudyBuddy AI
├── requirements.txt    # Daftar library Python yang dibutuhkan
├── .gitignore          # Daftar file rahasia & sementara yang tidak ikut diunggah ke GitHub
└── README.md           # Dokumentasi proyek & panduan instalasi/deploy
```

---

## 💻 Cara Menjalankan di Laptop Lokal (Windows 11)

### 1. Siapkan Python 3.10+
Unduh dan pasang **Python 3.10 atau lebih baru** dari [python.org](https://www.python.org/downloads/windows/). Saat instalasi, **wajib centang** `"Add python.exe to PATH"`.

### 2. Buat API Key Gratis di OpenRouter
1. Buka `https://openrouter.ai/keys` -> login dengan akun **Google**, **GitHub**, atau **Email**.
2. Klik **Create Key** -> beri nama `StudyBuddy-AI` -> klik **Create** -> salin API key (`sk-or-...`).
3. *(Penting untuk pengguna baru)*: Buka `https://openrouter.ai/settings/privacy` dan pastikan opsi **Enable free endpoints that may publish prompts** dalam kondisi aktif.

*(Opsional: Untuk cadangan, bisa membuat API Key gratis di `https://console.groq.com/keys`).*

### 3. Siapkan Folder & Virtual Environment
Buka **PowerShell** di dalam folder proyek (`d:\AI APP`), lalu jalankan perintah berikut satu per satu:

```powershell
# 1. Buat virtual environment agar library tidak bentrok dengan proyek lain
python -m venv .venv

# 2. Aktifkan virtual environment
.\.venv\Scripts\Activate.ps1

# 3. Pasang seluruh library yang dibutuhkan
pip install -r requirements.txt
```

> **Catatan Windows 11:** Jika muncul error `running scripts is disabled on this system` saat mengaktifkan `.venv`, jalankan perintah ini sekali saja di PowerShell:
> `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser`

### 4. Atur API Key Secara Aman (Pilih Salah Satu Cara)
- **Cara A (Direkomendasikan untuk Lokal) — Buat file `.streamlit/secrets.toml`:**
  Buat folder `.streamlit` lalu buat file `secrets.toml` di dalamnya berisi:
  ```toml
  OPENROUTER_API_KEY = "MASUKKAN_OPENROUTER_API_KEY_KAMU_DI_SINI"
  ```
  *(File `.streamlit/secrets.toml` sudah tercantum di `.gitignore` sehingga aman dan tidak akan ikut terunggah ke GitHub).*
- **Cara B — Input Langsung di Sidebar:**
  Langsung jalankan aplikasi dan tempel API key pada kolom password di sidebar kiri saat uji coba lokal.

### 5. Jalankan Aplikasi
```powershell
streamlit run app.py
```
Browser akan otomatis terbuka di `http://localhost:8501`.

---

## 🚀 Cara Deploy Gratis ke Streamlit Community Cloud

1. **Unggah Proyek ke GitHub (`budi-dev26`)**
   - Buat repository baru di GitHub, misalnya `studybuddy-ai`.
   - Pastikan file `.gitignore` ada di folder proyek agar file rahasia tidak ikut terunggah.
   - Jalankan di PowerShell:
     ```powershell
     git init
     git add .
     git commit -m "Rilis awal StudyBuddy AI V1"
     git branch -M main
     git remote add origin https://github.com/budi-dev26/studybuddy-ai.git
     git push -u origin main
     ```
2. **Deploy di Streamlit Community Cloud**
   - Buka [share.streamlit.io](https://share.streamlit.io/) dan masuk menggunakan akun GitHub `budi-dev26`.
   - Klik **Create app** -> pilih repository `budi-dev26/studybuddy-ai`, branch `main`, dan main file path `app.py`.
   - Sebelum klik Deploy, buka **Advanced settings...** -> bagian **Secrets**, lalu isi:
     ```toml
     OPENROUTER_API_KEY = "MASUKKAN_OPENROUTER_API_KEY_KAMU_DI_SINI"
     ```
     *(Jika memilih memakai Groq, isi `GROQ_API_KEY = "gsk_..."`).*
   - Klik **Deploy!** dan tunggu proses selesai hingga tautan publik siap dibagikan ke Devpost.

---

## 🔒 Catatan Keamanan
- Jangan pernah menuliskan API key secara langsung di dalam `app.py` atau file apa pun yang di-commit ke GitHub.
- Selalu gunakan **Secrets** di Streamlit Community Cloud saat aplikasi dipublikasikan.
