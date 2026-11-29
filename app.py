"""
StudyBuddy AI - Asisten Belajar AI Berbasis Materi
Proyek Hackathon: Build Your First AI App 2026 (Devpost - AI Study Assistants)
"""

from datetime import datetime
import json
import os
import re

import streamlit as st
from openai import (
    APIConnectionError,
    APIError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    NotFoundError,
    OpenAI,
    PermissionDeniedError,
    RateLimitError,
)
from pypdf import PdfReader
from pypdf.errors import PdfReadError

# Konfigurasi dasar halaman Streamlit (harus menjadi perintah Streamlit pertama)
st.set_page_config(
    page_title="StudyBuddy AI - Asisten Belajar Cerdas",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ==============================================================================
# KONSTANTA PROVIDER AI & APLIKASI (100% TIER GRATIS)
# ==============================================================================
KONFIGURASI_PROVIDER = {
    "OpenRouter (Gratis - Rekomendasi)": {
        "base_url": "https://openrouter.ai/api/v1",
        "env_keys": ("OPENROUTER_API_KEY",),
        "secret_key": "OPENROUTER_API_KEY",
        "models": [
            "openrouter/free",
            "nvidia/nemotron-3.5-lightning:free",
            "google/gemma-4-26b-a4b-it:free",
            "google/gemma-4-31b-it:free",
            "baidu/ernie-5.5-flash-preview:free",
        ],
        "default_model": "openrouter/free",
        "label_kunci": "OpenRouter API Key",
        "placeholder_kunci": "Tempel API key sk-or-...",
        "tautan_kunci": "https://openrouter.ai/keys",
        "info_kunci": "Gratis tanpa kartu kredit. Model openrouter/free otomatis memilih server gratis yang tidak sibuk.",
    },
    "Groq (Cadangan Gratis & Cepat)": {
        "base_url": "https://api.groq.com/openai/v1",
        "env_keys": ("GROQ_API_KEY",),
        "secret_key": "GROQ_API_KEY",
        "models": [
            "llama-3.3-70b-versatile",
            "llama-3.1-8b-instant",
        ],
        "default_model": "llama-3.3-70b-versatile",
        "label_kunci": "Groq API Key",
        "placeholder_kunci": "Tempel API key gsk_...",
        "tautan_kunci": "https://console.groq.com/keys",
        "info_kunci": "Daftar gratis di Groq Console lalu buat API Key baru tanpa kartu kredit.",
    },
}

DAFTAR_PROVIDER = list(KONFIGURASI_PROVIDER.keys())

# Batas aman panjang materi agar tetap hemat token & stabil di kuota gratis (mis. limit 8K token input)
MAX_MATERIAL_CHARS = 15000
# Batas minimal karakter agar PDF dianggap memiliki lapisan teks (bukan hasil scan)
MIN_PDF_TEXT_CHARS = 30


# ==============================================================================
# MANAJEMEN SESSION STATE
# ==============================================================================
def inisialisasi_session_state() -> None:
    """Menyiapkan nilai awal di st.session_state agar data tidak hilang saat tombol diklik."""
    nilai_awal = {
        # Tab 1: Ringkasan Catatan
        "ringkasan_hasil": None,
        "ringkasan_gaya": None,
        "ringkasan_waktu": None,
        # Tab 2: Kuis Latihan Interaktif
        "kuis_data": None,
        "kuis_raw_fallback": None,
        "kuis_jawaban_user": {},
        "kuis_sudah_dinilai": False,
        "kuis_id": 0,
        "kuis_pengaturan": {},
        # Tab 3: Penjelas Konsep Sulit
        "riwayat_konsep": [],
        # Cache ekstraksi PDF agar tidak membaca ulang file yang sama di setiap rerun
        "pdf_cache_key": None,
        "pdf_cache_result": None,
    }
    for kunci, nilai in nilai_awal.items():
        if kunci not in st.session_state:
            st.session_state[kunci] = nilai


def reset_sesi_belajar() -> None:
    """Menghapus hasil ringkasan, kuis, dan riwayat tanya-jawab di sesi aktif."""
    st.session_state["ringkasan_hasil"] = None
    st.session_state["ringkasan_gaya"] = None
    st.session_state["ringkasan_waktu"] = None
    st.session_state["kuis_data"] = None
    st.session_state["kuis_raw_fallback"] = None
    st.session_state["kuis_jawaban_user"] = {}
    st.session_state["kuis_sudah_dinilai"] = False
    st.session_state["kuis_pengaturan"] = {}
    st.session_state["riwayat_konsep"] = []


# ==============================================================================
# PENGAMBILAN API KEY / TOKEN SECARA AMAN
# ==============================================================================
def ambil_api_key_otomatis(nama_provider: str) -> tuple[str, str]:
    """
    Mengambil token/API key secara aman tanpa menuliskannya di dalam kode.
    Urutan prioritas: st.secrets -> environment variable -> kosong (fallback sidebar).
    """
    cfg = KONFIGURASI_PROVIDER[nama_provider]
    secret_key = cfg["secret_key"]

    # 1. Coba ambil dari Streamlit Secrets (untuk Streamlit Community Cloud / secrets.toml lokal)
    try:
        kunci_secrets = st.secrets.get(secret_key, "")
        if isinstance(kunci_secrets, str) and kunci_secrets.strip():
            return kunci_secrets.strip(), f"Streamlit Secrets ({secret_key})"
    except Exception:
        # Normal terjadi di lokal bila folder/file .streamlit/secrets.toml belum dibuat
        pass

    # 2. Coba ambil dari Environment Variable sistem
    for nama_env in cfg["env_keys"]:
        nilai_env = os.environ.get(nama_env, "").strip()
        if nilai_env:
            return nilai_env, f"Environment Variable ({nama_env})"

    return "", "Belum diatur"


def tentukan_provider_awal() -> str:
    """Memilih provider default secara otomatis berdasarkan API key yang sudah tersedia."""
    kunci_openrouter, _ = ambil_api_key_otomatis("OpenRouter (Gratis - Rekomendasi)")
    if kunci_openrouter:
        return "OpenRouter (Gratis - Rekomendasi)"

    kunci_groq, _ = ambil_api_key_otomatis("Groq (Cadangan Gratis & Cepat)")
    if kunci_groq:
        return "Groq (Cadangan Gratis & Cepat)"

    return "OpenRouter (Gratis - Rekomendasi)"


# ==============================================================================
# PEMROSESAN & VALIDASI MATERI BELAJAR
# ==============================================================================
def potong_teks_aman(teks: str, batas: int = MAX_MATERIAL_CHARS) -> tuple[str, bool, int]:
    """
    Merapikan teks dan memotongnya dengan aman jika melebihi batas karakter.
    Pemotongan mencari batas paragraf/kalimat/kata terdekat agar makna kalimat tidak rusak.
    """
    # Rapikan spasi berlebih dan baris kosong bertumpuk
    teks_rapi = re.sub(r"[ \t]+", " ", teks)
    teks_rapi = re.sub(r"\n{3,}", "\n\n", teks_rapi).strip()
    panjang_asli = len(teks_rapi)

    if panjang_asli <= batas:
        return teks_rapi, False, panjang_asli

    potongan = teks_rapi[:batas]
    # Cari titik potong terbaik agar tidak memutus kata di tengah
    titik_potong = max(
        potongan.rfind("\n\n"),
        potongan.rfind(". "),
        potongan.rfind("\n"),
        potongan.rfind(" "),
    )
    if titik_potong > int(batas * 0.6):
        potongan = potongan[:titik_potong].strip()

    return potongan, True, panjang_asli


def ekstrak_teks_pdf(uploaded_file) -> dict:
    """
    Membaca teks dari file PDF berbasis teks menggunakan pypdf.
    Mendeteksi PDF terenkripsi, PDF rusak, dan PDF hasil scan (tanpa lapisan teks).
    """
    cache_key = (uploaded_file.name, uploaded_file.size)
    if st.session_state.get("pdf_cache_key") == cache_key and st.session_state.get("pdf_cache_result"):
        return st.session_state["pdf_cache_result"]

    hasil = {
        "teks": "",
        "total_halaman": 0,
        "halaman_terbaca": 0,
        "is_scan": False,
        "error": None,
    }

    try:
        # Pastikan pointer file berada di awal sebelum dibaca
        uploaded_file.seek(0)
        reader = PdfReader(uploaded_file)

        if reader.is_encrypted:
            hasil["error"] = (
                "File PDF ini terkunci dengan password. Buka kunci PDF terlebih dahulu "
                "atau salin teksnya secara manual ke kotak catatan."
            )
            st.session_state["pdf_cache_key"] = cache_key
            st.session_state["pdf_cache_result"] = hasil
            return hasil

        hasil["total_halaman"] = len(reader.pages)
        kumpulan_teks = []

        for indeks, halaman in enumerate(reader.pages, start=1):
            teks_halaman = (halaman.extract_text() or "").strip()
            if teks_halaman:
                hasil["halaman_terbaca"] += 1
                kumpulan_teks.append(f"[Halaman {indeks}]\n{teks_halaman}")

        teks_gabungan = "\n\n".join(kumpulan_teks).strip()
        hasil["teks"] = teks_gabungan

        # Jika total teks sangat sedikit atau kosong, kemungkinan besar PDF berupa hasil scan/foto
        if len(teks_gabungan) < MIN_PDF_TEXT_CHARS:
            hasil["is_scan"] = True

    except PdfReadError:
        hasil["error"] = (
            "File PDF tidak dapat dibaca atau formatnya rusak. "
            "Coba unggah ulang file PDF lain atau tempel teks catatan secara manual."
        )
    except Exception:
        hasil["error"] = (
            "Terjadi kendala saat memproses file PDF. Pastikan file adalah PDF standar yang valid."
        )

    st.session_state["pdf_cache_key"] = cache_key
    st.session_state["pdf_cache_result"] = hasil
    return hasil


# ==============================================================================
# KOMUNIKASI DENGAN AI API (GITHUB MODELS / GROQ VIA OPENAI SDK)
# ==============================================================================
def _terjemahkan_error_bad_request(err: BadRequestError) -> str:
    """Mengubah BadRequestError menjadi pesan yang mudah dipahami pemula."""
    pesan = str(err).lower()
    if "context" in pesan or "token" in pesan or "too large" in pesan or "length" in pesan:
        return (
            "Materi yang dikirim melebihi batas panjang model gratis. "
            "Coba kurangi sebagian teks atau pilih model lain di sidebar kiri."
        )
    return (
        "Permintaan tidak dapat diproses oleh model saat ini. "
        "Coba ulangi atau pilih model lain di sidebar kiri."
    )


def panggil_ai(
    prompt: str,
    api_key: str,
    provider_name: str,
    model_name: str,
    temperature: float = 0.4,
    json_mode: bool = False,
) -> tuple[bool, str]:
    """
    Memanggil AI API (OpenRouter atau Groq) menggunakan SDK `openai` dengan auto-fallback model.
    Seluruh pemanggilan dibungkus try/except agar aplikasi tetap stabil saat demo.
    Mengembalikan tuple: (sukses: bool, teks_hasil_atau_pesan_error: str).
    """
    if not api_key or not api_key.strip():
        return (
            False,
            "API Key belum tersedia. Masukkan key di sidebar kiri atau atur di Streamlit Secrets.",
        )

    cfg = KONFIGURASI_PROVIDER[provider_name]
    messages = [
        {
            "role": "system",
            "content": (
                "Kamu adalah StudyBuddy AI, asisten belajar Bahasa Indonesia yang akurat, "
                "ramah pemula, dan selalu berpegang teguh pada materi yang diberikan."
            ),
        },
        {"role": "user", "content": prompt},
    ]

    # Header tambahan yang disarankan oleh OpenRouter untuk stabilitas routing
    header_tambahan = None
    if "OpenRouter" in provider_name:
        header_tambahan = {
            "HTTP-Referer": "https://studybuddy-ai.streamlit.app",
            "X-Title": "StudyBuddy AI",
        }

    # Susun daftar percobaan model: model pilihan pengguna + maksimal 2 cadangan otomatis
    kandidat_model = [model_name]
    if "openrouter/free" in cfg["models"] and "openrouter/free" not in kandidat_model:
        kandidat_model.append("openrouter/free")
    for cadangan in cfg["models"]:
        if cadangan not in kandidat_model and len(kandidat_model) < 3:
            kandidat_model.append(cadangan)

    try:
        client = OpenAI(
            base_url=cfg["base_url"],
            api_key=api_key.strip(),
            timeout=60.0,
            default_headers=header_tambahan,
        )

        pesan_terakhir = ""
        for indeks_coba, model_aktif in enumerate(kandidat_model):
            ada_cadangan = indeks_coba < len(kandidat_model) - 1
            argumen = {
                "model": model_aktif,
                "messages": messages,
                "temperature": temperature,
            }
            if json_mode:
                argumen["response_format"] = {"type": "json_object"}

            try:
                try:
                    response = client.chat.completions.create(**argumen)
                except BadRequestError as err:
                    # Fallback jika model tertentu tidak mendukung response_format json_object
                    if json_mode and "response_format" in str(err).lower():
                        argumen.pop("response_format", None)
                        response = client.chat.completions.create(**argumen)
                    else:
                        raise

                if not hasattr(response, "choices"):
                    pesan_terakhir = (
                        f"Server `{provider_name}` mengembalikan respons yang tidak valid. "
                        "Coba pilih provider atau model cadangan di sidebar kiri."
                    )
                    if ada_cadangan:
                        continue
                    return False, pesan_terakhir

                pilihan = getattr(response, "choices", None) or []
                hasil_teks = ""
                if pilihan and getattr(pilihan[0], "message", None):
                    pesan_obj = pilihan[0].message
                    refusal = getattr(pesan_obj, "refusal", None)
                    if refusal:
                        return False, f"Permintaan ditolak oleh kebijakan keamanan model: {refusal}"

                    isi = pesan_obj.content
                    if isinstance(isi, list):
                        # Gabungkan jika SDK mengembalikan daftar blok konten terstruktur
                        hasil_teks = "".join(
                            str(
                                bagian.get("text", "")
                                if isinstance(bagian, dict)
                                else getattr(bagian, "text", "")
                            )
                            for bagian in isi
                        ).strip()
                    else:
                        hasil_teks = (isi or "").strip()

                if hasil_teks:
                    return True, hasil_teks

                pesan_terakhir = (
                    "AI tidak mengembalikan jawaban teks (respons kosong). Coba ubah materi atau ulangi permintaan."
                )
                if ada_cadangan:
                    continue
                return False, pesan_terakhir

            except RateLimitError:
                pesan_terakhir = (
                    "Batas penggunaan gratis (rate limit / kuota) sedang tercapai sementara. "
                    "Tunggu sekitar 1 menit lalu coba lagi, ganti ke model lain, atau pindah provider di sidebar kiri."
                )
                if ada_cadangan:
                    continue
                return False, pesan_terakhir
            except NotFoundError as err:
                if "data policy" in str(err).lower():
                    return (
                        False,
                        "OpenRouter membutuhkan izin privasi untuk model gratis. "
                        "Buka https://openrouter.ai/settings/privacy lalu aktifkan "
                        "**Enable free endpoints that may publish prompts**, setelah itu coba lagi.",
                    )
                pesan_terakhir = (
                    f"Model `{model_aktif}` tidak tersedia pada provider `{provider_name}`. "
                    "Silakan pilih model lain di sidebar kiri."
                )
                if ada_cadangan:
                    continue
                return False, pesan_terakhir
            except APIError as err:
                # Error otentikasi & koneksi langsung ditangani blok luar; error server sementara coba cadangan
                if isinstance(
                    err,
                    (
                        AuthenticationError,
                        PermissionDeniedError,
                        BadRequestError,
                        APIConnectionError,
                        APITimeoutError,
                    ),
                ):
                    raise
                pesan_terakhir = (
                    "Server AI sedang mengalami gangguan sementara. Silakan tunggu beberapa detik lalu coba lagi."
                )
                if ada_cadangan:
                    continue
                return False, pesan_terakhir

        return False, pesan_terakhir or "Permintaan AI belum berhasil diproses. Silakan coba lagi."

    except (AuthenticationError, PermissionDeniedError):
        return (
            False,
            f"API Key untuk `{provider_name}` tidak valid atau belum memiliki akses. "
            "Periksa kembali key kamu di Secrets atau sidebar kiri.",
        )
    except BadRequestError as err:
        return False, _terjemahkan_error_bad_request(err)
    except (APIConnectionError, APITimeoutError, ConnectionError, TimeoutError, OSError):
        return (
            False,
            "Koneksi internet bermasalah atau waktu tunggu habis saat menghubungi server AI. "
            "Periksa jaringan kamu lalu coba lagi.",
        )
    except APIError:
        return (
            False,
            "Server AI sedang mengalami gangguan sementara. Silakan tunggu beberapa detik lalu coba lagi.",
        )
    except Exception:
        return (
            False,
            "Terjadi kendala tak terduga saat memanggil AI. Silakan coba ulang atau ganti model di sidebar.",
        )


# ==============================================================================
# PARSING & VALIDASI JSON KUIS (DENGAN FALLBACK AMAN)
# ==============================================================================
def _ekstrak_huruf_opsi(nilai: object) -> str:
    """Mengambil huruf opsi valid (A/B/C/D) dari string jawaban AI."""
    teks = str(nilai or "").strip().upper()
    if teks in {"A", "B", "C", "D"}:
        return teks
    cocok = re.search(r"\b([ABCD])\b", teks)
    if cocok:
        return cocok.group(1)
    if teks and teks[0] in {"A", "B", "C", "D"}:
        return teks[0]
    return ""


def _normalisasi_pilihan(raw_pilihan: object) -> dict[str, str] | None:
    """Menyeragamkan format pilihan ganda menjadi dictionary {'A': ..., 'B': ..., 'C': ..., 'D': ...}."""
    huruf_wajib = ("A", "B", "C", "D")

    if isinstance(raw_pilihan, dict):
        peta_upper = {str(k).strip().upper(): str(v).strip() for k, v in raw_pilihan.items()}
        if all(h in peta_upper and peta_upper[h] for h in huruf_wajib):
            return {h: peta_upper[h] for h in huruf_wajib}

    if isinstance(raw_pilihan, list) and len(raw_pilihan) >= 4:
        hasil = {}
        for idx, h in enumerate(huruf_wajib):
            isi = str(raw_pilihan[idx]).strip()
            # Bersihkan awalan seperti "A. " jika AI menuliskannya di dalam list
            isi = re.sub(rf"^{h}[\.\)\:]\s*", "", isi, flags=re.IGNORECASE).strip()
            if not isi:
                return None
            hasil[h] = isi
        return hasil

    return None


def bersihkan_dan_parse_json_kuis(teks_mentah: str) -> tuple[list[dict] | None, str | None]:
    """
    Membersihkan blok markdown ```json ... ``` dari respons AI, mem-parse JSON,
    serta memvalidasi struktur tiap soal kuis. Memberikan fallback jika tidak valid.
    """
    teks = (teks_mentah or "").strip()
    if not teks:
        return None, "Respons AI kosong sehingga soal kuis tidak dapat dibuat."

    # 1. Hapus pembungkus blok kode markdown (```json ... ``` atau ``` ... ```)
    teks_bersih = re.sub(r"^```(?:json)?\s*", "", teks, flags=re.IGNORECASE)
    teks_bersih = re.sub(r"\s*```$", "", teks_bersih).strip()

    data = None
    try:
        data = json.loads(teks_bersih)
    except json.JSONDecodeError:
        # 2. Fallback ekstraksi blok JSON terluar ({...} atau [...]) jika ada teks pengantar/penutup
        cocok_obj = re.search(r"\{.*\}", teks_bersih, flags=re.DOTALL)
        cocok_arr = re.search(r"\[.*\]", teks_bersih, flags=re.DOTALL)
        kandidat = None
        if cocok_obj:
            kandidat = cocok_obj.group(0)
        elif cocok_arr:
            kandidat = cocok_arr.group(0)

        if kandidat:
            try:
                data = json.loads(kandidat)
            except json.JSONDecodeError:
                data = None

    if data is None:
        return (
            None,
            "Format jawaban AI untuk kuis belum berbentuk JSON yang valid. "
            "Klik tombol **Buat Kuis Latihan** sekali lagi untuk mencoba ulang.",
        )

    # 3. Ambil daftar soal dari struktur {"soal": [...]} atau langsung [...]
    if isinstance(data, dict):
        daftar_mentah = data.get("soal") or data.get("questions") or data.get("quiz")
    elif isinstance(data, list):
        daftar_mentah = data
    else:
        daftar_mentah = None

    if not isinstance(daftar_mentah, list) or not daftar_mentah:
        return (
            None,
            "Struktur JSON kuis tidak memiliki daftar soal yang valid. "
            "Silakan klik **Buat Kuis Latihan** lagi.",
        )

    # 4. Validasi & normalisasi tiap item soal
    soal_valid: list[dict] = []
    for item in daftar_mentah:
        if not isinstance(item, dict):
            continue

        pertanyaan = str(item.get("pertanyaan") or item.get("question") or "").strip()
        pilihan = _normalisasi_pilihan(item.get("pilihan") or item.get("options"))
        jawaban_benar = _ekstrak_huruf_opsi(
            item.get("jawaban_benar") or item.get("answer") or item.get("correct_answer")
        )
        pembahasan = str(item.get("pembahasan") or item.get("explanation") or "").strip()

        if pertanyaan and pilihan and jawaban_benar in {"A", "B", "C", "D"}:
            if not pembahasan:
                pembahasan = f"Jawaban yang tepat berdasarkan materi adalah opsi {jawaban_benar}."
            soal_valid.append(
                {
                    "pertanyaan": pertanyaan,
                    "pilihan": pilihan,
                    "jawaban_benar": jawaban_benar,
                    "pembahasan": pembahasan,
                }
            )

    if not soal_valid:
        return (
            None,
            "Soal kuis dari AI tidak lengkap (pilihan A-D atau kunci jawaban hilang). "
            "Silakan klik **Buat Kuis Latihan** untuk membuat ulang.",
        )

    return soal_valid, None


# ==============================================================================
# KOMPONEN ANTARMUKA PENGGUNA (UI)
# ==============================================================================
def render_sidebar() -> tuple[str, str, str]:
    """Menampilkan sidebar pemilihan provider AI gratis, token/API key, model, dan tombol reset."""
    with st.sidebar:
        st.title("🎓 StudyBuddy AI")
        st.caption("Asisten Belajar Aktif Berbasis Materi • Versi 1")
        st.divider()

        # Bagian 1: Pilihan Provider AI 100% Gratis
        st.subheader("🤖 Provider & Model AI")
        provider_awal = tentukan_provider_awal()
        provider_terpilih = st.selectbox(
            "Pilih Provider AI Gratis",
            options=DAFTAR_PROVIDER,
            index=DAFTAR_PROVIDER.index(provider_awal),
            help="OpenRouter direkomendasikan karena memiliki auto-router model gratis (openrouter/free); Groq tersedia sebagai cadangan.",
        )

        cfg = KONFIGURASI_PROVIDER[provider_terpilih]
        daftar_model = cfg["models"]
        model_terpilih = st.selectbox(
            "Pilih Model AI",
            options=daftar_model,
            index=daftar_model.index(cfg["default_model"]),
            help="Ganti model jika model utama sedang sibuk atau terkena batas kuota.",
        )

        st.divider()

        # Bagian 2: Pengaturan Token / API Key Aman
        st.subheader("🔑 Koneksi API Gratis")
        api_key_otomatis, sumber_key = ambil_api_key_otomatis(provider_terpilih)

        if api_key_otomatis:
            api_key_aktif = api_key_otomatis
            st.success(f"Kunci terdeteksi aman dari **{sumber_key}**.")
        else:
            st.info(
                f"Masukkan kunci untuk uji coba lokal. [Buat kunci gratis di sini]({cfg['tautan_kunci']})"
            )
            api_key_aktif = st.text_input(
                cfg["label_kunci"],
                type="password",
                placeholder=cfg["placeholder_kunci"],
                help=cfg["info_kunci"],
                key=f"input_key_{cfg['secret_key']}",
            ).strip()
            st.caption(cfg["info_kunci"])

        st.divider()

        # Bagian 3: Reset Sesi Belajar
        st.subheader("🧹 Kontrol Sesi")
        if st.button("🔄 Reset Sesi Belajar", use_container_width=True):
            reset_sesi_belajar()
            st.success("Ringkasan, kuis, dan riwayat konsep berhasil dibersihkan.")
            st.rerun()

        st.divider()
        with st.expander("ℹ️ Ruang Lingkup Versi 1", expanded=False):
            st.markdown(
                "- **Fokus inti:** Ringkasan terstruktur, kuis interaktif, dan penjelas konsep.\n"
                "- **Anti-halusinasi:** Jawaban bertumpu pada materi yang kamu masukkan.\n"
                "- **Batasan V1:** Tanpa akun/login, tanpa database permanen, tanpa OCR PDF scan, "
                "dan tanpa pemrosesan audio/video."
            )

    return api_key_aktif, provider_terpilih, model_terpilih


def render_input_materi() -> tuple[str, bool, int]:
    """
    Menampilkan area unggah PDF dan tempel teks catatan di bagian atas halaman.
    Mengembalikan tuple: (materi_siap_pakai, apakah_terpotong, panjang_asli).
    """
    st.subheader("📚 1. Masukkan Materi Belajar Kamu")
    st.caption(
        "Unggah file PDF berbasis teks, tempel langsung catatanmu, atau kombinasikan keduanya."
    )

    kolom_pdf, kolom_teks = st.columns(2, gap="large")

    teks_pdf = ""
    with kolom_pdf:
        file_pdf = st.file_uploader(
            "Unggah File PDF (berbasis teks)",
            type=["pdf"],
            help="Gunakan PDF materi kuliah/catatan yang teksnya bisa diblok/disalin.",
        )
        if file_pdf is not None:
            hasil_pdf = ekstrak_teks_pdf(file_pdf)
            if hasil_pdf["error"]:
                st.error(hasil_pdf["error"])
            elif hasil_pdf["is_scan"]:
                st.warning(
                    "PDF ini tampaknya berupa **hasil scan atau gambar** tanpa lapisan teks "
                    "(Versi 1 belum mendukung OCR). Silakan salin teks materimu dan tempel "
                    "ke kotak catatan di sebelah kanan."
                )
            else:
                teks_pdf = hasil_pdf["teks"]
                st.success(
                    f"PDF terbaca: **{hasil_pdf['halaman_terbaca']}** dari "
                    f"**{hasil_pdf['total_halaman']}** halaman "
                    f"({len(teks_pdf):,} karakter)."
                )

    with kolom_teks:
        teks_manual = st.text_area(
            "Atau Tempel Teks Catatan / Materi di Sini",
            height=190,
            placeholder=(
                "Contoh: Tempel ringkasan bab buku, transkrip materi dosen, atau catatan belajar kamu..."
            ),
        )

    # Gabungkan teks PDF (jika ada) dan teks manual (jika ada)
    bagian_materi = []
    if teks_pdf.strip():
        bagian_materi.append(f"=== MATERI DARI FILE PDF ===\n{teks_pdf.strip()}")
    if teks_manual.strip():
        bagian_materi.append(f"=== CATATAN TEKS LANGSUNG ===\n{teks_manual.strip()}")

    materi_gabungan = "\n\n".join(bagian_materi).strip()
    if not materi_gabungan:
        st.info("Belum ada materi aktif. Unggah PDF atau tempel teks untuk mulai belajar.")
        return "", False, 0

    materi_aman, terpotong, panjang_asli = potong_teks_aman(materi_gabungan, MAX_MATERIAL_CHARS)

    if terpotong:
        st.warning(
            f"Materi kamu cukup panjang (**{panjang_asli:,} karakter**). Untuk menjaga kestabilan "
            f"dan batas token tier gratis, sistem memotong aman hingga **{len(materi_aman):,} karakter** "
            "pada batas paragraf/kalimat terdekat."
        )
    else:
        st.caption(f"✅ Materi aktif siap diproses: **{len(materi_aman):,} karakter**.")

    return materi_aman, terpotong, panjang_asli


def render_tab_ringkasan(
    materi: str, api_key: str, provider_name: str, model_name: str
) -> None:
    """Merender Tab 1: Ringkasan Catatan dengan gaya pilihan dan tombol unduh .md."""
    st.subheader("📝 Ringkasan Catatan Terstruktur")
    st.write("Ubah materi panjang menjadi catatan belajar yang rapi, akurat, dan siap diunduh.")

    panduan_gaya = {
        "Ringkas": "Padat, langsung ke inti pembahasan, dan mudah dibaca dalam 1-2 menit.",
        "Mendalam": "Menjelaskan hubungan antar konsep secara menyeluruh dengan detail penting dari materi.",
        "Siap Ujian": "Menonjolkan konsep yang sering diujikan, perbandingan penting, dan hal yang wajib diingat.",
    }

    kolom_gaya, kolom_tombol = st.columns([2, 1], vertical_alignment="bottom")
    with kolom_gaya:
        gaya_ringkasan = st.selectbox(
            "Pilih Gaya Ringkasan",
            options=list(panduan_gaya.keys()),
            help="Sesuaikan gaya ringkasan dengan kebutuhan belajarmu saat ini.",
        )
    with kolom_tombol:
        klik_ringkas = st.button("✨ Buat Ringkasan", type="primary", use_container_width=True)

    st.caption(f"Fokus gaya **{gaya_ringkasan}**: {panduan_gaya[gaya_ringkasan]}")

    if klik_ringkas:
        if not materi:
            st.warning("Materi belajar masih kosong. Unggah PDF atau tempel teks terlebih dahulu di atas.")
        elif not api_key:
            st.warning("Token/API key belum diisi. Lengkapi di sidebar kiri terlebih dahulu.")
        else:
            prompt = f"""Tugas: Buat ringkasan materi belajar dalam Bahasa Indonesia berdasarkan HANYA pada teks materi di bawah ini.

Aturan wajib:
1. Jangan mengarang fakta atau rumus yang tidak ada di dalam materi (anti-halusinasi).
2. Gaya ringkasan: {gaya_ringkasan} ({panduan_gaya[gaya_ringkasan]}).
3. Gunakan format Markdown dengan TIGA bagian judul persis seperti berikut (jangan diubah nama judulnya):
## Intisari Utama
(Tuliskan 1-2 paragraf singkat yang merangkum gambaran besar materi.)

## Poin-Poin Penting
(Tuliskan daftar poin berbutir `-` berisi fakta utama, konsep, atau langkah penting dari materi.)

## Istilah Kunci
(Tuliskan daftar istilah penting beserta definisi singkatnya berdasarkan materi dalam format `- **Istilah**: Penjelasan`.)

MATERI BELAJAR:
\"\"\"
{materi}
\"\"\"
"""
            with st.spinner("Sedang merangkum materi belajarmu..."):
                sukses, hasil = panggil_ai(
                    prompt=prompt,
                    api_key=api_key,
                    provider_name=provider_name,
                    model_name=model_name,
                    temperature=0.3,
                    json_mode=False,
                )

            if sukses:
                st.session_state["ringkasan_hasil"] = hasil
                st.session_state["ringkasan_gaya"] = gaya_ringkasan
                st.session_state["ringkasan_waktu"] = datetime.now().strftime("%d-%m-%Y %H:%M")
                st.success("Ringkasan berhasil dibuat!")
            else:
                st.error(hasil)

    # Tampilkan hasil ringkasan yang tersimpan di session_state agar tidak hilang saat berpindah tab
    if st.session_state.get("ringkasan_hasil"):
        st.divider()
        gaya_tersimpan = st.session_state.get("ringkasan_gaya", "-")
        waktu_tersimpan = st.session_state.get("ringkasan_waktu", "-")
        st.caption(f"Menampilkan ringkasan gaya **{gaya_tersimpan}** • Dibuat pada {waktu_tersimpan}")

        with st.container(border=True):
            st.markdown(st.session_state["ringkasan_hasil"])

        konten_unduh = (
            f"# Ringkasan Belajar StudyBuddy AI\n"
            f"- Gaya: {gaya_tersimpan}\n"
            f"- Waktu: {waktu_tersimpan}\n\n"
            f"{st.session_state['ringkasan_hasil']}\n"
        )
        st.download_button(
            label="⬇️ Unduh Ringkasan (.md)",
            data=konten_unduh.encode("utf-8"),
            file_name="ringkasan_studybuddy.md",
            mime="text/markdown",
            use_container_width=False,
        )


def render_tab_kuis(
    materi: str, api_key: str, provider_name: str, model_name: str
) -> None:
    """Merender Tab 2: Kuis Latihan Interaktif dengan JSON terstruktur, skor otomatis, dan pembahasan."""
    st.subheader("🎯 Kuis Latihan Interaktif")
    st.write("Uji pemahamanmu langsung dari materi dengan soal pilihan ganda dan pembahasan otomatis.")

    kolom_jml, kolom_level, kolom_btn = st.columns([2, 2, 1.3], vertical_alignment="bottom")
    with kolom_jml:
        jumlah_soal = st.slider("Jumlah Soal", min_value=3, max_value=10, value=5, step=1)
    with kolom_level:
        tingkat_kesulitan = st.selectbox(
            "Tingkat Kesulitan",
            options=["Mudah", "Sedang", "Sulit"],
            index=1,
        )
    with kolom_btn:
        klik_buat_kuis = st.button("🚀 Buat Kuis Latihan", type="primary", use_container_width=True)

    if klik_buat_kuis:
        if not materi:
            st.warning("Materi belajar masih kosong. Unggah PDF atau tempel teks terlebih dahulu di atas.")
        elif not api_key:
            st.warning("Token/API key belum diisi. Lengkapi di sidebar kiri terlebih dahulu.")
        else:
            panduan_kesulitan = {
                "Mudah": "Menguji ingatan definisi dasar dan fakta eksplisit dalam materi.",
                "Sedang": "Menguji pemahaman konsep, hubungan sebab-akibat, dan contoh penerapan.",
                "Sulit": "Menguji analisis mendalam, perbandingan konsep, atau studi kasus berbasis materi.",
            }
            prompt = f"""Buatlah tepat {jumlah_soal} soal pilihan ganda dalam Bahasa Indonesia dengan tingkat kesulitan "{tingkat_kesulitan}" ({panduan_kesulitan[tingkat_kesulitan]}) yang bersumber HANYA dari materi di bawah ini.

Aturan wajib:
1. Jangan membuat pertanyaan di luar isi materi.
2. Kembalikan HANYA format JSON murni yang valid (json object) tanpa teks pengantar atau penutup.
3. Setiap soal wajib memiliki 4 pilihan ("A", "B", "C", "D"), tepat 1 "jawaban_benar" (hanya huruf "A", "B", "C", atau "D"), dan "pembahasan" singkat yang menjelaskan mengapa jawaban tersebut benar berdasarkan materi.

Gunakan struktur JSON persis seperti ini:
{{
  "soal": [
    {{
      "pertanyaan": "Tulis pertanyaan di sini",
      "pilihan": {{
        "A": "Teks pilihan A",
        "B": "Teks pilihan B",
        "C": "Teks pilihan C",
        "D": "Teks pilihan D"
      }},
      "jawaban_benar": "A",
      "pembahasan": "Penjelasan singkat berbasis materi."
    }}
  ]
}}

MATERI BELAJAR:
\"\"\"
{materi}
\"\"\"
"""
            with st.spinner(f"Sedang menyusun {jumlah_soal} soal kuis ({tingkat_kesulitan})..."):
                sukses, hasil = panggil_ai(
                    prompt=prompt,
                    api_key=api_key,
                    provider_name=provider_name,
                    model_name=model_name,
                    temperature=0.3,
                    json_mode=True,
                )

            if not sukses:
                st.error(hasil)
            else:
                daftar_soal, pesan_error_json = bersihkan_dan_parse_json_kuis(hasil)
                if daftar_soal is None:
                    st.session_state["kuis_raw_fallback"] = hasil
                    st.warning(pesan_error_json)
                else:
                    # Naikkan kuis_id agar widget radio di form mereset pilihan untuk kuis baru
                    st.session_state["kuis_id"] += 1
                    st.session_state["kuis_data"] = daftar_soal
                    st.session_state["kuis_raw_fallback"] = None
                    st.session_state["kuis_jawaban_user"] = {}
                    st.session_state["kuis_sudah_dinilai"] = False
                    st.session_state["kuis_pengaturan"] = {
                        "jumlah": len(daftar_soal),
                        "kesulitan": tingkat_kesulitan,
                    }
                    st.success(f"Kuis siap dikerjakan! ({len(daftar_soal)} soal • {tingkat_kesulitan})")

    # Tampilkan fallback respons mentah bila parsing JSON gagal
    if st.session_state.get("kuis_raw_fallback"):
        with st.expander("🔍 Lihat respons mentah AI (untuk pengecekan)", expanded=False):
            st.code(st.session_state["kuis_raw_fallback"][:2000], language="text")

    daftar_kuis = st.session_state.get("kuis_data")
    if not daftar_kuis:
        return

    st.divider()
    info_kuis = st.session_state.get("kuis_pengaturan", {})
    kuis_id = st.session_state.get("kuis_id", 0)
    st.caption(
        f"Kuis Aktif #{kuis_id} • **{len(daftar_kuis)} soal** • Tingkat **{info_kuis.get('kesulitan', '-')}**"
    )

    # Form pengerjaan kuis langsung di halaman
    with st.form(key=f"form_kuis_{kuis_id}"):
        jawaban_terkumpul = {}
        opsi_huruf = ["A", "B", "C", "D"]

        for idx, soal in enumerate(daftar_kuis):
            st.markdown(f"**Soal {idx + 1}. {soal['pertanyaan']}**")
            jawaban_tersimpan = st.session_state["kuis_jawaban_user"].get(idx)
            indeks_awal = opsi_huruf.index(jawaban_tersimpan) if jawaban_tersimpan in opsi_huruf else None

            pilihan_user = st.radio(
                label=f"Pilih jawaban soal {idx + 1}",
                options=opsi_huruf,
                index=indeks_awal,
                format_func=lambda huruf, p=soal["pilihan"]: f"{huruf}. {p[huruf]}",
                key=f"radio_kuis_{kuis_id}_{idx}",
                label_visibility="collapsed",
            )
            jawaban_terkumpul[idx] = pilihan_user
            st.write("")

        submit_kuis = st.form_submit_button("✅ Periksa Jawaban & Hitung Skor", type="primary")

    if submit_kuis:
        st.session_state["kuis_jawaban_user"] = jawaban_terkumpul
        st.session_state["kuis_sudah_dinilai"] = True

    # Tampilkan penilaian otomatis dan pembahasan tiap soal
    if st.session_state.get("kuis_sudah_dinilai"):
        jawaban_user = st.session_state.get("kuis_jawaban_user", {})
        total_soal = len(daftar_kuis)
        jumlah_benar = sum(
            1
            for idx, soal in enumerate(daftar_kuis)
            if jawaban_user.get(idx) == soal["jawaban_benar"]
        )
        skor = round((jumlah_benar / total_soal) * 100)

        st.divider()
        kolom_skor, kolom_detail = st.columns([1, 2], vertical_alignment="center")
        with kolom_skor:
            st.metric("Skor Kamu", f"{skor} / 100", f"{jumlah_benar} dari {total_soal} benar")
        with kolom_detail:
            st.progress(skor / 100)
            if skor >= 80:
                st.success("Mantap! Pemahaman kamu terhadap materi sudah sangat baik.")
            elif skor >= 60:
                st.info("Bagus! Tinjau lagi beberapa pembahasan di bawah agar makin siap.")
            else:
                st.warning("Terus semangat! Baca pembahasan tiap soal di bawah lalu coba ulang kuisnya.")

        if st.button("🔄 Kerjakan Ulang Kuis Ini"):
            st.session_state["kuis_id"] += 1
            st.session_state["kuis_jawaban_user"] = {}
            st.session_state["kuis_sudah_dinilai"] = False
            st.rerun()

        st.markdown("### 📖 Pembahasan Soal")
        for idx, soal in enumerate(daftar_kuis):
            pilihan_kamu = jawaban_user.get(idx)
            kunci_benar = soal["jawaban_benar"]
            benar = pilihan_kamu == kunci_benar

            with st.container(border=True):
                if benar:
                    st.markdown(f"**Soal {idx + 1} — ✅ Benar**")
                elif pilihan_kamu is None:
                    st.markdown(f"**Soal {idx + 1} — ⚠️ Belum Dijawab**")
                else:
                    st.markdown(f"**Soal {idx + 1} — ❌ Kurang Tepat**")

                st.write(soal["pertanyaan"])
                teks_kamu = (
                    f"{pilihan_kamu}. {soal['pilihan'][pilihan_kamu]}"
                    if pilihan_kamu in soal["pilihan"]
                    else "Belum memilih jawaban"
                )
                teks_benar = f"{kunci_benar}. {soal['pilihan'][kunci_benar]}"
                st.markdown(f"- **Jawaban kamu:** {teks_kamu}")
                st.markdown(f"- **Jawaban benar:** {teks_benar}")
                st.info(f"**Pembahasan:** {soal['pembahasan']}")


def render_tab_konsep(
    materi: str, api_key: str, provider_name: str, model_name: str
) -> None:
    """Merender Tab 3: Penjelas Konsep Sulit dengan pilihan gaya penjelasan dan riwayat sesi."""
    st.subheader("💡 Penjelas Konsep Sulit")
    st.write("Tanyakan istilah atau topik yang membingungkan dengan gaya penjelasan yang paling cocok untukmu.")

    kolom_topik, kolom_gaya = st.columns([2, 1.3])
    with kolom_topik:
        topik_user = st.text_input(
            "Istilah atau Topik yang Ingin Dipahami",
            placeholder="Contoh: Apa itu overfitting? atau Jelaskan hukum Newton kedua",
        )
    with kolom_gaya:
        gaya_penjelasan = st.selectbox(
            "Gaya Penjelasan",
            options=["Analogi Pemula", "Langkah demi Langkah", "Contoh Nyata"],
        )

    pakai_konteks = st.checkbox(
        "Gunakan materi unggahan sebagai konteks utama",
        value=True,
        help="Jika dicentang, AI memprioritaskan isi catatan/PDF kamu agar penjelasan tetap relevan dan tidak melantur.",
    )

    if st.button("🧠 Jelaskan Konsep", type="primary"):
        topik_bersih = topik_user.strip()
        if not topik_bersih:
            st.warning("Tuliskan istilah atau topik yang ingin dijelaskan terlebih dahulu.")
        elif pakai_konteks and not materi:
            st.warning(
                "Opsi konteks materi aktif, tetapi materi masih kosong. "
                "Unggah PDF/tempel catatan di atas, atau hilangkan centang konteks untuk bertanya secara umum."
            )
        elif not api_key:
            st.warning("Token/API key belum diisi. Lengkapi di sidebar kiri terlebih dahulu.")
        else:
            instruksi_gaya = {
                "Analogi Pemula": "Gunakan perumpamaan sehari-hari yang sederhana dan mudah dibayangkan pemula, lalu kaitkan kembali ke definisi konsepnya.",
                "Langkah demi Langkah": "Jelaskan secara runtut langkah 1, 2, 3 dari dasar hingga paham alurnya.",
                "Contoh Nyata": "Berikan 2 contoh konkret di dunia nyata/studi kasus agar konsep langsung terbayang penerapannya.",
            }

            if pakai_konteks:
                blok_konteks = (
                    "Gunakan MATERI BELAJAR di bawah ini sebagai sumber utama penjelasan. "
                    "Jika ada detail yang tidak tercantum di materi, katakan dengan jujur bagian mana "
                    "yang berasal dari materi dan mana yang merupakan pengetahuan dasar tambahan.\n\n"
                    f"MATERI BELAJAR:\n\"\"\"\n{materi}\n\"\"\""
                )
            else:
                blok_konteks = (
                    "Jelaskan menggunakan pengetahuan umum akademik yang akurat, ringkas, dan ramah pemula."
                )

            prompt = f"""Pertanyaan / Topik dari pelajar: "{topik_bersih}"
Gaya penjelasan diminta: {gaya_penjelasan} ({instruksi_gaya[gaya_penjelasan]})
Bahasa: Bahasa Indonesia yang jelas dan terstruktur.

{blok_konteks}

Format jawaban yang rapi:
1. **Inti Singkat (1-2 kalimat)**
2. **Penjelasan ({gaya_penjelasan})**
3. **Ringkasan Pengingat (1 poin kunci agar mudah dihafal)**
"""
            with st.spinner("Sedang menyiapkan penjelasan..."):
                sukses, hasil = panggil_ai(
                    prompt=prompt,
                    api_key=api_key,
                    provider_name=provider_name,
                    model_name=model_name,
                    temperature=0.4,
                    json_mode=False,
                )

            if sukses:
                # Simpan pertanyaan terbaru di awal daftar riwayat sesi
                st.session_state["riwayat_konsep"].insert(
                    0,
                    {
                        "topik": topik_bersih,
                        "gaya": gaya_penjelasan,
                        "pakai_konteks": pakai_konteks,
                        "jawaban": hasil,
                        "waktu": datetime.now().strftime("%H:%M:%S"),
                    },
                )
                st.success("Penjelasan berhasil dibuat!")
            else:
                st.error(hasil)

    # Tampilkan riwayat tanya-jawab dalam sesi
    riwayat = st.session_state.get("riwayat_konsep", [])
    if riwayat:
        st.divider()
        kolom_judul, kolom_hapus = st.columns([3, 1], vertical_alignment="center")
        with kolom_judul:
            st.markdown(f"### 🗂️ Riwayat Tanya-Jawab Sesi Ini ({len(riwayat)})")
        with kolom_hapus:
            if st.button("🗑️ Hapus Riwayat", use_container_width=True):
                st.session_state["riwayat_konsep"] = []
                st.rerun()

        for indeks, item in enumerate(riwayat):
            label_konteks = "Dengan Konteks Materi" if item["pakai_konteks"] else "Pengetahuan Umum"
            judul_kartu = (
                f"{item['topik']} • {item['gaya']} • {label_konteks} ({item['waktu']})"
            )
            # Jawaban terbaru tampil terbuka agar langsung terbaca pengguna
            with st.expander(judul_kartu, expanded=(indeks == 0)):
                st.markdown(item["jawaban"])


# ==============================================================================
# FUNGSI UTAMA APLIKASI
# ==============================================================================
def main() -> None:
    """Titik masuk utama aplikasi StudyBuddy AI."""
    inisialisasi_session_state()

    api_key, provider_terpilih, model_terpilih = render_sidebar()

    st.title("🎓 StudyBuddy AI")
    st.markdown(
        "Ubah cara belajarmu dari **membaca pasif** menjadi **latihan aktif**: "
        "ringkas materi lebih cepat, uji pemahaman lewat kuis otomatis, dan pahami konsep sulit dengan mudah."
    )
    st.divider()

    # Area input materi yang digunakan oleh seluruh tab
    materi_aktif, _, _ = render_input_materi()
    st.divider()

    # Tiga fitur inti aplikasi
    tab1, tab2, tab3 = st.tabs(
        [
            "📝 Ringkasan Catatan",
            "🎯 Kuis Latihan Interaktif",
            "💡 Penjelas Konsep Sulit",
        ]
    )

    with tab1:
        render_tab_ringkasan(materi_aktif, api_key, provider_terpilih, model_terpilih)

    with tab2:
        render_tab_kuis(materi_aktif, api_key, provider_terpilih, model_terpilih)

    with tab3:
        render_tab_konsep(materi_aktif, api_key, provider_terpilih, model_terpilih)


if __name__ == "__main__":
    main()
