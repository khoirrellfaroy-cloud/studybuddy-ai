"""
StudyBuddy AI - Asisten Belajar AI Berbasis Materi
Proyek Hackathon: Build Your First AI App 2026 (Devpost - AI Study Assistants)
"""

import asyncio
import base64
from copy import deepcopy
from datetime import datetime
from html.parser import HTMLParser
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import textwrap
import urllib.error
import urllib.parse
import urllib.request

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

try:
    from youtube_transcript_api import YouTubeTranscriptApi
except ImportError:
    YouTubeTranscriptApi = None

try:
    import edge_tts
except ImportError:
    edge_tts = None

try:
    from gtts import gTTS
except ImportError:
    gTTS = None

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = None
    ImageDraw = None
    ImageFont = None

try:
    import imageio_ffmpeg
except ImportError:
    imageio_ffmpeg = None

# Lokasi aset logo lokal agar aman di Windows maupun Streamlit Community Cloud
BASE_DIR = Path(__file__).resolve().parent
LOGO_PATH = BASE_DIR / "assets" / "logo.png"
ICON_PATH = BASE_DIR / "assets" / "icon.png"

# Konfigurasi dasar halaman Streamlit (harus menjadi perintah Streamlit pertama)
st.set_page_config(
    page_title="StudyBuddy AI — Asisten belajar cerdas",
    page_icon=str(ICON_PATH) if ICON_PATH.exists() else ":material/school:",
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
        "label_kunci": "OpenRouter API key",
        "placeholder_kunci": "Tempel API key sk-or-...",
        "tautan_kunci": "https://openrouter.ai/keys",
        "info_kunci": "Gratis tanpa kartu kredit. Model openrouter/free otomatis memilih server yang tidak sibuk.",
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
        "label_kunci": "Groq API key",
        "placeholder_kunci": "Tempel API key gsk_...",
        "tautan_kunci": "https://console.groq.com/keys",
        "info_kunci": "Daftar gratis di Groq Console lalu buat API key baru tanpa kartu kredit.",
    },
}

DAFTAR_PROVIDER = list(KONFIGURASI_PROVIDER.keys())

# Batas aman panjang materi gabungan agar tetap hemat token & stabil di kuota gratis
MAX_MATERIAL_CHARS = 15000
# Batas minimal karakter agar PDF dianggap memiliki lapisan teks (bukan hasil scan)
MIN_PDF_TEXT_CHARS = 30
# Batas maksimal jumlah sumber dalam satu sesi belajar
MAX_SUMBER = 10
# Batas minimal karakter agar halaman web dianggap berhasil diambil teksnya
MIN_WEB_TEXT_CHARS = 80
# Batas maksimal ukuran file audio/video unggahan (MB)
MAX_MEDIA_MB = 12
# Model gratis OpenRouter yang mendukung input audio & video
MODEL_AUDIO_OPENROUTER = ["nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"]
MODEL_VIDEO_OPENROUTER = [
    "google/gemma-4-26b-a4b-it:free",
    "google/gemma-4-31b-it:free",
    "nvidia/nemotron-3.5-super-vl:free",
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
]
# Pilihan suara Neural Bahasa Indonesia gratis (Microsoft Edge TTS)
PILIHAN_SUARA_AUDIO = {
    "Gadis (Wanita)": "id-ID-GadisNeural",
    "Ardi (Pria)": "id-ID-ArdiNeural",
}


# ==============================================================================
# PENGAMBILAN API KEY SECARA AMAN
# ==============================================================================
def ambil_api_key_otomatis(nama_provider: str) -> tuple[str, str]:
    """
    Mengambil API key secara aman tanpa menuliskannya di dalam kode.
    Urutan prioritas: st.secrets -> environment variable -> kosong (fallback pengaturan lokal).
    """
    cfg = KONFIGURASI_PROVIDER[nama_provider]
    secret_key = cfg["secret_key"]

    # 1. Coba ambil dari Streamlit Secrets (untuk Streamlit Community Cloud / secrets.toml lokal)
    try:
        kunci_secrets = st.secrets.get(secret_key, "")
        if isinstance(kunci_secrets, str) and kunci_secrets.strip():
            return kunci_secrets.strip(), f"Streamlit Secrets ({secret_key})"
    except Exception:
        # Normal terjadi di lokal bila file .streamlit/secrets.toml belum dibuat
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


def ambil_konfigurasi_ai_aktif() -> tuple[str, str, str]:
    """Mengembalikan (api_key_aktif, provider_aktif, model_aktif) yang sedang dipilih."""
    provider_aktif = st.session_state.get("provider_aktif") or tentukan_provider_awal()
    if provider_aktif not in KONFIGURASI_PROVIDER:
        provider_aktif = DAFTAR_PROVIDER[0]

    cfg = KONFIGURASI_PROVIDER[provider_aktif]
    model_aktif = st.session_state.get("model_aktif") or cfg["default_model"]
    if model_aktif not in cfg["models"]:
        model_aktif = cfg["default_model"]

    api_key_otomatis, _ = ambil_api_key_otomatis(provider_aktif)
    if api_key_otomatis:
        return api_key_otomatis, provider_aktif, model_aktif

    kunci_lokal = st.session_state.get("api_keys_lokal", {}).get(cfg["secret_key"], "").strip()
    return kunci_lokal, provider_aktif, model_aktif


# ==============================================================================
# MANAJEMEN SESSION STATE, MULTI-SUMBER, & HISTORI PERCAKAPAN
# ==============================================================================
def inisialisasi_session_state() -> None:
    """Menyiapkan nilai awal multi-sumber dan multi-sesi histori di st.session_state."""
    provider_awal = tentukan_provider_awal()
    model_awal = KONFIGURASI_PROVIDER[provider_awal]["default_model"]

    nilai_awal = {
        # Konfigurasi AI (diatur melalui tombol Penyedia & Model)
        "provider_aktif": provider_awal,
        "model_aktif": model_awal,
        "api_keys_lokal": {},
        # Multi-sesi histori belajar agar pengguna bisa membuka hasil lama tanpa request ulang
        "daftar_sesi": [],
        "sesi_aktif_id": "sesi_1",
        "sesi_counter": 1,
        # Daftar sumber aktif pada panel kanan (bisa > 1: PDF, TXT/MD, web, teks disalin)
        "daftar_sumber": [],
        "sumber_counter": 0,
        "dialog_uploader_versi": 0,
        # Tab 1: Ringkasan catatan
        "ringkasan_hasil": None,
        "ringkasan_gaya": None,
        "ringkasan_waktu": None,
        "ringkasan_audio_bytes": None,
        "ringkasan_audio_info": None,
        "ringkasan_video_bytes": None,
        "ringkasan_video_info": None,
        # Tab 2: Kuis latihan interaktif
        "kuis_data": None,
        "kuis_raw_fallback": None,
        "kuis_jawaban_user": {},
        "kuis_sudah_dinilai": False,
        "kuis_id": 0,
        "kuis_pengaturan": {},
        # Tab 3: Penjelas konsep sulit
        "riwayat_konsep": [],
        # Cache ekstraksi PDF agar tidak membaca ulang file yang sama di setiap rerun
        "pdf_cache_key": None,
        "pdf_cache_result": None,
    }
    for kunci, nilai in nilai_awal.items():
        if kunci not in st.session_state:
            st.session_state[kunci] = nilai


def tambah_sumber_ke_sesi(judul: str, tipe: str, teks: str, meta: str) -> bool:
    """Menambahkan satu sumber baru ke daftar sumber panel kanan jika belum mencapai batas."""
    daftar = st.session_state.get("daftar_sumber", [])
    if len(daftar) >= MAX_SUMBER:
        return False

    st.session_state["sumber_counter"] = st.session_state.get("sumber_counter", 0) + 1
    sumber_id = f"src_{st.session_state['sumber_counter']}"
    judul_rapi = re.sub(r"\s+", " ", (judul or "Sumber belajar")).strip()
    if len(judul_rapi) > 48:
        judul_rapi = judul_rapi[:45] + "..."

    daftar.append(
        {
            "id": sumber_id,
            "judul": judul_rapi,
            "tipe": tipe,
            "teks": teks.strip(),
            "aktif": True,
            "meta": meta,
        }
    )
    st.session_state["daftar_sumber"] = daftar
    st.session_state[f"chk_sumber_{sumber_id}"] = True
    return True


def hapus_sumber(sumber_id: str) -> None:
    """Menghapus satu sumber dari daftar sumber panel kanan."""
    st.session_state["daftar_sumber"] = [
        s for s in st.session_state.get("daftar_sumber", []) if s.get("id") != sumber_id
    ]
    st.session_state.pop(f"chk_sumber_{sumber_id}", None)


def _buat_judul_sesi(
    daftar_sumber: list[dict],
    riwayat_konsep: list[dict],
    fallback_judul: str,
) -> str:
    """Menghasilkan judul singkat dan informatif untuk ditampilkan di sidebar histori."""
    kandidat = ""
    if daftar_sumber:
        kandidat = str(daftar_sumber[0].get("judul", "")).strip()
        if len(daftar_sumber) > 1:
            kandidat = f"{kandidat[:19]} (+{len(daftar_sumber) - 1})"
    elif riwayat_konsep:
        kandidat = str(riwayat_konsep[0].get("topik", "")).strip()

    kandidat = re.sub(r"\s+", " ", kandidat).strip()
    if not kandidat:
        return fallback_judul
    return kandidat[:28] + "..." if len(kandidat) > 28 else kandidat


def simpan_sesi_aktif_ke_histori() -> None:
    """
    Menyimpan atau memperbarui sesi belajar aktif (termasuk seluruh sumber) ke daftar histori sidebar.
    Dipanggil otomatis setiap kali ada hasil AI baru atau kuis selesai dinilai.
    """
    sesi_id = st.session_state.get("sesi_aktif_id", "sesi_1")
    daftar_sumber = st.session_state.get("daftar_sumber", [])
    riwayat_konsep = st.session_state.get("riwayat_konsep", [])

    nomor_urutan = len(st.session_state.get("daftar_sesi", [])) + 1
    judul = _buat_judul_sesi(daftar_sumber, riwayat_konsep, f"Sesi belajar #{nomor_urutan}")

    snapshot_sesi = {
        "id": sesi_id,
        "judul": judul,
        "diperbarui": datetime.now().strftime("%H:%M"),
        "daftar_sumber": deepcopy(daftar_sumber),
        "ringkasan_hasil": st.session_state.get("ringkasan_hasil"),
        "ringkasan_gaya": st.session_state.get("ringkasan_gaya"),
        "ringkasan_waktu": st.session_state.get("ringkasan_waktu"),
        "kuis_data": deepcopy(st.session_state.get("kuis_data")),
        "kuis_jawaban_user": deepcopy(st.session_state.get("kuis_jawaban_user", {})),
        "kuis_sudah_dinilai": st.session_state.get("kuis_sudah_dinilai", False),
        "kuis_pengaturan": deepcopy(st.session_state.get("kuis_pengaturan", {})),
        "riwayat_konsep": deepcopy(riwayat_konsep),
    }

    daftar_lama = [s for s in st.session_state.get("daftar_sesi", []) if s.get("id") != sesi_id]
    st.session_state["daftar_sesi"] = [snapshot_sesi] + daftar_lama


def _bersihkan_area_kerja_aktif() -> None:
    """Mengosongkan workspace aktif dan daftar sumber untuk memulai sesi belajar baru."""
    for s in st.session_state.get("daftar_sumber", []):
        st.session_state.pop(f"chk_sumber_{s.get('id')}", None)
    st.session_state["daftar_sumber"] = []
    st.session_state["dialog_uploader_versi"] = st.session_state.get("dialog_uploader_versi", 0) + 1
    st.session_state["ringkasan_hasil"] = None
    st.session_state["ringkasan_gaya"] = None
    st.session_state["ringkasan_waktu"] = None
    st.session_state["ringkasan_audio_bytes"] = None
    st.session_state["ringkasan_audio_info"] = None
    st.session_state["ringkasan_video_bytes"] = None
    st.session_state["ringkasan_video_info"] = None
    st.session_state["kuis_data"] = None
    st.session_state["kuis_raw_fallback"] = None
    st.session_state["kuis_jawaban_user"] = {}
    st.session_state["kuis_sudah_dinilai"] = False
    st.session_state["kuis_id"] = st.session_state.get("kuis_id", 0) + 1
    st.session_state["kuis_pengaturan"] = {}
    st.session_state["riwayat_konsep"] = []


def mulai_sesi_baru() -> None:
    """Membuat ID sesi belajar baru dan mengosongkan layar tanpa menghapus riwayat lama."""
    st.session_state["sesi_counter"] = st.session_state.get("sesi_counter", 1) + 1
    st.session_state["sesi_aktif_id"] = f"sesi_{st.session_state['sesi_counter']}"
    _bersihkan_area_kerja_aktif()


def muat_sesi_dari_histori(sesi_id: str) -> None:
    """Memulihkan daftar sumber, ringkasan, kuis, dan riwayat konsep dari histori tanpa memanggil API."""
    target = next(
        (s for s in st.session_state.get("daftar_sesi", []) if s.get("id") == sesi_id),
        None,
    )
    if target is None:
        return

    for s in st.session_state.get("daftar_sumber", []):
        st.session_state.pop(f"chk_sumber_{s.get('id')}", None)

    st.session_state["sesi_aktif_id"] = target["id"]
    sumber_pulih = deepcopy(target.get("daftar_sumber", []))
    st.session_state["daftar_sumber"] = sumber_pulih
    for s in sumber_pulih:
        st.session_state[f"chk_sumber_{s['id']}"] = bool(s.get("aktif", True))

    st.session_state["dialog_uploader_versi"] = st.session_state.get("dialog_uploader_versi", 0) + 1
    st.session_state["ringkasan_hasil"] = target.get("ringkasan_hasil")
    st.session_state["ringkasan_gaya"] = target.get("ringkasan_gaya")
    st.session_state["ringkasan_waktu"] = target.get("ringkasan_waktu")
    st.session_state["ringkasan_audio_bytes"] = None
    st.session_state["ringkasan_audio_info"] = None
    st.session_state["ringkasan_video_bytes"] = None
    st.session_state["ringkasan_video_info"] = None

    st.session_state["kuis_data"] = deepcopy(target.get("kuis_data"))
    st.session_state["kuis_raw_fallback"] = None
    st.session_state["kuis_jawaban_user"] = deepcopy(target.get("kuis_jawaban_user", {}))
    st.session_state["kuis_sudah_dinilai"] = target.get("kuis_sudah_dinilai", False)
    st.session_state["kuis_pengaturan"] = deepcopy(target.get("kuis_pengaturan", {}))
    st.session_state["kuis_id"] = st.session_state.get("kuis_id", 0) + 1

    st.session_state["riwayat_konsep"] = deepcopy(target.get("riwayat_konsep", []))


def hapus_sesi_dari_histori(sesi_id: str) -> None:
    """Menghapus satu sesi dari daftar histori di sidebar."""
    st.session_state["daftar_sesi"] = [
        s for s in st.session_state.get("daftar_sesi", []) if s.get("id") != sesi_id
    ]
    if st.session_state.get("sesi_aktif_id") == sesi_id:
        mulai_sesi_baru()


# ==============================================================================
# PEMROSESAN & VALIDASI MATERI BELAJAR (PDF, FILE TEKS, & SITUS WEB)
# ==============================================================================
def potong_teks_aman(teks: str, batas: int = MAX_MATERIAL_CHARS) -> tuple[str, bool, int]:
    """
    Merapikan teks dan memotongnya dengan aman jika melebihi batas karakter.
    Pemotongan mencari batas paragraf/kalimat/kata terdekat agar makna kalimat tidak rusak.
    """
    teks_rapi = re.sub(r"[ \t]+", " ", teks)
    teks_rapi = re.sub(r"\n{3,}", "\n\n", teks_rapi).strip()
    panjang_asli = len(teks_rapi)

    if panjang_asli <= batas:
        return teks_rapi, False, panjang_asli

    potongan = teks_rapi[:batas]
    titik_potong = max(
        potongan.rfind("\n\n"),
        potongan.rfind(". "),
        potongan.rfind("\n"),
        potongan.rfind(" "),
    )
    if titik_potong > int(batas * 0.6):
        potongan = potongan[:titik_potong].strip()

    return potongan, True, panjang_asli


def gabungkan_materi_aktif() -> tuple[str, bool, int, int]:
    """
    Menggabungkan seluruh sumber yang sedang dicentang aktif di panel kanan,
    lalu memotong aman bila melebihi batas karakter.
    Mengembalikan: (materi_aman, terpotong, panjang_asli, jumlah_sumber_aktif).
    """
    daftar_sumber = st.session_state.get("daftar_sumber", [])
    sumber_aktif = [s for s in daftar_sumber if s.get("aktif", True) and s.get("teks", "").strip()]
    if not sumber_aktif:
        return "", False, 0, 0

    bagian = [
        f"=== SUMBER {idx}: {s['judul']} ({s['tipe'].upper()}) ===\n{s['teks'].strip()}"
        for idx, s in enumerate(sumber_aktif, start=1)
    ]
    gabungan = "\n\n".join(bagian).strip()
    materi_aman, terpotong, panjang_asli = potong_teks_aman(gabungan, MAX_MATERIAL_CHARS)
    return materi_aman, terpotong, panjang_asli, len(sumber_aktif)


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
        uploaded_file.seek(0)
        reader = PdfReader(uploaded_file)

        if reader.is_encrypted:
            hasil["error"] = (
                "File PDF ini terkunci dengan password. Buka kunci PDF terlebih dahulu "
                "atau tempel teksnya melalui mode Teks disalin."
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

        if len(teks_gabungan) < MIN_PDF_TEXT_CHARS:
            hasil["is_scan"] = True

    except PdfReadError:
        hasil["error"] = (
            "File PDF tidak dapat dibaca atau formatnya rusak. "
            "Coba file lain atau gunakan mode Teks disalin."
        )
    except Exception:
        hasil["error"] = (
            "Terjadi kendala saat memproses file PDF. Pastikan file adalah PDF standar yang valid."
        )

    st.session_state["pdf_cache_key"] = cache_key
    st.session_state["pdf_cache_result"] = hasil
    return hasil


class _EkstraktorTeksHTML(HTMLParser):
    """Parser HTML ringan (tanpa library tambahan) untuk mengambil judul & isi artikel web."""

    _TAG_ABAIKAN = {"script", "style", "noscript", "svg", "iframe", "nav", "footer", "header"}
    _TAG_BARIS_BARU = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "br", "tr", "article", "section"}

    def __init__(self) -> None:
        super().__init__()
        self._kedalaman_abaikan = 0
        self._dalam_title = False
        self.judul_bagian: list[str] = []
        self.teks_bagian: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        t = tag.lower()
        if t in self._TAG_ABAIKAN:
            self._kedalaman_abaikan += 1
        elif t == "title":
            self._dalam_title = True
        elif t in self._TAG_BARIS_BARU and self._kedalaman_abaikan == 0:
            self.teks_bagian.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self._TAG_ABAIKAN and self._kedalaman_abaikan > 0:
            self._kedalaman_abaikan -= 1
        elif t == "title":
            self._dalam_title = False
        elif t in self._TAG_BARIS_BARU and self._kedalaman_abaikan == 0:
            self.teks_bagian.append("\n")

    def handle_data(self, data: str) -> None:
        if self._dalam_title:
            self.judul_bagian.append(data)
        elif self._kedalaman_abaikan == 0:
            self.teks_bagian.append(data)


def _url_publik_aman(url: str) -> tuple[bool, str]:
    """Memastikan URL memakai skema http/https dan tidak mengarah ke alamat lokal/privat."""
    parsed = urllib.parse.urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        return False, "Tautan harus diawali `http://` atau `https://`."

    host = (parsed.hostname or "").strip().lower()
    if not host or host in {"localhost", "0.0.0.0"} or host.endswith((".local", ".internal")):
        return False, "Alamat web lokal/privat tidak diizinkan."

    try:
        ip_obj = ipaddress.ip_address(host)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved:
            return False, "Alamat IP lokal atau privat tidak diizinkan."
    except ValueError:
        # Host berupa domain normal
        pass

    return True, ""


def ekstrak_video_id_youtube(url: str) -> str:
    """Mengambil ID video YouTube (11 karakter) dari berbagai format tautan YouTube."""
    url_bersih = (url or "").strip()
    if not url_bersih:
        return ""
    if url_bersih and not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", url_bersih):
        url_bersih = "https://" + url_bersih

    parsed = urllib.parse.urlparse(url_bersih)
    host = (parsed.hostname or "").lower()
    if not any(d in host for d in ("youtube.com", "youtu.be", "youtube-nocookie.com")):
        return ""

    if "youtu.be" in host:
        kandidat = parsed.path.strip("/").split("/")[0]
        return kandidat if re.fullmatch(r"[A-Za-z0-9_-]{11}", kandidat) else ""

    qs = urllib.parse.parse_qs(parsed.query)
    if "v" in qs and qs["v"]:
        kandidat = qs["v"][0]
        return kandidat if re.fullmatch(r"[A-Za-z0-9_-]{11}", kandidat) else ""

    cocok_path = re.search(r"/(?:shorts|embed|live|v)/([A-Za-z0-9_-]{11})", parsed.path)
    return cocok_path.group(1) if cocok_path else ""


def _ambil_judul_youtube(video_id: str) -> str:
    """Mengambil judul video YouTube lewat oEmbed publik gratis tanpa API key."""
    try:
        oembed_url = (
            "https://www.youtube.com/oembed?"
            + urllib.parse.urlencode({"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"})
        )
        req = urllib.request.Request(oembed_url, headers={"User-Agent": "StudyBuddyAI/1.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            info = json.loads(resp.read().decode("utf-8", errors="replace"))
        judul = str(info.get("title", "")).strip()
        return judul or f"Video YouTube ({video_id})"
    except Exception:
        return f"Video YouTube ({video_id})"


def ambil_transkrip_youtube(url: str) -> dict:
    """Mengambil teks transkrip/subtitle dari tautan video YouTube tanpa biaya."""
    video_id = ekstrak_video_id_youtube(url)
    if not video_id:
        return {
            "judul": "",
            "teks": "",
            "error": "Tautan YouTube tidak dikenali. Gunakan link seperti `https://www.youtube.com/watch?v=...` atau `https://youtu.be/...`.",
        }

    if YouTubeTranscriptApi is None:
        return {
            "judul": "",
            "teks": "",
            "error": "Library `youtube-transcript-api` belum terpasang di lingkungan Python.",
        }

    try:
        # Mendukung youtube-transcript-api v1.x (instance method) & v0.6.x (static method)
        if hasattr(YouTubeTranscriptApi, "list_transcripts"):
            transcript_list = YouTubeTranscriptApi.list_transcripts(video_id)
        else:
            ytt_api = YouTubeTranscriptApi()
            transcript_list = ytt_api.list(video_id)

        try:
            transcript = transcript_list.find_transcript(["id", "en"])
        except Exception:
            daftar_track = list(transcript_list)
            if not daftar_track:
                return {
                    "judul": "",
                    "teks": "",
                    "error": "Video YouTube ini tidak memiliki teks subtitle/transkrip yang tersedia.",
                }
            transcript = daftar_track[0]

        potongan = transcript.fetch()
        baris_teks = []
        for item in potongan:
            isi = getattr(item, "text", None)
            if isi is None and isinstance(item, dict):
                isi = item.get("text", "")
            isi_rapi = re.sub(r"\s+", " ", str(isi or "")).strip()
            if isi_rapi:
                baris_teks.append(isi_rapi)

        teks_gabungan = " ".join(baris_teks).strip()
        if len(teks_gabungan) < MIN_PDF_TEXT_CHARS:
            return {
                "judul": "",
                "teks": "",
                "error": "Transkrip video YouTube terlalu pendek atau kosong.",
            }

        judul = _ambil_judul_youtube(video_id)
        return {"judul": judul, "teks": teks_gabungan, "error": None}

    except Exception as err:
        pesan_err = str(err).lower()
        if "disabled" in pesan_err or "no transcript" in pesan_err or "not found" in pesan_err:
            return {
                "judul": "",
                "teks": "",
                "error": (
                    "Video YouTube ini tidak memiliki subtitle/CC. Pilih video lain yang punya CC, "
                    "atau unggah potongan file audio/videonya langsung."
                ),
            }
        return {
            "judul": "",
            "teks": "",
            "error": "Gagal mengambil transkrip YouTube. Pastikan video bersifat publik dan memiliki subtitle/CC.",
        }


def _ekstrak_konten_openai(response: object) -> tuple[str, str]:
    """Mengambil teks atau pesan penolakan dari objek chat completion OpenAI SDK."""
    if not hasattr(response, "choices"):
        return "", "Server mengembalikan respons yang tidak valid."
    pilihan = getattr(response, "choices", None) or []
    if not pilihan or not getattr(pilihan[0], "message", None):
        return "", ""
    pesan_obj = pilihan[0].message
    refusal = getattr(pesan_obj, "refusal", None)
    if refusal:
        return "", f"Permintaan ditolak kebijakan model: {refusal}"
    isi = pesan_obj.content
    if isinstance(isi, list):
        teks = "".join(
            str(b.get("text", "") if isinstance(b, dict) else getattr(b, "text", ""))
            for b in isi
        ).strip()
    else:
        teks = (isi or "").strip()
    return teks, ""


def proses_media_dengan_ai(
    nama_file: str,
    data_bytes: bytes,
    jenis_media: str,
    api_key: str,
    provider_name: str,
) -> tuple[bool, str]:
    """
    Mengekstrak transkrip & ringkasan inti dari file audio/video menggunakan AI API gratis
    agar bisa disimpan menjadi sumber materi di panel kanan.
    """
    if len(data_bytes) > MAX_MEDIA_MB * 1024 * 1024:
        return (
            False,
            f"Ukuran file `{nama_file}` melebihi batas {MAX_MEDIA_MB} MB. "
            "Kompres/potong media agar lebih ringan atau gunakan tautan YouTube.",
        )

    if not api_key or not api_key.strip():
        return (
            False,
            "API Key belum tersedia. Klik tombol **Penyedia & Model** di bagian bawah sidebar kiri untuk mengaturnya.",
        )

    cfg = KONFIGURASI_PROVIDER[provider_name]
    ekstensi = Path(nama_file).suffix.lower().lstrip(".") or ("mp3" if jenis_media == "audio" else "mp4")

    # Jalur khusus Groq untuk file audio (Whisper gratis super cepat)
    if "Groq" in provider_name:
        if jenis_media == "video":
            return (
                False,
                "Penyedia **Groq** belum mendukung unggah file video langsung. "
                "Pindah ke **OpenRouter** di menu *Penyedia & Model* atau gunakan tautan **YouTube**.",
            )
        try:
            client = OpenAI(base_url=cfg["base_url"], api_key=api_key.strip(), timeout=90.0)
            berkas_mem = io.BytesIO(data_bytes)
            berkas_mem.name = nama_file
            transkrip = client.audio.transcriptions.create(
                model="whisper-large-v3-turbo",
                file=berkas_mem,
                language="id",
            )
            teks = (getattr(transkrip, "text", None) or "").strip()
            if not teks:
                return False, "Audio tidak menghasilkan transkrip teks (kemungkinan hening atau terlalu pendek)."
            return True, teks
        except RateLimitError:
            return False, "Kuota gratis audio Groq sedang tercapai sementara. Coba lagi 1 menit."
        except (AuthenticationError, PermissionDeniedError):
            return False, "API Key Groq tidak valid. Periksa kembali di menu Penyedia & Model."
        except Exception:
            return False, "Gagal mentranskripsikan file audio via Groq. Coba format `.mp3`/`.wav` atau pindah ke OpenRouter."

    # Jalur OpenRouter multimodal gratis (input_audio / video_url)
    b64_data = base64.b64encode(data_bytes).decode("utf-8")
    header_tambahan = {
        "HTTP-Referer": "https://studybuddy-ai.streamlit.app",
        "X-Title": "StudyBuddy AI",
    }

    if jenis_media == "audio":
        blok_media = {
            "type": "input_audio",
            "input_audio": {"data": b64_data, "format": ekstensi},
        }
        instruksi = (
            "Dengarkan audio pembelajaran ini dengan saksama. Tuliskan dalam Bahasa Indonesia: "
            "(1) Ringkasan isi materi audio secara lengkap dan akurat, serta "
            "(2) Poin-poin penting, definisi istilah, dan fakta kunci yang disebutkan pembicara."
        )
        kandidat_model = MODEL_AUDIO_OPENROUTER
    else:
        mime_video = f"video/{'quicktime' if ekstensi == 'mov' else ekstensi}"
        blok_media = {
            "type": "video_url",
            "video_url": {"url": f"data:{mime_video};base64,{b64_data}"},
        }
        instruksi = (
            "Amati dan dengarkan video pembelajaran ini dengan saksama. Tuliskan catatan materi lengkap "
            "dalam Bahasa Indonesia berisi: (1) Topik utama video, (2) Penjelasan materi visual/slide & ucapan, "
            "serta (3) Poin-poin penting dan istilah kunci untuk bahan belajar."
        )
        kandidat_model = MODEL_VIDEO_OPENROUTER

    try:
        client = OpenAI(
            base_url=cfg["base_url"],
            api_key=api_key.strip(),
            timeout=90.0,
            default_headers=header_tambahan,
        )
        pesan_terakhir = ""
        for indeks, model_aktif in enumerate(kandidat_model):
            ada_cadangan = indeks < len(kandidat_model) - 1
            try:
                response = client.chat.completions.create(
                    model=model_aktif,
                    messages=[
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": instruksi},
                                blok_media,
                            ],
                        }
                    ],
                    temperature=0.2,
                )
                hasil_teks, err_ekstrak = _ekstrak_konten_openai(response)
                if err_ekstrak:
                    if ada_cadangan:
                        pesan_terakhir = err_ekstrak
                        continue
                    return False, err_ekstrak
                if hasil_teks:
                    return True, hasil_teks
                pesan_terakhir = "Model media mengembalikan respons kosong."
            except RateLimitError:
                pesan_terakhir = "Server gratis media sedang ramai (rate limit). Tunggu 1 menit lalu coba lagi."
                if ada_cadangan:
                    continue
                return False, pesan_terakhir
            except NotFoundError as err:
                if "data policy" in str(err).lower():
                    return (
                        False,
                        "OpenRouter membutuhkan izin privasi model gratis. Aktifkan di "
                        "https://openrouter.ai/settings/privacy lalu coba lagi.",
                    )
                pesan_terakhir = f"Model media `{model_aktif}` tidak tersedia saat ini."
                if ada_cadangan:
                    continue
                return False, pesan_terakhir
            except BadRequestError:
                pesan_terakhir = (
                    "Format atau ukuran media belum didukung oleh model gratis ini. "
                    "Coba potong durasi agar lebih singkat (< 12 MB) atau gunakan tautan YouTube."
                )
                if ada_cadangan:
                    continue
                return False, pesan_terakhir
            except APIError:
                pesan_terakhir = "Server AI media sedang gangguan sementara. Coba beberapa saat lagi."
                if ada_cadangan:
                    continue
                return False, pesan_terakhir

        return False, pesan_terakhir or "Gagal memproses file media. Coba lagi nanti."
    except (AuthenticationError, PermissionDeniedError):
        return False, "API Key OpenRouter tidak valid. Periksa kembali di menu Penyedia & Model."
    except (APIConnectionError, APITimeoutError, ConnectionError, TimeoutError, OSError):
        return False, "Koneksi internet bermasalah atau waktu unggah habis. Periksa jaringan kamu."
    except Exception:
        return False, "Terjadi kendala saat memproses media. Coba file yang lebih kecil atau tautan YouTube."


async def _hasilkan_stream_edge_tts(teks: str, kode_suara: str) -> bytes:
    """Mengambil aliran audio MP3 dari edge-tts ke dalam bytes di memori."""
    komunikator = edge_tts.Communicate(teks, kode_suara)
    potongan_audio = bytearray()
    async for bagian in komunikator.stream():
        if bagian.get("type") == "audio":
            potongan_audio.extend(bagian["data"])
    return bytes(potongan_audio)


def buat_audio_ringkasan(
    teks_markdown: str, label_suara: str = "Gadis (Wanita)"
) -> tuple[bytes | None, str | None, str]:
    """
    Mengubah teks ringkasan Markdown menjadi audio MP3 Bahasa Indonesia yang natural
    memakai edge-tts (suara Neural Gadis/Ardi gratis tanpa API key), dengan fallback ke gTTS.
    """
    teks_polos = re.sub(r"[#*`_>-]+", " ", teks_markdown or "")
    teks_polos = re.sub(r"\s+", " ", teks_polos).strip()
    if not teks_polos:
        return None, "Teks ringkasan kosong.", ""

    # Batasi agar pembuatan audio cepat & ringan (< 3.500 karakter)
    if len(teks_polos) > 3500:
        teks_polos = teks_polos[:3500].rsplit(" ", 1)[0]

    # 1. Coba mesin utama: edge-tts (suara Neural Bahasa Indonesia)
    if edge_tts is not None:
        kode_suara = PILIHAN_SUARA_AUDIO.get(label_suara, "id-ID-GadisNeural")
        loop = asyncio.new_event_loop()
        try:
            audio_bytes = loop.run_until_complete(_hasilkan_stream_edge_tts(teks_polos, kode_suara))
            if audio_bytes:
                return audio_bytes, None, f"Suara Neural: {label_suara}"
        except Exception:
            pass
        finally:
            loop.close()

    # 2. Fallback otomatis ke gTTS bila edge-tts sedang tidak dapat dijangkau
    if gTTS is not None:
        try:
            buffer_mp3 = io.BytesIO()
            tts = gTTS(text=teks_polos, lang="id", slow=False)
            tts.write_to_fp(buffer_mp3)
            buffer_mp3.seek(0)
            return buffer_mp3.read(), None, "Suara cadangan (gTTS)"
        except Exception:
            pass

    return (
        None,
        "Gagal membuat audio ringkasan. Pastikan koneksi internet aktif lalu coba lagi.",
        "",
    )


def _muat_font_slide(ukuran: int, tebal: bool = False):
    """Memuat font TrueType yang rapi untuk Windows maupun Linux Streamlit Cloud."""
    kandidat = (
        [
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
        if tebal
        else [
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    )
    for jalur in kandidat:
        if os.path.exists(jalur):
            try:
                return ImageFont.truetype(jalur, ukuran)
            except Exception:
                continue
    try:
        return ImageFont.load_default(size=ukuran)
    except TypeError:
        return ImageFont.load_default()


def _bersihkan_teks_slide(teks: str) -> str:
    """Menghilangkan simbol Markdown agar rapi ditampilkan di slide & dibacakan suara."""
    bersih = re.sub(r"\*\*(.*?)\*\*", r"\1", teks or "")
    bersih = re.sub(r"`(.*?)`", r"\1", bersih)
    bersih = re.sub(r"^\s*[-*•]\s+", "", bersih)
    return re.sub(r"\s+", " ", bersih).strip()


def _pecah_ringkasan_jadi_slide(
    teks_markdown: str, judul_topik: str, gaya: str
) -> list[dict]:
    """Mengubah ringkasan Markdown menjadi maksimal 7 slide presentasi belajar yang padat."""
    judul_utama = _bersihkan_teks_slide(judul_topik) or "Ringkasan Materi Belajar"
    if len(judul_utama) > 58:
        judul_utama = judul_utama[:55] + "..."

    slides: list[dict] = [
        {
            "is_cover": True,
            "judul": judul_utama,
            "poin": [f"Gaya ringkasan: {gaya}", "Disajikan oleh StudyBuddy AI"],
            "narasi": f"Halo, selamat datang di ringkasan belajar StudyBuddy AI. Berikut pembahasan materi {judul_utama} dengan gaya {gaya}.",
        }
    ]

    # Kelompokkan isi berdasarkan heading ##
    bagian_terkumpul: list[tuple[str, list[str]]] = []
    judul_bagian = "Intisari Materi"
    butir_bagian: list[str] = []

    for baris_mentah in (teks_markdown or "").splitlines():
        baris = baris_mentah.strip()
        if not baris:
            continue
        if baris.startswith("#"):
            if butir_bagian:
                bagian_terkumpul.append((judul_bagian, butir_bagian))
                butir_bagian = []
            judul_bagian = _bersihkan_teks_slide(baris.lstrip("#").strip()) or "Materi Belajar"
        else:
            teks_butir = _bersihkan_teks_slide(baris)
            if teks_butir:
                butir_bagian.append(teks_butir)

    if butir_bagian:
        bagian_terkumpul.append((judul_bagian, butir_bagian))

    # Bagi setiap bagian menjadi potongan maks 3 poin per slide (maks 5 slide isi)
    for jdl, daftar_poin in bagian_terkumpul:
        for i in range(0, len(daftar_poin), 3):
            if len(slides) >= 6:
                break
            potongan = daftar_poin[i : i + 3]
            poin_rapi = [p[:190] + "..." if len(p) > 190 else p for p in potongan]
            label_slide = jdl if i == 0 else f"{jdl} (Lanjutan)"
            narasi_slide = f"{label_slide}. " + ". ".join(poin_rapi)
            slides.append(
                {
                    "is_cover": False,
                    "judul": label_slide,
                    "poin": poin_rapi,
                    "narasi": narasi_slide,
                }
            )
        if len(slides) >= 6:
            break

    slides.append(
        {
            "is_cover": False,
            "judul": "Langkah Belajar Selanjutnya",
            "poin": [
                "Uji pemahamanmu di tab Kuis latihan",
                "Gunakan Penjelas konsep untuk istilah yang masih sulit",
                "Semangat belajar bersama StudyBuddy AI!",
            ],
            "narasi": "Sekian video ringkasan belajar kali ini. Lanjutkan ke tab Kuis latihan untuk menguji pemahamanmu. Semangat belajar!",
        }
    )
    return slides


def _gambar_slide_png(slide: dict, nomor: int, total: int, output_path: Path) -> None:
    """Merender satu gambar slide HD 1280x720 dengan gaya dan logo StudyBuddy AI."""
    lebar, tinggi = 1280, 720
    kanvas = Image.new("RGB", (lebar, tinggi), "#F8FAFC")
    draw = ImageDraw.Draw(kanvas)

    # Pita warna aksen indigo + teal di bagian paling atas
    draw.rectangle([0, 0, lebar // 2, 12], fill="#434EE6")
    draw.rectangle([lebar // 2, 0, lebar, 12], fill="#0D9488")

    # Kartu utama putih di tengah
    draw.rounded_rectangle(
        [56, 44, lebar - 56, tinggi - 44],
        radius=24,
        fill="#FFFFFF",
        outline="#E2E8F0",
        width=2,
    )

    font_badge = _muat_font_slide(20, tebal=True)
    font_judul = _muat_font_slide(44 if slide.get("is_cover") else 36, tebal=True)
    font_isi = _muat_font_slide(27, tebal=False)
    font_kecil = _muat_font_slide(19, tebal=False)

    # Tempel logo StudyBuddy AI di kanan atas (atau tengah atas saat cover)
    if LOGO_PATH.exists():
        try:
            logo_img = Image.open(LOGO_PATH).convert("RGBA")
            target_w = 340 if slide.get("is_cover") else 210
            rasio = target_w / float(logo_img.width)
            logo_kecil = logo_img.resize(
                (target_w, max(1, int(logo_img.height * rasio))),
                Image.Resampling.LANCZOS,
            )
            lx = 104 if slide.get("is_cover") else (lebar - 96 - logo_kecil.width)
            ly = 84 if slide.get("is_cover") else 74
            kanvas.paste(logo_kecil, (lx, ly), logo_kecil)
        except Exception:
            pass

    # Lencana nomor slide
    teks_lencana = f"Slide {nomor} / {total}"
    lx_badge = 104
    ly_badge = 185 if slide.get("is_cover") else 82
    draw.rounded_rectangle(
        [lx_badge, ly_badge, lx_badge + 165, ly_badge + 40],
        radius=20,
        fill="#EEF2FF",
        outline="#C7D2FE",
        width=1,
    )
    draw.text((lx_badge + 24, ly_badge + 8), teks_lencana, fill="#434EE6", font=font_badge)

    # Judul slide dengan word-wrap aman
    y_kursor = (ly_badge + 64) if slide.get("is_cover") else 148
    for baris_jdl in textwrap.wrap(slide["judul"], width=36)[:3]:
        draw.text((104, y_kursor), baris_jdl, fill="#1E293B", font=font_judul)
        y_kursor += 54 if slide.get("is_cover") else 46

    draw.line([(104, y_kursor + 8), (lebar - 104, y_kursor + 8)], fill="#E2E8F0", width=2)
    y_kursor += 34

    # Poin-poin isi slide
    batas_y = tinggi - 92
    for teks_poin in slide.get("poin", []):
        if y_kursor >= batas_y - 24:
            break
        if not slide.get("is_cover"):
            draw.ellipse([108, y_kursor + 11, 122, y_kursor + 25], fill="#0D9488")
        x_teks = 104 if slide.get("is_cover") else 142
        for baris in textwrap.wrap(teks_poin, width=62)[:4]:
            if y_kursor >= batas_y:
                break
            draw.text((x_teks, y_kursor), baris, fill="#334155", font=font_isi)
            y_kursor += 36
        y_kursor += 14

    # Progress bar bawah
    lebar_bar = lebar - 208
    progres_w = int(lebar_bar * (nomor / max(1, total)))
    draw.rounded_rectangle([104, tinggi - 68, 104 + lebar_bar, tinggi - 58], radius=5, fill="#E2E8F0")
    draw.rounded_rectangle([104, tinggi - 68, 104 + max(16, progres_w), tinggi - 58], radius=5, fill="#434EE6")
    draw.text((104, tinggi - 96), "StudyBuddy AI · Video Ringkasan Belajar", fill="#64748B", font=font_kecil)

    kanvas.save(output_path, format="PNG")


def buat_video_ringkasan(
    teks_markdown: str,
    judul_topik: str = "Ringkasan Materi Belajar",
    gaya: str = "Ringkas",
    label_suara: str = "Gadis (Wanita)",
) -> tuple[bytes | None, str | None, str]:
    """
    Membuat video presentasi HD 720p (.mp4) dari ringkasan belajar lengkap dengan slide
    dan narasi suara Bahasa Indonesia gratis (edge-tts + ffmpeg).
    """
    if Image is None or ImageDraw is None or ImageFont is None:
        return None, "Library `Pillow` belum terpasang untuk menggambar slide video.", ""

    ffmpeg_exe = None
    if imageio_ffmpeg is not None:
        try:
            ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            ffmpeg_exe = None
    if not ffmpeg_exe:
        ffmpeg_exe = shutil.which("ffmpeg")
    if not ffmpeg_exe:
        return None, "Mesin `ffmpeg` (`imageio-ffmpeg`) belum tersedia untuk merender video MP4.", ""

    slides = _pecah_ringkasan_jadi_slide(teks_markdown, judul_topik, gaya)
    if not slides:
        return None, "Ringkasan kosong sehingga video tidak dapat dibuat.", ""

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            daftar_segmen: list[Path] = []
            info_suara_terakhir = label_suara

            for idx, slide in enumerate(slides, start=1):
                png_path = tmp_path / f"slide_{idx}.png"
                mp3_path = tmp_path / f"audio_{idx}.mp3"
                seg_path = tmp_path / f"seg_{idx}.mp4"

                _gambar_slide_png(slide, idx, len(slides), png_path)

                audio_bytes, err_audio, info_suara = buat_audio_ringkasan(slide["narasi"], label_suara)
                if err_audio or not audio_bytes:
                    return None, err_audio or "Gagal membuat narasi suara slide.", ""
                info_suara_terakhir = info_suara
                mp3_path.write_bytes(audio_bytes)

                cmd_seg = [
                    ffmpeg_exe,
                    "-y",
                    "-loop",
                    "1",
                    "-framerate",
                    "2",
                    "-i",
                    str(png_path),
                    "-i",
                    str(mp3_path),
                    "-c:v",
                    "libx264",
                    "-preset",
                    "ultrafast",
                    "-tune",
                    "stillimage",
                    "-vf",
                    "scale=1280:720,format=yuv420p",
                    "-r",
                    "10",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "128k",
                    "-ar",
                    "44100",
                    "-ac",
                    "2",
                    "-shortest",
                    str(seg_path),
                ]
                res = subprocess.run(
                    cmd_seg,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                if res.returncode != 0 or not seg_path.exists():
                    return None, "Gagal merender segmen video. Coba ringkas ulang materi lebih singkat.", ""
                daftar_segmen.append(seg_path)

            list_file = tmp_path / "concat.txt"
            list_file.write_text(
                "\n".join(f"file '{seg.as_posix()}'" for seg in daftar_segmen),
                encoding="utf-8",
            )
            final_mp4 = tmp_path / "studybuddy_ringkasan.mp4"
            cmd_concat = [
                ffmpeg_exe,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_file),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(final_mp4),
            ]
            res_concat = subprocess.run(
                cmd_concat,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=60,
            )
            if res_concat.returncode != 0 or not final_mp4.exists():
                return None, "Gagal menggabungkan video ringkasan.", ""

            mp4_bytes = final_mp4.read_bytes()
            info_video = f"Video HD 720p · {len(slides)} slide · {info_suara_terakhir}"
            return mp4_bytes, None, info_video

    except subprocess.TimeoutExpired:
        return None, "Waktu pembuatan video habis. Coba ringkasan gaya Ringkas agar durasi lebih singkat.", ""
    except Exception:
        return None, "Terjadi kendala saat membuat video ringkasan. Silakan coba lagi.", ""


def ambil_teks_dari_url(url: str) -> dict:
    """Mengambil konten teks utama dari halaman web publik (atau transkrip otomatis jika link YouTube)."""
    if ekstrak_video_id_youtube(url):
        return ambil_transkrip_youtube(url)

    url_bersih = url.strip()
    if url_bersih and not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", url_bersih):
        url_bersih = "https://" + url_bersih

    aman, alasan = _url_publik_aman(url_bersih)
    if not aman:
        return {"judul": "", "teks": "", "error": alasan}

    try:
        req = urllib.request.Request(
            url_bersih,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
                ),
                "Accept": "text/html,text/plain;q=0.9,*/*;q=0.8",
            },
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            content_type = (resp.headers.get("Content-Type") or "").lower()
            raw_bytes = resp.read(1_500_000)

        teks_mentah = raw_bytes.decode("utf-8", errors="replace")
        domain = urllib.parse.urlparse(url_bersih).netloc or "Situs web"

        if "text/plain" in content_type:
            teks_jadi = teks_mentah.strip()
            judul_jadi = domain
        else:
            parser = _EkstraktorTeksHTML()
            parser.feed(teks_mentah)
            judul_jadi = re.sub(r"\s+", " ", "".join(parser.judul_bagian)).strip() or domain
            teks_gabungan = "".join(parser.teks_bagian)
            teks_jadi = re.sub(r"[ \t]+", " ", teks_gabungan)
            teks_jadi = re.sub(r"\n{3,}", "\n\n", teks_jadi).strip()

        if len(teks_jadi) < MIN_WEB_TEXT_CHARS:
            return {
                "judul": judul_jadi,
                "teks": "",
                "error": (
                    f"Teks dari `{domain}` terlalu sedikit (kemungkinan halaman memerlukan JavaScript "
                    "atau login). Salin teks artikelnya lalu masukkan lewat mode **Teks disalin**."
                ),
            }

        return {"judul": judul_jadi, "teks": teks_jadi, "error": None}

    except urllib.error.HTTPError as err:
        return {
            "judul": "",
            "teks": "",
            "error": f"Situs menolak akses (HTTP {err.code}). Coba salin teksnya lewat mode **Teks disalin**.",
        }
    except (urllib.error.URLError, TimeoutError, OSError):
        return {
            "judul": "",
            "teks": "",
            "error": "Tautan web tidak dapat dijangkau atau waktu tunggu habis. Periksa URL dan koneksi.",
        }
    except Exception:
        return {
            "judul": "",
            "teks": "",
            "error": "Gagal membaca halaman web ini. Coba tautan lain atau pakai mode **Teks disalin**.",
        }


# ==============================================================================
# KOMUNIKASI DENGAN AI API (OPENROUTER / GROQ VIA OPENAI SDK)
# ==============================================================================
def _terjemahkan_error_bad_request(err: BadRequestError) -> str:
    """Mengubah BadRequestError menjadi pesan yang mudah dipahami pemula."""
    pesan = str(err).lower()
    if "context" in pesan or "token" in pesan or "too large" in pesan or "length" in pesan:
        return (
            "Materi gabungan melebihi batas panjang model gratis. "
            "Matikan centang sebagian sumber di panel kanan atau pilih model lain di Penyedia & Model."
        )
    return (
        "Permintaan tidak dapat diproses oleh model saat ini. "
        "Coba ulangi atau pilih model lain di menu Penyedia & Model."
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
            "API Key belum tersedia. Klik tombol **Penyedia & Model** di bagian bawah sidebar kiri untuk mengaturnya.",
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

    header_tambahan = None
    if "OpenRouter" in provider_name:
        header_tambahan = {
            "HTTP-Referer": "https://studybuddy-ai.streamlit.app",
            "X-Title": "StudyBuddy AI",
        }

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
                    if json_mode and "response_format" in str(err).lower():
                        argumen.pop("response_format", None)
                        response = client.chat.completions.create(**argumen)
                    else:
                        raise

                if not hasattr(response, "choices"):
                    pesan_terakhir = (
                        f"Server `{provider_name}` mengembalikan respons yang tidak valid. "
                        "Coba ganti penyedia atau model di menu Penyedia & Model."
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
                    "Tunggu sekitar 1 menit lalu coba lagi, atau ganti model di menu Penyedia & Model."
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
                    f"Model `{model_aktif}` tidak tersedia pada penyedia `{provider_name}`. "
                    "Silakan pilih model lain di menu Penyedia & Model."
                )
                if ada_cadangan:
                    continue
                return False, pesan_terakhir
            except APIError as err:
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
            "Periksa kembali key kamu di menu Penyedia & Model atau Streamlit Secrets.",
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
            "Terjadi kendala tak terduga saat memanggil AI. Silakan coba ulang atau ganti model.",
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

    teks_bersih = re.sub(r"^```(?:json)?\s*", "", teks, flags=re.IGNORECASE)
    teks_bersih = re.sub(r"\s*```$", "", teks_bersih).strip()

    data = None
    try:
        data = json.loads(teks_bersih)
    except json.JSONDecodeError:
        cocok_obj = re.search(r"\{.*\}", teks_bersih, flags=re.DOTALL)
        cocok_arr = re.search(r"\[.*\]", teks_bersih, flags=re.DOTALL)
        kandidat = cocok_obj.group(0) if cocok_obj else (cocok_arr.group(0) if cocok_arr else None)
        if kandidat:
            try:
                data = json.loads(kandidat)
            except json.JSONDecodeError:
                data = None

    if data is None:
        return (
            None,
            "Format jawaban AI untuk kuis belum berbentuk JSON yang valid. "
            "Klik tombol **Buat kuis latihan** sekali lagi untuk mencoba ulang.",
        )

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
            "Silakan klik **Buat kuis latihan** lagi.",
        )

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
            "Silakan klik **Buat kuis latihan** untuk membuat ulang.",
        )

    return soal_valid, None


# ==============================================================================
# GAYA SIDEBAR AUTO-HOVER, PANEL KANAN, & DIALOG (PENGATURAN + TAMBAH SUMBER)
# ==============================================================================
def terapkan_gaya_sidebar_hover() -> None:
    """
    Membuat sidebar di desktop terlipat rapi menjadi strip tipis di sisi kiri lalu terbuka
    saat kursor mendekat, serta menata panel sumber kanan dan tombol berbentuk pil.
    """
    st.html(
        """
        <style>
        /* Tombol berbentuk pil di sidebar kiri dan panel sumber kanan */
        .st-key-btn_percakapan_baru button,
        .st-key-btn_tambah_sumber button {
            border-radius: 999px !important;
            font-weight: 600 !important;
        }
        .st-key-btn_penyedia_model button {
            border-radius: 999px !important;
            background-color: #EEF2FF !important;
            border-color: #C7D2FE !important;
            color: #3730A3 !important;
            font-weight: 600 !important;
        }
        .st-key-btn_penyedia_model button:hover {
            background-color: #E0E7FF !important;
            border-color: #434EE6 !important;
        }

        /* Panel sumber kanan dengan latar lembut selaras tema */
        .st-key-panel_sumber_kanan {
            background-color: #F8FAFC !important;
        }

        /* Perilaku sidebar terbuka otomatis saat kursor mendekat (khusus desktop) */
        @media (min-width: 769px) and (hover: hover) {
            section[data-testid="stSidebar"] {
                position: fixed !important;
                top: 0 !important;
                left: 0 !important;
                height: 100vh !important;
                z-index: 999 !important;
                width: 46px !important;
                min-width: 46px !important;
                max-width: 46px !important;
                overflow: hidden !important;
                border-right: 1px solid #E2E8F0 !important;
                box-shadow: 2px 0 10px rgba(15, 23, 42, 0.04) !important;
                transition: width 0.24s cubic-bezier(0.4, 0, 0.2, 1),
                            min-width 0.24s cubic-bezier(0.4, 0, 0.2, 1),
                            max-width 0.24s cubic-bezier(0.4, 0, 0.2, 1),
                            box-shadow 0.24s ease !important;
            }

            /* Indikator strip lembut di tepi kiri agar pengguna tahu ada panel histori */
            section[data-testid="stSidebar"]::after {
                content: "›";
                position: absolute;
                top: 50%;
                left: 50%;
                transform: translate(-50%, -50%);
                width: 26px;
                height: 52px;
                border-radius: 999px;
                background: #EEF2FF;
                border: 1px solid #C7D2FE;
                color: #434EE6;
                font-size: 20px;
                font-weight: 700;
                display: flex;
                align-items: center;
                justify-content: center;
                pointer-events: none;
                opacity: 1;
                transition: opacity 0.16s ease;
            }

            section[data-testid="stSidebar"]:hover,
            section[data-testid="stSidebar"]:focus-within {
                width: 292px !important;
                min-width: 292px !important;
                max-width: 292px !important;
                box-shadow: 10px 0 30px rgba(15, 23, 42, 0.14) !important;
            }

            section[data-testid="stSidebar"]:hover::after,
            section[data-testid="stSidebar"]:focus-within::after {
                opacity: 0;
            }

            section[data-testid="stSidebar"] [data-testid="stSidebarContent"] {
                width: 292px !important;
                opacity: 0;
                pointer-events: none;
                transition: opacity 0.18s ease;
            }

            section[data-testid="stSidebar"]:hover [data-testid="stSidebarContent"],
            section[data-testid="stSidebar"]:focus-within [data-testid="stSidebarContent"] {
                opacity: 1;
                pointer-events: auto;
            }

            /* Beri ruang aman di kiri konten utama agar tidak tertutup strip 46px */
            [data-testid="stAppViewContainer"] .stMain {
                padding-left: 46px !important;
            }
        }

        /* Atur tinggi area riwayat berbasis tinggi layar (100vh) agar footer selalu di dasar sidebar */
        .st-key-sidebar_histori_list {
            min-height: max(180px, calc(100vh - 305px)) !important;
            max-height: max(180px, calc(100vh - 305px)) !important;
            overflow-y: auto !important;
            padding-right: 4px !important;
        }
        .st-key-sidebar_footer {
            padding-top: 12px !important;
            border-top: 1px solid #E2E8F0 !important;
        }
        </style>
        """
    )


@st.dialog("Pengaturan penyedia & model")
def tampilkan_dialog_pengaturan() -> None:
    """Menampilkan modal pengaturan penyedia AI, pilihan model, dan API key."""
    provider_sekarang = st.session_state.get("provider_aktif", DAFTAR_PROVIDER[0])
    if provider_sekarang not in KONFIGURASI_PROVIDER:
        provider_sekarang = DAFTAR_PROVIDER[0]

    provider_pilihan = st.selectbox(
        "Penyedia AI gratis",
        options=DAFTAR_PROVIDER,
        index=DAFTAR_PROVIDER.index(provider_sekarang),
        help="OpenRouter memakai auto-router model gratis (openrouter/free); Groq tersedia sebagai cadangan.",
    )

    cfg = KONFIGURASI_PROVIDER[provider_pilihan]
    daftar_model = cfg["models"]
    model_sekarang = st.session_state.get("model_aktif", cfg["default_model"])
    indeks_model = (
        daftar_model.index(model_sekarang)
        if model_sekarang in daftar_model
        else daftar_model.index(cfg["default_model"])
    )

    model_pilihan = st.selectbox(
        "Model AI",
        options=daftar_model,
        index=indeks_model,
        help="Pilih model cadangan jika ingin mencoba variasi jawaban.",
    )

    st.space("small")
    api_key_otomatis, sumber_key = ambil_api_key_otomatis(provider_pilihan)
    input_kunci_lokal = st.session_state.get("api_keys_lokal", {}).get(cfg["secret_key"], "")

    if api_key_otomatis:
        st.badge("API tersambung", icon=":material/check_circle:", color="green")
        st.caption(f"Sumber aman: {sumber_key}")
    else:
        st.badge("Perlu API key lokal", icon=":material/vpn_key:", color="orange")
        input_kunci_lokal = st.text_input(
            cfg["label_kunci"],
            value=input_kunci_lokal,
            type="password",
            placeholder=cfg["placeholder_kunci"],
            help=cfg["info_kunci"],
            key=f"dialog_key_{cfg['secret_key']}",
        )
        st.caption(f"{cfg['info_kunci']} [Buat API key gratis di sini]({cfg['tautan_kunci']})")

    with st.expander("Ruang lingkup versi 1", icon=":material/info:"):
        st.markdown(
            "- **Fokus inti:** Ringkasan terstruktur + audio TTS, kuis interaktif, dan penjelas konsep dari banyak sumber (PDF, web, YouTube, audio/video).\n"
            "- **Anti-halusinasi:** Jawaban bertumpu pada sumber yang kamu tambahkan.\n"
            "- **Batasan V1:** Tanpa login akun, tanpa database permanen, dan tanpa OCR PDF hasil scan."
        )

    kolom_hapus, kolom_simpan = st.columns([1, 1.3], vertical_alignment="center")
    with kolom_hapus:
        if st.button(
            "Hapus semua riwayat",
            icon=":material/delete_sweep:",
            type="tertiary",
            width="stretch",
            key="btn_hapus_semua_histori",
        ):
            st.session_state["daftar_sesi"] = []
            mulai_sesi_baru()
            st.rerun()

    with kolom_simpan:
        if st.button(
            "Simpan pengaturan",
            icon=":material/check:",
            type="primary",
            width="stretch",
            key="btn_simpan_pengaturan",
        ):
            st.session_state["provider_aktif"] = provider_pilihan
            st.session_state["model_aktif"] = model_pilihan
            if not api_key_otomatis:
                st.session_state["api_keys_lokal"][cfg["secret_key"]] = input_kunci_lokal.strip()
            st.toast("Pengaturan penyedia & model disimpan.", icon=":material/check_circle:")
            st.rerun()


@st.dialog("Tambahkan sumber belajar", width="large", icon=":material/library_add:")
def tampilkan_dialog_sumber() -> None:
    """Modal multi-sumber (seperti NotebookLM) untuk menambahkan PDF/TXT/MD, tautan web, atau teks disalin."""
    daftar_sumber = st.session_state.get("daftar_sumber", [])
    sisa_slot = MAX_SUMBER - len(daftar_sumber)

    st.caption(
        "Tambahkan satu atau beberapa materi referensi (file PDF/teks, tautan artikel web, atau catatan langsung)."
    )

    if sisa_slot <= 0:
        st.warning(
            f"Kapasitas maksimal {MAX_SUMBER} sumber per sesi sudah penuh. "
            "Hapus salah satu sumber di panel kanan jika ingin menambah sumber baru.",
            title="Batas sumber tercapai",
            icon=":material/warning:",
        )
        st.progress(1.0)
        st.caption(f"{len(daftar_sumber)}/{MAX_SUMBER} sumber ditambahkan")
        return

    mode_sumber = st.segmented_control(
        "Pilih jenis sumber",
        options=[
            ":material/upload_file: Upload file",
            ":material/language: Situs web",
            ":material/play_circle: Audio & Video",
            ":material/content_paste: Teks disalin",
        ],
        default=":material/upload_file: Upload file",
        selection_mode="single",
        required=True,
        key="mode_tambah_sumber_ctrl",
    )
    mode_aktif = mode_sumber or ":material/upload_file: Upload file"

    # Mode 1: Upload satu atau banyak file (PDF berbasis teks, TXT, MD)
    if "Upload file" in mode_aktif:
        file_terpilih = st.file_uploader(
            "Tarik lalu lepas file atau klik untuk memilih (bisa lebih dari 1 file)",
            type=["pdf", "txt", "md"],
            accept_multiple_files=True,
            key=f"dialog_uploader_{st.session_state.get('dialog_uploader_versi', 0)}",
            help="Jenis file yang didukung: PDF berbasis teks, TXT, dan Markdown (.md).",
        )
        if st.button(
            "Tambahkan file terpilih",
            icon=":material/add_circle:",
            type="primary",
            width="stretch",
            key="btn_proses_upload_sumber",
        ):
            if not file_terpilih:
                st.warning("Pilih minimal satu file PDF, TXT, atau MD terlebih dahulu.")
            else:
                berhasil_tambah = 0
                for berkas in file_terpilih:
                    if len(st.session_state.get("daftar_sumber", [])) >= MAX_SUMBER:
                        st.warning(f"Batas maksimal {MAX_SUMBER} sumber tercapai; sisa file dilewati.")
                        break

                    ekstensi = Path(berkas.name).suffix.lower()
                    if ekstensi == ".pdf":
                        hasil_pdf = ekstrak_teks_pdf(berkas)
                        if hasil_pdf["error"]:
                            st.error(f"**{berkas.name}**: {hasil_pdf['error']}")
                        elif hasil_pdf["is_scan"]:
                            st.warning(
                                f"**{berkas.name}** tampaknya berupa PDF hasil scan tanpa lapisan teks "
                                "(Versi 1 belum mendukung OCR). Gunakan mode **Teks disalin** untuk file ini."
                            )
                        else:
                            tambah_sumber_ke_sesi(
                                judul=berkas.name,
                                tipe="pdf",
                                teks=hasil_pdf["teks"],
                                meta=f"PDF · {hasil_pdf['halaman_terbaca']} hal · {len(hasil_pdf['teks']):,} kar",
                            )
                            berhasil_tambah += 1
                    else:
                        berkas.seek(0)
                        raw_bytes = berkas.read()
                        try:
                            teks_berkas = raw_bytes.decode("utf-8")
                        except UnicodeDecodeError:
                            teks_berkas = raw_bytes.decode("latin-1", errors="replace")

                        teks_berkas = teks_berkas.strip()
                        if not teks_berkas:
                            st.warning(f"**{berkas.name}** kosong dan tidak memiliki teks.")
                        else:
                            tambah_sumber_ke_sesi(
                                judul=berkas.name,
                                tipe="file",
                                teks=teks_berkas,
                                meta=f"{ekstensi.upper().lstrip('.')} · {len(teks_berkas):,} kar",
                            )
                            berhasil_tambah += 1

                if berhasil_tambah > 0:
                    st.session_state["dialog_uploader_versi"] += 1
                    simpan_sesi_aktif_ke_histori()
                    st.toast(f"{berhasil_tambah} file berhasil ditambahkan ke sumber.", icon=":material/check_circle:")
                    st.rerun()

    # Mode 2: Ambil teks dari satu atau beberapa tautan situs web
    elif "Situs web" in mode_aktif:
        daftar_url_teks = st.text_area(
            "Masukkan tautan situs web (boleh lebih dari 1, pisahkan dengan baris baru)",
            height=120,
            placeholder="https://id.wikipedia.org/wiki/Fotosintesis\nhttps://...",
            key="input_url_sumber",
        )
        if st.button(
            "Ambil & tambahkan dari web",
            icon=":material/travel_explore:",
            type="primary",
            width="stretch",
            key="btn_proses_web_sumber",
        ):
            daftar_url = [u.strip() for u in daftar_url_teks.splitlines() if u.strip()]
            if not daftar_url:
                st.warning("Masukkan minimal satu alamat URL halaman web.")
            else:
                berhasil_web = 0
                with st.spinner("Sedang mengambil teks dari situs web..."):
                    for tautan in daftar_url:
                        if len(st.session_state.get("daftar_sumber", [])) >= MAX_SUMBER:
                            st.warning(f"Batas maksimal {MAX_SUMBER} sumber tercapai.")
                            break
                        hasil_web = ambil_teks_dari_url(tautan)
                        if hasil_web["error"]:
                            st.error(f"**{tautan}**: {hasil_web['error']}")
                        else:
                            domain = urllib.parse.urlparse(
                                tautan if "://" in tautan else "https://" + tautan
                            ).netloc
                            tambah_sumber_ke_sesi(
                                judul=hasil_web["judul"] or domain,
                                tipe="web",
                                teks=hasil_web["teks"],
                                meta=f"Web ({domain}) · {len(hasil_web['teks']):,} kar",
                            )
                            berhasil_web += 1

                if berhasil_web > 0:
                    simpan_sesi_aktif_ke_histori()
                    st.toast(f"{berhasil_web} sumber web berhasil ditambahkan.", icon=":material/check_circle:")
                    st.rerun()

    # Mode 3: Sumber Audio & Video (link YouTube atau file audio/video singkat)
    elif "Audio & Video" in mode_aktif:
        st.markdown("**:material/smart_display: Dari tautan video YouTube (gratis & cepat)**")
        url_yt = st.text_input(
            "Masukkan link YouTube yang memiliki subtitle/CC",
            placeholder="https://www.youtube.com/watch?v=... atau https://youtu.be/...",
            key="input_youtube_sumber",
        )
        if st.button(
            "Ambil transkrip video YouTube",
            icon=":material/subtitles:",
            type="primary",
            width="stretch",
            key="btn_proses_yt_sumber",
        ):
            if not url_yt.strip():
                st.warning("Tempel tautan video YouTube terlebih dahulu.")
            else:
                with st.spinner("Mengambil transkrip video YouTube..."):
                    hasil_yt = ambil_transkrip_youtube(url_yt)
                if hasil_yt["error"]:
                    st.error(hasil_yt["error"])
                else:
                    tambah_sumber_ke_sesi(
                        judul=hasil_yt["judul"],
                        tipe="video",
                        teks=hasil_yt["teks"],
                        meta=f"YouTube · {len(hasil_yt['teks']):,} kar",
                    )
                    simpan_sesi_aktif_ke_histori()
                    st.toast("Transkrip YouTube berhasil ditambahkan ke sumber!", icon=":material/check_circle:")
                    st.rerun()

        st.divider()
        st.markdown("**:material/graphic_eq: Atau unggah file Audio / Video singkat (maks. 12 MB)**")
        st.caption(
            "Audio/video akan dirangkum AI menjadi catatan teks agar bisa diringkas, dibuat kuis, dan ditanyakan."
        )
        file_media = st.file_uploader(
            "Pilih file audio (.mp3, .wav, .m4a, .ogg) atau video (.mp4, .webm, .mov)",
            type=["mp3", "wav", "m4a", "ogg", "mp4", "webm", "mov"],
            key=f"dialog_media_uploader_{st.session_state.get('dialog_uploader_versi', 0)}",
        )
        if st.button(
            "Proses & ringkas media ke sumber",
            icon=":material/auto_awesome:",
            type="secondary",
            width="stretch",
            key="btn_proses_media_sumber",
        ):
            if file_media is None:
                st.warning("Pilih file audio atau video terlebih dahulu.")
            else:
                ekstensi = Path(file_media.name).suffix.lower().lstrip(".")
                jenis = "audio" if ekstensi in {"mp3", "wav", "m4a", "ogg"} else "video"
                api_key_aktif, provider_aktif, _ = ambil_konfigurasi_ai_aktif()
                file_media.seek(0)
                isi_bytes = file_media.read()
                with st.spinner(f"AI sedang menganalisis {jenis} `{file_media.name}`..."):
                    sukses_m, hasil_m = proses_media_dengan_ai(
                        nama_file=file_media.name,
                        data_bytes=isi_bytes,
                        jenis_media=jenis,
                        api_key=api_key_aktif,
                        provider_name=provider_aktif,
                    )
                if not sukses_m:
                    st.error(hasil_m)
                else:
                    tambah_sumber_ke_sesi(
                        judul=file_media.name,
                        tipe=jenis,
                        teks=hasil_m,
                        meta=f"{jenis.capitalize()} AI · {len(hasil_m):,} kar",
                    )
                    st.session_state["dialog_uploader_versi"] += 1
                    simpan_sesi_aktif_ke_histori()
                    st.toast(f"Sumber {jenis} berhasil ditambahkan!", icon=":material/check_circle:")
                    st.rerun()

    # Mode 4: Teks yang disalin langsung
    else:
        judul_catatan = st.text_input(
            "Judul sumber (opsional)",
            placeholder="Contoh: Catatan Biologi Bab 3 — Fotosintesis",
            key="input_judul_teks_sumber",
        )
        isi_catatan = st.text_area(
            "Tempel teks catatan atau materi",
            height=165,
            placeholder="Tempel ringkasan bab buku, materi dosen, atau catatan belajar kamu di sini...",
            key="input_isi_teks_sumber",
        )
        if st.button(
            "Tambahkan teks sebagai sumber",
            icon=":material/note_add:",
            type="primary",
            width="stretch",
            key="btn_proses_teks_sumber",
        ):
            isi_bersih = isi_catatan.strip()
            if not isi_bersih:
                st.warning("Kotak teks catatan masih kosong.")
            else:
                judul_jadi = judul_catatan.strip() or (
                    next((b.strip() for b in isi_bersih.splitlines() if b.strip()), "Catatan teks")
                )
                tambah_sumber_ke_sesi(
                    judul=judul_jadi,
                    tipe="teks",
                    teks=isi_bersih,
                    meta=f"Teks · {len(isi_bersih):,} kar",
                )
                simpan_sesi_aktif_ke_histori()
                st.toast("Catatan teks berhasil ditambahkan ke sumber.", icon=":material/check_circle:")
                st.rerun()

    st.space("small")
    jumlah_kini = len(st.session_state.get("daftar_sumber", []))
    st.progress(min(jumlah_kini / MAX_SUMBER, 1.0))
    st.caption(f"{jumlah_kini}/{MAX_SUMBER} sumber ditambahkan")


# ==============================================================================
# KOMPONEN ANTARMUKA PENGGUNA (3 PANEL: HISTORI KIRI · KERJA TENGAH · SUMBER KANAN)
# ==============================================================================
def render_sidebar() -> tuple[str, str, str]:
    """
    Menampilkan panel kiri auto-hover berisi tombol Percakapan baru, daftar riwayat sesi,
    dan tombol Penyedia & Model di bagian bawah.
    """
    terapkan_gaya_sidebar_hover()

    if LOGO_PATH.exists():
        st.logo(
            str(LOGO_PATH),
            size="large",
            icon_image=str(ICON_PATH) if ICON_PATH.exists() else None,
        )

    api_key_aktif, provider_aktif, model_aktif = ambil_konfigurasi_ai_aktif()

    with st.sidebar:
        if st.button(
            "Percakapan baru",
            icon=":material/add:",
            type="primary",
            width="stretch",
            key="btn_percakapan_baru",
        ):
            mulai_sesi_baru()
            st.rerun()

        st.space("small")

        daftar_sesi = st.session_state.get("daftar_sesi", [])
        sesi_aktif_id = st.session_state.get("sesi_aktif_id")

        with st.container(
            horizontal=True,
            horizontal_alignment="distribute",
            vertical_alignment="center",
        ):
            st.caption(f"**Riwayat belajar ({len(daftar_sesi)})**")
            if api_key_aktif:
                st.badge("Siap", color="green")
            else:
                st.badge("Butuh key", color="orange")

        with st.container(key="sidebar_histori_list", border=False):
            if not daftar_sesi:
                st.caption(
                    "Belum ada riwayat tersimpan. Buat ringkasan, kuis, atau tanya konsep "
                    "agar sesi otomatis tersimpan di sini."
                )
            else:
                for sesi in daftar_sesi:
                    sedang_aktif = sesi.get("id") == sesi_aktif_id
                    kolom_item, kolom_tutup = st.columns([5.2, 1], vertical_alignment="center", gap="small")
                    with kolom_item:
                        label_sesi = f"{sesi['judul']} · {sesi['diperbarui']}"
                        if st.button(
                            label_sesi,
                            icon=":material/history:",
                            type="primary" if sedang_aktif else "secondary",
                            width="stretch",
                            key=f"btn_histori_{sesi['id']}",
                        ):
                            muat_sesi_dari_histori(sesi["id"])
                            st.rerun()
                    with kolom_tutup:
                        if st.button(
                            "",
                            icon=":material/close:",
                            type="tertiary",
                            help="Hapus riwayat ini",
                            key=f"btn_hapus_histori_{sesi['id']}",
                        ):
                            hapus_sesi_dari_histori(sesi["id"])
                            st.rerun()

        with st.container(key="sidebar_footer", border=False):
            st.caption(f"Model aktif: `{model_aktif}`")
            if st.button(
                "Penyedia & Model",
                icon=":material/settings:",
                type="secondary",
                width="stretch",
                key="btn_penyedia_model",
            ):
                tampilkan_dialog_pengaturan()

    return api_key_aktif, provider_aktif, model_aktif


def render_hero_header() -> None:
    """Menampilkan banner header utama beserta logo StudyBuddy AI dan lencana ringkas."""
    with st.container():
        if LOGO_PATH.exists():
            st.image(str(LOGO_PATH), width=275, alt="Logo StudyBuddy AI")
        else:
            st.title("StudyBuddy AI", icon=":material/school:")

        st.markdown(
            "Ubah cara belajarmu dari **membaca pasif** menjadi **latihan aktif** "
            "dari banyak sumber belajar sekaligus."
        )
        with st.container(horizontal=True):
            st.badge("Multi-sumber (PDF · Web · Audio/Video)", icon=":material/verified:", color="primary")
            st.badge("Ringkasan · Kuis · Konsep", icon=":material/auto_awesome:", color="green")
            st.badge("100% tier gratis", icon=":material/bolt:", color="blue")


def render_panel_sumber_kanan() -> None:
    """
    Merender panel kanan (seperti GAMBAR1.jpg) yang menampilkan daftar sumber aktif
    beserta tombol Tambahkan sumber untuk membuka modal multi-sumber.
    """
    daftar_sumber = st.session_state.get("daftar_sumber", [])
    jumlah_total = len(daftar_sumber)
    jumlah_aktif = sum(1 for s in daftar_sumber if s.get("aktif", True))

    ikon_tipe = {
        "pdf": ":material/picture_as_pdf:",
        "web": ":material/language:",
        "audio": ":material/graphic_eq:",
        "video": ":material/smart_display:",
        "file": ":material/description:",
        "teks": ":material/notes:",
    }

    with st.container(key="panel_sumber_kanan", border=True):
        with st.container(
            horizontal=True,
            horizontal_alignment="distribute",
            vertical_alignment="center",
        ):
            st.subheader("Sumber", icon=":material/library_books:")
            st.badge(
                f"{jumlah_aktif}/{jumlah_total} aktif",
                color="green" if jumlah_aktif > 0 else "gray",
            )

        st.caption("Centang sumber yang ingin dijadikan rujukan AI.")

        if not daftar_sumber:
            with st.container(border=True):
                st.caption(
                    "Belum ada sumber materi. Klik tombol **Tambahkan sumber** di bawah "
                    "untuk menambah file PDF, tautan situs web, atau teks catatan."
                )
        else:
            for sumber in daftar_sumber:
                sid = sumber["id"]
                ikon = ikon_tipe.get(sumber.get("tipe", "teks"), ":material/description:")
                with st.container(border=True):
                    kolom_cek, kolom_del = st.columns([5.5, 1], vertical_alignment="center", gap="small")
                    with kolom_cek:
                        aktif_baru = st.checkbox(
                            sumber["judul"],
                            value=bool(sumber.get("aktif", True)),
                            key=f"chk_sumber_{sid}",
                        )
                        sumber["aktif"] = aktif_baru
                    with kolom_del:
                        if st.button(
                            "",
                            icon=":material/close:",
                            type="tertiary",
                            help="Hapus sumber ini",
                            key=f"btn_hapus_sumber_{sid}",
                        ):
                            hapus_sumber(sid)
                            simpan_sesi_aktif_ke_histori()
                            st.rerun()

                    st.caption(f"{ikon} {sumber.get('meta', '')}")

        st.space("small")
        if st.button(
            "Tambahkan sumber",
            icon=":material/add:",
            type="primary",
            width="stretch",
            key="btn_tambah_sumber",
        ):
            tampilkan_dialog_sumber()

        st.progress(min(jumlah_total / MAX_SUMBER, 1.0))
        with st.container(
            horizontal=True,
            horizontal_alignment="distribute",
            vertical_alignment="center",
        ):
            st.caption(f"Kapasitas {jumlah_total}/{MAX_SUMBER} sumber")
            if jumlah_total > 0:
                if st.button(
                    "Kosongkan",
                    type="tertiary",
                    key="btn_kosongkan_sumber",
                ):
                    for s in list(daftar_sumber):
                        hapus_sumber(s["id"])
                    simpan_sesi_aktif_ke_histori()
                    st.rerun()


def render_tab_ringkasan(
    materi: str, api_key: str, provider_name: str, model_name: str
) -> None:
    """Merender Tab 1: Ringkasan catatan dengan gaya pilihan dan tombol unduh .md."""
    panduan_gaya = {
        "Ringkas": "Padat, langsung ke inti pembahasan, dan mudah dibaca dalam 1–2 menit.",
        "Mendalam": "Menjelaskan hubungan antar konsep secara menyeluruh dengan detail penting dari materi.",
        "Siap ujian": "Menonjolkan konsep yang sering diujikan, perbandingan penting, dan hal wajib diingat.",
    }

    with st.container(border=True):
        st.subheader("Ringkasan catatan terstruktur", icon=":material/description:")
        st.caption("Gabungkan banyak sumber menjadi satu catatan belajar rapi dengan struktur tetap siap unduh.")

        kolom_gaya, kolom_tombol = st.columns([3, 1.25], vertical_alignment="bottom")
        with kolom_gaya:
            gaya_ringkasan = st.segmented_control(
                "Pilih gaya ringkasan",
                options=list(panduan_gaya.keys()),
                default="Ringkas",
                selection_mode="single",
                required=True,
                key="gaya_ringkasan_ctrl",
            )
        with kolom_tombol:
            klik_ringkas = st.button(
                "Buat ringkasan",
                icon=":material/auto_awesome:",
                type="primary",
                width="stretch",
                key="btn_buat_ringkasan",
            )

        gaya_aktif = gaya_ringkasan or "Ringkas"
        st.caption(f"Fokus gaya **{gaya_aktif}**: {panduan_gaya[gaya_aktif]}")

    if klik_ringkas:
        if not materi:
            st.warning(
                "Klik tombol **Tambahkan sumber** di panel kanan dan pastikan minimal satu sumber dicentang aktif.",
                title="Belum ada sumber materi aktif",
                icon=":material/warning:",
            )
        elif not api_key:
            st.warning(
                "Klik tombol **Penyedia & Model** di bagian bawah sidebar kiri untuk memasukkan API key.",
                title="API key belum diisi",
                icon=":material/key:",
            )
        else:
            prompt = f"""Tugas: Buat ringkasan materi belajar dalam Bahasa Indonesia berdasarkan HANYA pada teks sumber-sumber materi di bawah ini.

Aturan wajib:
1. Jangan mengarang fakta atau rumus yang tidak ada di dalam sumber materi (anti-halusinasi).
2. Jika ada lebih dari 1 sumber, padukan informasi pentingnya secara runtut.
3. Gaya ringkasan: {gaya_aktif} ({panduan_gaya[gaya_aktif]}).
4. Gunakan format Markdown dengan TIGA bagian judul persis seperti berikut (jangan diubah nama judulnya):
## Intisari Utama
(Tuliskan 1-2 paragraf singkat yang merangkum gambaran besar seluruh sumber aktif.)

## Poin-Poin Penting
(Tuliskan daftar poin berbutir `-` berisi fakta utama, konsep, atau langkah penting dari materi.)

## Istilah Kunci
(Tuliskan daftar istilah penting beserta definisi singkatnya berdasarkan materi dalam format `- **Istilah**: Penjelasan`.)

MATERI BELAJAR:
\"\"\"
{materi}
\"\"\"
"""
            with st.spinner("Sedang merangkum seluruh sumber aktif..."):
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
                st.session_state["ringkasan_gaya"] = gaya_aktif
                st.session_state["ringkasan_waktu"] = datetime.now().strftime("%d-%m-%Y %H:%M")
                st.session_state["ringkasan_audio_bytes"] = None
                st.session_state["ringkasan_audio_info"] = None
                st.session_state["ringkasan_video_bytes"] = None
                st.session_state["ringkasan_video_info"] = None
                simpan_sesi_aktif_ke_histori()
                st.toast("Ringkasan catatan selesai dibuat!", icon=":material/check_circle:")
            else:
                st.error(hasil, title="Gagal membuat ringkasan", icon=":material/error:")

    if st.session_state.get("ringkasan_hasil"):
        gaya_tersimpan = st.session_state.get("ringkasan_gaya", "-")
        waktu_tersimpan = st.session_state.get("ringkasan_waktu", "-")
        konten_unduh = (
            f"# Ringkasan Belajar StudyBuddy AI\n"
            f"- Gaya: {gaya_tersimpan}\n"
            f"- Waktu: {waktu_tersimpan}\n\n"
            f"{st.session_state['ringkasan_hasil']}\n"
        )

        with st.container(border=True):
            with st.container(
                horizontal=True,
                horizontal_alignment="distribute",
                vertical_alignment="center",
            ):
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.badge(gaya_tersimpan, icon=":material/style:", color="primary")
                    st.caption(f"Dibuat pada {waktu_tersimpan}")
                with st.container(horizontal=True, vertical_alignment="center"):
                    suara_pilihan = st.segmented_control(
                        "Suara audio",
                        options=list(PILIHAN_SUARA_AUDIO.keys()),
                        default="Gadis (Wanita)",
                        selection_mode="single",
                        required=True,
                        label_visibility="collapsed",
                        key="pilihan_suara_ctrl",
                    )
                    if st.button(
                        "Dengarkan audio",
                        icon=":material/volume_up:",
                        key="btn_audio_ringkasan",
                        width="content",
                    ):
                        suara_aktif = suara_pilihan or "Gadis (Wanita)"
                        with st.spinner(f"Membuat audio suara {suara_aktif}..."):
                            audio_bytes, err_audio, info_suara = buat_audio_ringkasan(
                                st.session_state["ringkasan_hasil"], suara_aktif
                            )
                        if err_audio:
                            st.error(err_audio)
                        else:
                            st.session_state["ringkasan_audio_bytes"] = audio_bytes
                            st.session_state["ringkasan_audio_info"] = info_suara
                    if st.button(
                        "Buat video",
                        icon=":material/movie:",
                        key="btn_video_ringkasan",
                        width="content",
                    ):
                        suara_aktif = suara_pilihan or "Gadis (Wanita)"
                        daftar_src = st.session_state.get("daftar_sumber", [])
                        judul_topik = daftar_src[0]["judul"] if daftar_src else "Ringkasan Materi Belajar"
                        with st.spinner(f"Membuat video presentasi HD bernarasi ({suara_aktif})..."):
                            mp4_bytes, err_video, info_video = buat_video_ringkasan(
                                st.session_state["ringkasan_hasil"],
                                judul_topik=judul_topik,
                                gaya=gaya_tersimpan,
                                label_suara=suara_aktif,
                            )
                        if err_video:
                            st.error(err_video)
                        else:
                            st.session_state["ringkasan_video_bytes"] = mp4_bytes
                            st.session_state["ringkasan_video_info"] = info_video
                            st.toast("Video ringkasan HD siap ditonton!", icon=":material/movie:")
                    st.download_button(
                        label="Unduh (.md)",
                        data=konten_unduh.encode("utf-8"),
                        file_name="ringkasan_studybuddy.md",
                        mime="text/markdown",
                        icon=":material/download:",
                        width="content",
                    )

            if st.session_state.get("ringkasan_audio_bytes"):
                with st.container(
                    horizontal=True,
                    horizontal_alignment="distribute",
                    vertical_alignment="center",
                ):
                    st.caption(st.session_state.get("ringkasan_audio_info") or "Audio ringkasan")
                    st.download_button(
                        label="Unduh audio (.mp3)",
                        data=st.session_state["ringkasan_audio_bytes"],
                        file_name="ringkasan_studybuddy.mp3",
                        mime="audio/mpeg",
                        icon=":material/audio_file:",
                        type="tertiary",
                        key="btn_unduh_mp3",
                        width="content",
                    )
                st.audio(st.session_state["ringkasan_audio_bytes"], format="audio/mp3")

            if st.session_state.get("ringkasan_video_bytes"):
                with st.container(
                    horizontal=True,
                    horizontal_alignment="distribute",
                    vertical_alignment="center",
                ):
                    st.caption(st.session_state.get("ringkasan_video_info") or "Video ringkasan HD")
                    st.download_button(
                        label="Unduh video (.mp4)",
                        data=st.session_state["ringkasan_video_bytes"],
                        file_name="video_ringkasan_studybuddy.mp4",
                        mime="video/mp4",
                        icon=":material/video_file:",
                        type="tertiary",
                        key="btn_unduh_mp4",
                        width="content",
                    )
                st.video(st.session_state["ringkasan_video_bytes"], format="video/mp4")

            st.markdown(st.session_state["ringkasan_hasil"])


def render_tab_kuis(
    materi: str, api_key: str, provider_name: str, model_name: str
) -> None:
    """Merender Tab 2: Kuis latihan interaktif dengan JSON terstruktur, skor otomatis, dan pembahasan."""
    with st.container(border=True):
        st.subheader("Kuis latihan interaktif", icon=":material/quiz:")
        st.caption("Uji pemahamanmu langsung dari sumber aktif dengan soal pilihan ganda dan pembahasan otomatis.")

        kolom_jml, kolom_level, kolom_btn = st.columns([1.8, 2, 1.4], vertical_alignment="bottom")
        with kolom_jml:
            jumlah_soal = st.slider("Jumlah soal", min_value=3, max_value=10, value=5, step=1)
        with kolom_level:
            tingkat_kesulitan = st.segmented_control(
                "Tingkat kesulitan",
                options=["Mudah", "Sedang", "Sulit"],
                default="Sedang",
                selection_mode="single",
                required=True,
                key="kesulitan_kuis_ctrl",
            )
        with kolom_btn:
            klik_buat_kuis = st.button(
                "Buat kuis latihan",
                icon=":material/play_arrow:",
                type="primary",
                width="stretch",
                key="btn_buat_kuis",
            )

    level_aktif = tingkat_kesulitan or "Sedang"

    if klik_buat_kuis:
        if not materi:
            st.warning(
                "Klik tombol **Tambahkan sumber** di panel kanan dan pastikan minimal satu sumber dicentang aktif.",
                title="Belum ada sumber materi aktif",
                icon=":material/warning:",
            )
        elif not api_key:
            st.warning(
                "Klik tombol **Penyedia & Model** di bagian bawah sidebar kiri untuk memasukkan API key.",
                title="API key belum diisi",
                icon=":material/key:",
            )
        else:
            panduan_kesulitan = {
                "Mudah": "Menguji ingatan definisi dasar dan fakta eksplisit dalam materi.",
                "Sedang": "Menguji pemahaman konsep, hubungan sebab-akibat, dan contoh penerapan.",
                "Sulit": "Menguji analisis mendalam, perbandingan konsep, atau studi kasus berbasis materi.",
            }
            prompt = f"""Buatlah tepat {jumlah_soal} soal pilihan ganda dalam Bahasa Indonesia dengan tingkat kesulitan "{level_aktif}" ({panduan_kesulitan[level_aktif]}) yang bersumber HANYA dari materi di bawah ini.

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
            with st.spinner(f"Sedang menyusun {jumlah_soal} soal kuis ({level_aktif})..."):
                sukses, hasil = panggil_ai(
                    prompt=prompt,
                    api_key=api_key,
                    provider_name=provider_name,
                    model_name=model_name,
                    temperature=0.3,
                    json_mode=True,
                )

            if not sukses:
                st.error(hasil, title="Gagal membuat kuis", icon=":material/error:")
            else:
                daftar_soal, pesan_error_json = bersihkan_dan_parse_json_kuis(hasil)
                if daftar_soal is None:
                    st.session_state["kuis_raw_fallback"] = hasil
                    st.warning(pesan_error_json, title="Format kuis perlu diulang", icon=":material/warning:")
                else:
                    st.session_state["kuis_id"] += 1
                    st.session_state["kuis_data"] = daftar_soal
                    st.session_state["kuis_raw_fallback"] = None
                    st.session_state["kuis_jawaban_user"] = {}
                    st.session_state["kuis_sudah_dinilai"] = False
                    st.session_state["kuis_pengaturan"] = {
                        "jumlah": len(daftar_soal),
                        "kesulitan": level_aktif,
                    }
                    simpan_sesi_aktif_ke_histori()
                    st.toast(
                        f"Kuis siap dikerjakan ({len(daftar_soal)} soal · {level_aktif}).",
                        icon=":material/check_circle:",
                    )

    if st.session_state.get("kuis_raw_fallback"):
        with st.expander("Lihat respons mentah AI (untuk pengecekan)", icon=":material/code:", expanded=False):
            st.code(st.session_state["kuis_raw_fallback"][:2000], language="text")

    daftar_kuis = st.session_state.get("kuis_data")
    if not daftar_kuis:
        return

    info_kuis = st.session_state.get("kuis_pengaturan", {})
    kuis_id = st.session_state.get("kuis_id", 0)
    with st.container(horizontal=True, vertical_alignment="center"):
        st.badge(f"Kuis #{kuis_id}", icon=":material/assignment:", color="primary")
        st.badge(f"{len(daftar_kuis)} soal", color="blue")
        st.badge(info_kuis.get("kesulitan", "-"), color="orange")

    with st.form(key=f"form_kuis_{kuis_id}", border=True):
        jawaban_terkumpul = {}
        opsi_huruf = ["A", "B", "C", "D"]

        for idx, soal in enumerate(daftar_kuis):
            with st.container(border=True):
                st.markdown(f"**Soal {idx + 1}. {soal['pertanyaan']}**")
                jawaban_tersimpan = st.session_state["kuis_jawaban_user"].get(idx)
                indeks_awal = (
                    opsi_huruf.index(jawaban_tersimpan) if jawaban_tersimpan in opsi_huruf else None
                )

                pilihan_user = st.radio(
                    label=f"Pilih jawaban soal {idx + 1}",
                    options=opsi_huruf,
                    index=indeks_awal,
                    format_func=lambda huruf, p=soal["pilihan"]: f"{huruf}. {p[huruf]}",
                    key=f"radio_kuis_{kuis_id}_{idx}",
                    label_visibility="collapsed",
                )
                jawaban_terkumpul[idx] = pilihan_user

        submit_kuis = st.form_submit_button(
            "Periksa jawaban & hitung skor",
            icon=":material/check_circle:",
            type="primary",
            width="content",
        )

    if submit_kuis:
        st.session_state["kuis_jawaban_user"] = jawaban_terkumpul
        st.session_state["kuis_sudah_dinilai"] = True
        simpan_sesi_aktif_ke_histori()

    if st.session_state.get("kuis_sudah_dinilai"):
        jawaban_user = st.session_state.get("kuis_jawaban_user", {})
        total_soal = len(daftar_kuis)
        jumlah_benar = sum(
            1
            for idx, soal in enumerate(daftar_kuis)
            if jawaban_user.get(idx) == soal["jawaban_benar"]
        )
        skor = round((jumlah_benar / total_soal) * 100)

        with st.container(border=True):
            with st.container(
                horizontal=True,
                horizontal_alignment="distribute",
                vertical_alignment="center",
            ):
                st.subheader("Hasil evaluasi kuis", icon=":material/analytics:")
                if st.button(
                    "Kerjakan ulang kuis ini",
                    icon=":material/refresh:",
                    key="btn_ulang_kuis",
                ):
                    st.session_state["kuis_id"] += 1
                    st.session_state["kuis_jawaban_user"] = {}
                    st.session_state["kuis_sudah_dinilai"] = False
                    simpan_sesi_aktif_ke_histori()
                    st.rerun()

            m1, m2, m3 = st.columns(3, gap="small")
            m1.metric("Skor akhir", f"{skor} / 100", border=True)
            m2.metric("Jawaban benar", f"{jumlah_benar} dari {total_soal}", border=True)
            m3.metric("Tingkat kesulitan", info_kuis.get("kesulitan", "-"), border=True)

            st.progress(skor / 100)
            if skor >= 80:
                st.success(
                    "Pemahaman kamu terhadap materi sudah sangat baik.",
                    title="Hasil sangat baik",
                    icon=":material/emoji_events:",
                )
            elif skor >= 60:
                st.info(
                    "Tinjau lagi beberapa pembahasan di bawah agar makin siap menghadapi ujian.",
                    title="Cukup baik",
                    icon=":material/thumb_up:",
                )
            else:
                st.warning(
                    "Baca pembahasan tiap soal di bawah lalu coba ulang kuisnya.",
                    title="Perlu latihan lagi",
                    icon=":material/school:",
                )

        st.subheader("Pembahasan soal", icon=":material/menu_book:")
        for idx, soal in enumerate(daftar_kuis):
            pilihan_kamu = jawaban_user.get(idx)
            kunci_benar = soal["jawaban_benar"]
            benar = pilihan_kamu == kunci_benar

            with st.container(border=True):
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.markdown(f"**Soal {idx + 1}**")
                    if benar:
                        st.badge("Benar", icon=":material/check_circle:", color="green")
                    elif pilihan_kamu is None:
                        st.badge("Belum dijawab", icon=":material/help:", color="orange")
                    else:
                        st.badge("Kurang tepat", icon=":material/cancel:", color="red")

                st.write(soal["pertanyaan"])
                teks_kamu = (
                    f"{pilihan_kamu}. {soal['pilihan'][pilihan_kamu]}"
                    if pilihan_kamu in soal["pilihan"]
                    else "Belum memilih jawaban"
                )
                teks_benar = f"{kunci_benar}. {soal['pilihan'][kunci_benar]}"
                st.markdown(f"- **Jawaban kamu:** {teks_kamu}\n- **Jawaban benar:** {teks_benar}")
                st.info(soal["pembahasan"], title="Pembahasan", icon=":material/lightbulb:")


def render_tab_konsep(
    materi: str, api_key: str, provider_name: str, model_name: str
) -> None:
    """Merender Tab 3: Penjelas konsep sulit dengan pilihan gaya penjelasan dan riwayat sesi."""
    with st.container(border=True):
        st.subheader("Penjelas konsep sulit", icon=":material/lightbulb:")
        st.caption(
            "Tanyakan istilah atau topik yang membingungkan dengan gaya penjelasan yang paling cocok untukmu."
        )

        topik_user = st.text_input(
            "Istilah atau topik yang ingin dipahami",
            placeholder="Contoh: Apa itu overfitting? atau Jelaskan hukum Newton kedua",
        )
        gaya_penjelasan = st.segmented_control(
            "Gaya penjelasan",
            options=["Analogi pemula", "Langkah demi langkah", "Contoh nyata"],
            default="Analogi pemula",
            selection_mode="single",
            required=True,
            key="gaya_konsep_ctrl",
        )

        kolom_toggle, kolom_btn = st.columns([2.5, 1.15], vertical_alignment="center")
        with kolom_toggle:
            pakai_konteks = st.toggle(
                "Gunakan sumber di panel kanan sebagai konteks utama",
                value=True,
                help="Jika aktif, AI memprioritaskan isi sumber yang dicentang di panel kanan.",
            )
        with kolom_btn:
            klik_jelaskan = st.button(
                "Jelaskan konsep",
                icon=":material/psychology:",
                type="primary",
                width="stretch",
                key="btn_jelaskan_konsep",
            )

    gaya_aktif = gaya_penjelasan or "Analogi pemula"

    if klik_jelaskan:
        topik_bersih = topik_user.strip()
        if not topik_bersih:
            st.warning(
                "Tuliskan istilah atau topik yang ingin dijelaskan terlebih dahulu.",
                title="Topik masih kosong",
                icon=":material/warning:",
            )
        elif pakai_konteks and not materi:
            st.warning(
                "Tambahkan & centang sumber di panel kanan, atau matikan toggle konteks untuk bertanya secara umum.",
                title="Sumber konteks belum tersedia",
                icon=":material/warning:",
            )
        elif not api_key:
            st.warning(
                "Klik tombol **Penyedia & Model** di bagian bawah sidebar kiri untuk memasukkan API key.",
                title="API key belum diisi",
                icon=":material/key:",
            )
        else:
            instruksi_gaya = {
                "Analogi pemula": "Gunakan perumpamaan sehari-hari yang sederhana dan mudah dibayangkan pemula, lalu kaitkan kembali ke definisi konsepnya.",
                "Langkah demi langkah": "Jelaskan secara runtut langkah 1, 2, 3 dari dasar hingga paham alurnya.",
                "Contoh nyata": "Berikan 2 contoh konkret di dunia nyata/studi kasus agar konsep langsung terbayang penerapannya.",
            }

            if pakai_konteks:
                blok_konteks = (
                    "Gunakan SUMBER MATERI BELAJAR di bawah ini sebagai sumber utama penjelasan. "
                    "Jika ada detail yang tidak tercantum di materi, katakan dengan jujur bagian mana "
                    "yang berasal dari materi dan mana yang merupakan pengetahuan dasar tambahan.\n\n"
                    f"SUMBER MATERI BELAJAR:\n\"\"\"\n{materi}\n\"\"\""
                )
            else:
                blok_konteks = (
                    "Jelaskan menggunakan pengetahuan umum akademik yang akurat, ringkas, dan ramah pemula."
                )

            prompt = f"""Pertanyaan / Topik dari pelajar: "{topik_bersih}"
Gaya penjelasan diminta: {gaya_aktif} ({instruksi_gaya[gaya_aktif]})
Bahasa: Bahasa Indonesia yang jelas dan terstruktur.

{blok_konteks}

Format jawaban yang rapi:
1. **Inti Singkat (1-2 kalimat)**
2. **Penjelasan ({gaya_aktif})**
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
                st.session_state["riwayat_konsep"].insert(
                    0,
                    {
                        "topik": topik_bersih,
                        "gaya": gaya_aktif,
                        "pakai_konteks": pakai_konteks,
                        "jawaban": hasil,
                        "waktu": datetime.now().strftime("%H:%M:%S"),
                    },
                )
                simpan_sesi_aktif_ke_histori()
                st.toast("Penjelasan konsep selesai dibuat!", icon=":material/check_circle:")
            else:
                st.error(hasil, title="Gagal menjelaskan konsep", icon=":material/error:")

    riwayat = st.session_state.get("riwayat_konsep", [])
    if riwayat:
        st.space("small")
        with st.container(
            horizontal=True,
            horizontal_alignment="distribute",
            vertical_alignment="center",
        ):
            st.subheader(f"Riwayat tanya-jawab sesi ini ({len(riwayat)})", icon=":material/forum:")
            if st.button(
                "Hapus riwayat",
                icon=":material/delete:",
                type="tertiary",
                key="btn_hapus_riwayat",
            ):
                st.session_state["riwayat_konsep"] = []
                simpan_sesi_aktif_ke_histori()
                st.rerun()

        for indeks, item in enumerate(riwayat):
            label_konteks = "Konteks sumber" if item["pakai_konteks"] else "Pengetahuan umum"
            judul_kartu = f"{item['topik']} · {item['gaya']} · {item['waktu']}"
            with st.expander(
                judul_kartu,
                expanded=(indeks == 0),
                icon=":material/chat_bubble_outline:",
            ):
                with st.container(horizontal=True):
                    st.badge(item["gaya"], color="primary")
                    st.badge(label_konteks, color="green" if item["pakai_konteks"] else "gray")
                st.markdown(item["jawaban"])


# ==============================================================================
# FUNGSI UTAMA APLIKASI (3 PANEL)
# ==============================================================================
def main() -> None:
    """Titik masuk utama aplikasi StudyBuddy AI."""
    inisialisasi_session_state()

    # Panel kiri (auto-hover): histori percakapan & pengaturan penyedia/model
    api_key, provider_terpilih, model_terpilih = render_sidebar()

    # Area tengah (belajar) & panel kanan (daftar banyak sumber)
    kolom_utama, kolom_sumber = st.columns([2.55, 1], gap="large")

    with kolom_sumber:
        render_panel_sumber_kanan()

    materi_aktif, terpotong, panjang_asli, jumlah_sumber_aktif = gabungkan_materi_aktif()

    with kolom_utama:
        render_hero_header()

        if jumlah_sumber_aktif == 0:
            st.info(
                "Tambahkan satu atau beberapa file PDF/TXT, tautan situs web, atau catatan teks "
                "melalui tombol **Tambahkan sumber** di panel kanan.",
                icon=":material/arrow_forward:",
            )
        elif terpotong:
            st.warning(
                f"Gabungan {jumlah_sumber_aktif} sumber aktif cukup panjang ({panjang_asli:,} karakter). "
                f"Demi kestabilan batas token gratis, sistem memotong aman hingga {len(materi_aktif):,} karakter.",
                title="Pemotongan teks aman aktif",
                icon=":material/content_cut:",
            )
        else:
            st.caption(
                f":material/check_circle: **{jumlah_sumber_aktif} sumber aktif** siap diproses "
                f"({len(materi_aktif):,} karakter)."
            )

        tab1, tab2, tab3 = st.tabs(
            [
                ":material/description: Ringkasan catatan",
                ":material/quiz: Kuis latihan",
                ":material/lightbulb: Penjelas konsep",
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
