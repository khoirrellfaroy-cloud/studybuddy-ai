"""
StudyBuddy AI - Asisten Belajar AI Berbasis Materi
Proyek Hackathon: Build Your First AI App 2026 (Devpost - AI Study Assistants)
"""

import asyncio
import base64
from copy import deepcopy
from datetime import datetime
from functools import lru_cache
import hashlib
from html.parser import HTMLParser
import io
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import textwrap
import time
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
LOGO_DARK_PATH = BASE_DIR / "assets" / "logo_dark.png"
ICON_PATH = BASE_DIR / "assets" / "icon.png"
FONT_BOLD_PATH = BASE_DIR / "assets" / "fonts" / "PlusJakartaSans-ExtraBold.ttf"
FONT_SEMI_PATH = BASE_DIR / "assets" / "fonts" / "PlusJakartaSans-SemiBold.ttf"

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
        "placeholder_kunci": "Tempel API key sk-or-…",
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
        "placeholder_kunci": "Tempel API key gsk_…",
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
MAX_SUMBER = 1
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
# Pilihan suara Neural gratis (Microsoft Edge TTS) untuk Bahasa Indonesia & Inggris
PILIHAN_SUARA_AUDIO = {
    "Gadis (Wanita)": "id-ID-GadisNeural",
    "Ardi (Pria)": "id-ID-ArdiNeural",
}
PILIHAN_SUARA_AUDIO_EN = {
    "Jenny (Female)": "en-US-JennyNeural",
    "Guy (Male)": "en-US-GuyNeural",
}
# Folder penyimpanan workspace sementara terisolasi per browser (tahan refresh, tanpa DB permanen)
WORKSPACE_CACHE_ROOT = Path(tempfile.gettempdir()) / "studybuddy_workspaces"
WORKSPACE_TTL_DETIK = 48 * 3600
_SUDAH_BERSIHKAN_CACHE_LAMA = False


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
    """Mengembalikan (api_key_aktif, provider_aktif, model_aktif) yang sedang dipilih (mendukung lepas-pasang API key)."""
    provider_aktif = st.session_state.get("provider_aktif") or tentukan_provider_awal()
    if provider_aktif not in KONFIGURASI_PROVIDER:
        provider_aktif = DAFTAR_PROVIDER[0]

    cfg = KONFIGURASI_PROVIDER[provider_aktif]
    secret_key = cfg["secret_key"]
    model_aktif = st.session_state.get("model_aktif") or cfg["default_model"]
    if model_aktif not in cfg["models"]:
        model_aktif = cfg["default_model"]

    # 1. Prioritaskan API key kustom yang dipasang pengguna di Pengaturan
    kunci_lokal = st.session_state.get("api_keys_lokal", {}).get(secret_key, "").strip()
    if kunci_lokal:
        return kunci_lokal, provider_aktif, model_aktif

    # 2. Pakai API key bawaan (Secrets / Env) kecuali sedang dilepas secara manual oleh pengguna
    bawaan_dilepas = bool(st.session_state.get("api_key_bawaan_dilepas", {}).get(secret_key, False))
    if not bawaan_dilepas:
        api_key_otomatis, _ = ambil_api_key_otomatis(provider_aktif)
        if api_key_otomatis:
            return api_key_otomatis, provider_aktif, model_aktif

    return "", provider_aktif, model_aktif


# ==============================================================================
# PENYIMPANAN WORKSPACE TERISOLASI & CACHE ANTI-RENDER ULANG (TANPA DATABASE)
# ==============================================================================
def _hash_teks(teks: str) -> str:
    """Menghasilkan sidik jari ringkas 16 karakter untuk kunci cache materi, ringkasan, & media."""
    return hashlib.sha256((teks or "").encode("utf-8")).hexdigest()[:16]


def _bersihkan_workspace_kedaluwarsa() -> None:
    """Menghapus folder workspace sementara di disk yang sudah tidak aktif > 48 jam."""
    global _SUDAH_BERSIHKAN_CACHE_LAMA
    if _SUDAH_BERSIHKAN_CACHE_LAMA:
        return
    _SUDAH_BERSIHKAN_CACHE_LAMA = True
    try:
        if not WORKSPACE_CACHE_ROOT.exists():
            return
        batas = time.time() - WORKSPACE_TTL_DETIK
        for sub in WORKSPACE_CACHE_ROOT.iterdir():
            if not sub.is_dir():
                continue
            try:
                penanda = sub / "workspace.json"
                waktu_ubah = penanda.stat().st_mtime if penanda.exists() else sub.stat().st_mtime
                if waktu_ubah < batas:
                    shutil.rmtree(sub, ignore_errors=True)
            except Exception:
                continue
    except Exception:
        pass


def _dapatkan_atau_buat_workspace_id() -> str:
    """
    Mengambil ID workspace unik per browser dari st.session_state atau parameter URL (?sid=...).
    Menjaga sesi, file audio/video, kuis, dan histori tetap pulih walau halaman di-refresh (F5).
    """
    sid_sesi = str(st.session_state.get("workspace_sid") or "").strip()
    if re.fullmatch(r"sb_[a-f0-9]{12}", sid_sesi):
        return sid_sesi

    sid_url = ""
    try:
        kandidat = st.query_params.get("sid", "")
        if isinstance(kandidat, list):
            kandidat = kandidat[0] if kandidat else ""
        sid_url = str(kandidat or "").strip()
    except Exception:
        sid_url = ""

    if re.fullmatch(r"sb_[a-f0-9]{12}", sid_url):
        st.session_state["workspace_sid"] = sid_url
        return sid_url

    sid_baru = f"sb_{secrets.token_hex(6)}"
    st.session_state["workspace_sid"] = sid_baru
    try:
        st.query_params["sid"] = sid_baru
    except Exception:
        pass
    return sid_baru


def _folder_workspace() -> Path:
    """Mengembalikan folder workspace aktif sekaligus memastikan subfolder media/ tersedia."""
    folder = WORKSPACE_CACHE_ROOT / _dapatkan_atau_buat_workspace_id()
    (folder / "media").mkdir(parents=True, exist_ok=True)
    return folder


def _simpan_media_workspace(
    data_bytes: bytes, awalan: str, kunci_hash: str, ekstensi: str
) -> str | None:
    """Menyimpan file audio (.mp3) atau video (.mp4) secara atomik di workspace agar tidak hilang."""
    if not data_bytes:
        return None
    try:
        media_dir = _folder_workspace() / "media"
        nama_file = f"{awalan}_{kunci_hash}.{ekstensi.lstrip('.')}"
        tujuan = media_dir / nama_file
        tmp_tujuan = media_dir / f"{nama_file}.tmp"
        tmp_tujuan.write_bytes(data_bytes)
        os.replace(tmp_tujuan, tujuan)
        return nama_file
    except Exception:
        return None


def _baca_media_workspace(nama_file: str | None) -> bytes | None:
    """Membaca file media tersimpan dari subfolder media/ workspace dengan validasi nama file aman."""
    if not nama_file:
        return None
    nama_bersih = str(nama_file).strip()
    if not nama_bersih or Path(nama_bersih).name != nama_bersih or ".." in nama_bersih:
        return None
    try:
        jalur = _folder_workspace() / "media" / nama_bersih
        if jalur.is_file():
            return jalur.read_bytes()
    except Exception:
        pass
    return None


def _normalisasi_jawaban_kuis(raw: dict | None) -> dict[int, str | None]:
    """Mengubah kunci dict jawaban kuis hasil JSON ('0', '1') kembali menjadi int (0, 1)."""
    if not isinstance(raw, dict):
        return {}
    hasil: dict[int, str | None] = {}
    for k, v in raw.items():
        try:
            hasil[int(k)] = v
        except (TypeError, ValueError):
            continue
    return hasil


def _hapus_media_yatim() -> None:
    """Menghapus file media yang tidak lagi dirujuk oleh sesi aktif maupun seluruh daftar histori."""
    try:
        media_dir = _folder_workspace() / "media"
        if not media_dir.exists():
            return

        terpakai: set[str] = set()
        kumpulan_sesi = list(st.session_state.get("daftar_sesi", []))
        for f_aktif in (
            st.session_state.get("ringkasan_audio_file"),
            st.session_state.get("ringkasan_video_file"),
        ):
            if f_aktif:
                terpakai.add(str(f_aktif))
        for cache_key in ("audio_cache", "video_cache"):
            for entri in (st.session_state.get(cache_key) or {}).values():
                if isinstance(entri, dict) and entri.get("file"):
                    terpakai.add(str(entri["file"]))

        for s in kumpulan_sesi:
            if not isinstance(s, dict):
                continue
            for f_sesi in (s.get("ringkasan_audio_file"), s.get("ringkasan_video_file")):
                if f_sesi:
                    terpakai.add(str(f_sesi))
            for cache_key in ("audio_cache", "video_cache"):
                for entri in (s.get(cache_key) or {}).values():
                    if isinstance(entri, dict) and entri.get("file"):
                        terpakai.add(str(entri["file"]))

        for berkas in media_dir.iterdir():
            if berkas.is_file() and berkas.name not in terpakai:
                try:
                    berkas.unlink(missing_ok=True)
                except Exception:
                    pass
    except Exception:
        pass


# ==============================================================================
# MANAJEMEN SESSION STATE, MULTI-SUMBER, & HISTORI PERCAKAPAN
# ==============================================================================
def _sesi_aktif_punya_isi() -> bool:
    """Mengecek apakah sesi yang sedang dibuka memiliki sumber, ringkasan, kuis, atau tanya-jawab."""
    return bool(
        st.session_state.get("daftar_sumber")
        or st.session_state.get("ringkasan_hasil")
        or st.session_state.get("kuis_data")
        or st.session_state.get("riwayat_konsep")
    )


def _bangun_snapshot_sesi_aktif() -> dict:
    """Menyusun snapshot lengkap sesi aktif (ringan & aman JSON tanpa bytes mentah maupun API key)."""
    sesi_id = st.session_state.get("sesi_aktif_id", "sesi_1")
    daftar_sumber = st.session_state.get("daftar_sumber", [])
    riwayat_konsep = st.session_state.get("riwayat_konsep", [])

    nomor_urutan = len(st.session_state.get("daftar_sesi", [])) + 1
    judul = _buat_judul_sesi(daftar_sumber, riwayat_konsep, f"Sesi belajar #{nomor_urutan}")

    return {
        "id": sesi_id,
        "judul": judul,
        "diperbarui": datetime.now().strftime("%H:%M"),
        "daftar_sumber": deepcopy(daftar_sumber),
        "ringkasan_hasil": st.session_state.get("ringkasan_hasil"),
        "ringkasan_gaya": st.session_state.get("ringkasan_gaya"),
        "ringkasan_waktu": st.session_state.get("ringkasan_waktu"),
        "ringkasan_materi_hash": st.session_state.get("ringkasan_materi_hash"),
        "ringkasan_cache": deepcopy(st.session_state.get("ringkasan_cache", {})),
        "ringkasan_storyboard": deepcopy(st.session_state.get("ringkasan_storyboard")),
        "storyboard_cache": deepcopy(st.session_state.get("storyboard_cache", {})),
        "ringkasan_audio_file": st.session_state.get("ringkasan_audio_file"),
        "ringkasan_audio_info": st.session_state.get("ringkasan_audio_info"),
        "ringkasan_audio_suara": st.session_state.get("ringkasan_audio_suara"),
        "ringkasan_audio_durasi_scene": deepcopy(
            st.session_state.get("ringkasan_audio_durasi_scene")
        ),
        "audio_cache": deepcopy(st.session_state.get("audio_cache", {})),
        "ringkasan_video_file": st.session_state.get("ringkasan_video_file"),
        "ringkasan_video_info": st.session_state.get("ringkasan_video_info"),
        "ringkasan_video_suara": st.session_state.get("ringkasan_video_suara"),
        "video_cache": deepcopy(st.session_state.get("video_cache", {})),
        "video_script_cache": deepcopy(st.session_state.get("video_script_cache", {})),
        "kuis_data": deepcopy(st.session_state.get("kuis_data")),
        "kuis_raw_fallback": st.session_state.get("kuis_raw_fallback"),
        "kuis_jawaban_user": deepcopy(st.session_state.get("kuis_jawaban_user", {})),
        "kuis_sudah_dinilai": bool(st.session_state.get("kuis_sudah_dinilai", False)),
        "kuis_pengaturan": deepcopy(st.session_state.get("kuis_pengaturan", {})),
        "kuis_cache": deepcopy(st.session_state.get("kuis_cache", {})),
        "riwayat_konsep": deepcopy(riwayat_konsep),
    }


def _terapkan_snapshot_ke_state(target: dict) -> None:
    """Memulihkan snapshot sesi ke st.session_state lengkap beserta file audio/video tersimpan."""
    st.session_state["sesi_aktif_id"] = target.get("id") or "sesi_1"
    sumber_pulih = deepcopy(target.get("daftar_sumber", []))[:MAX_SUMBER]
    _pastikan_maksimal_satu_sumber_aktif(sumber_pulih)
    st.session_state["daftar_sumber"] = sumber_pulih
    st.session_state["chk_sumber_versi"] = st.session_state.get("chk_sumber_versi", 0) + 1

    st.session_state["dialog_uploader_versi"] = st.session_state.get("dialog_uploader_versi", 0) + 1
    st.session_state["ringkasan_hasil"] = target.get("ringkasan_hasil")
    st.session_state["ringkasan_gaya"] = target.get("ringkasan_gaya")
    st.session_state["ringkasan_waktu"] = target.get("ringkasan_waktu")
    st.session_state["ringkasan_materi_hash"] = target.get("ringkasan_materi_hash")
    st.session_state["ringkasan_cache"] = deepcopy(target.get("ringkasan_cache", {}))
    st.session_state["ringkasan_storyboard"] = deepcopy(target.get("ringkasan_storyboard"))
    st.session_state["storyboard_cache"] = deepcopy(target.get("storyboard_cache", {}))

    audio_file = target.get("ringkasan_audio_file")
    audio_bytes = _baca_media_workspace(audio_file)
    st.session_state["ringkasan_audio_file"] = audio_file if audio_bytes else None
    st.session_state["ringkasan_audio_bytes"] = audio_bytes
    st.session_state["ringkasan_audio_info"] = target.get("ringkasan_audio_info") if audio_bytes else None
    st.session_state["ringkasan_audio_suara"] = target.get("ringkasan_audio_suara") if audio_bytes else None
    st.session_state["ringkasan_audio_durasi_scene"] = (
        deepcopy(target.get("ringkasan_audio_durasi_scene")) if audio_bytes else None
    )
    st.session_state["audio_cache"] = deepcopy(target.get("audio_cache", {}))

    video_file = target.get("ringkasan_video_file")
    video_bytes = _baca_media_workspace(video_file)
    st.session_state["ringkasan_video_file"] = video_file if video_bytes else None
    st.session_state["ringkasan_video_bytes"] = video_bytes
    st.session_state["ringkasan_video_info"] = target.get("ringkasan_video_info") if video_bytes else None
    st.session_state["ringkasan_video_suara"] = target.get("ringkasan_video_suara") if video_bytes else None
    st.session_state["video_cache"] = deepcopy(target.get("video_cache", {}))
    st.session_state["video_script_cache"] = deepcopy(target.get("video_script_cache", {}))

    st.session_state["kuis_data"] = deepcopy(target.get("kuis_data"))
    st.session_state["kuis_raw_fallback"] = target.get("kuis_raw_fallback")
    st.session_state["kuis_jawaban_user"] = _normalisasi_jawaban_kuis(target.get("kuis_jawaban_user"))
    st.session_state["kuis_sudah_dinilai"] = bool(target.get("kuis_sudah_dinilai", False))
    st.session_state["kuis_pengaturan"] = deepcopy(target.get("kuis_pengaturan", {}))

    kuis_cache_pulih = deepcopy(target.get("kuis_cache", {}))
    for entri in kuis_cache_pulih.values():
        if isinstance(entri, dict):
            entri["jawaban_user"] = _normalisasi_jawaban_kuis(entri.get("jawaban_user"))
    st.session_state["kuis_cache"] = kuis_cache_pulih
    st.session_state["kuis_id"] = st.session_state.get("kuis_id", 0) + 1

    st.session_state["riwayat_konsep"] = deepcopy(target.get("riwayat_konsep", []))

    suara_pulih = target.get("ringkasan_audio_suara") or target.get("ringkasan_video_suara")
    if suara_pulih in PILIHAN_SUARA_AUDIO:
        st.session_state["pilihan_suara_ctrl"] = suara_pulih


def _simpan_workspace_ke_disk() -> None:
    """Menyimpan daftar histori, preferensi tema, & status sesi aktif ke workspace.json tanpa API key."""
    try:
        folder = _folder_workspace()
        data_simpan = {
            "sesi_aktif_id": st.session_state.get("sesi_aktif_id", "sesi_1"),
            "sesi_counter": int(st.session_state.get("sesi_counter", 1)),
            "sumber_counter": int(st.session_state.get("sumber_counter", 0)),
            "kuis_id": int(st.session_state.get("kuis_id", 0)),
            "preferensi_tema_ui": str(st.session_state.get("preferensi_tema_ui", "System")),
            "preferensi_bahasa_ui": _bahasa_aktif(),
            "daftar_sesi": deepcopy(st.session_state.get("daftar_sesi", [])),
            "sesi_aktif": _bangun_snapshot_sesi_aktif() if _sesi_aktif_punya_isi() else None,
        }
        jalur_json = folder / "workspace.json"
        jalur_tmp = folder / "workspace.json.tmp"
        jalur_tmp.write_text(json.dumps(data_simpan, ensure_ascii=False), encoding="utf-8")
        os.replace(jalur_tmp, jalur_json)
    except Exception:
        pass


def _muat_workspace_dari_disk() -> bool:
    """Memulihkan seluruh histori dan sesi terakhir dari workspace.json jika ada (tahan F5/refresh)."""
    try:
        jalur_json = _folder_workspace() / "workspace.json"
        if not jalur_json.is_file():
            return False
        data = json.loads(jalur_json.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return False

        daftar_sesi = data.get("daftar_sesi")
        if isinstance(daftar_sesi, list):
            st.session_state["daftar_sesi"] = daftar_sesi
        st.session_state["sesi_counter"] = int(
            data.get("sesi_counter", max(1, len(st.session_state["daftar_sesi"])))
        )
        st.session_state["sumber_counter"] = int(data.get("sumber_counter", 0))
        st.session_state["kuis_id"] = int(data.get("kuis_id", 0))
        tema_tersimpan = str(data.get("preferensi_tema_ui", "System"))
        if tema_tersimpan in {"System", "Light", "Dark"}:
            st.session_state["preferensi_tema_ui"] = tema_tersimpan
        bahasa_tersimpan = str(data.get("preferensi_bahasa_ui", "id")).lower()
        if bahasa_tersimpan in {"id", "en"}:
            st.session_state["preferensi_bahasa_ui"] = bahasa_tersimpan

        sesi_aktif = data.get("sesi_aktif")
        if isinstance(sesi_aktif, dict) and sesi_aktif:
            _terapkan_snapshot_ke_state(sesi_aktif)
        elif data.get("sesi_aktif_id"):
            st.session_state["sesi_aktif_id"] = str(data["sesi_aktif_id"])
        return True
    except Exception:
        return False


def _format_angka_id(angka: int) -> str:
    """Memformat bilangan bulat sesuai bahasa aktif (titik ribuan untuk ID, koma untuk EN)."""
    if _bahasa_aktif() == "en":
        return f"{int(angka):,}"
    return f"{int(angka):,}".replace(",", ".")


def _bahasa_aktif() -> str:
    """Mengembalikan kode bahasa antarmuka aktif ('id' atau 'en')."""
    b = str(st.session_state.get("preferensi_bahasa_ui", "id")).lower()
    return "en" if b == "en" else "id"


def _tr(teks_id: str, teks_en: str) -> str:
    """Memilih teks antarmuka sesuai bahasa aktif (Indonesia / English)."""
    return teks_en if _bahasa_aktif() == "en" else teks_id


def _kode_suara_tts(label_suara: str, bahasa: str = "id") -> tuple[str, str]:
    """Memetakan pilihan suara pengguna ke kode Edge TTS & kode gTTS sesuai bahasa."""
    low = (label_suara or "").lower()
    is_female = any(k in low for k in ("gadis", "wanita", "jenny", "female"))
    is_male = (not is_female) and any(k in low for k in ("ardi", "pria", "guy", "male"))
    if bahasa == "en":
        return ("en-US-GuyNeural" if is_male else "en-US-JennyNeural"), "en"
    return ("id-ID-ArdiNeural" if is_male else "id-ID-GadisNeural"), "id"


def _set_bahasa_ui(bahasa_baru: str) -> None:
    """Menyimpan pilihan bahasa antarmuka ('id' atau 'en') ke state & disk."""
    if bahasa_baru not in {"id", "en"}:
        return
    st.session_state["preferensi_bahasa_ui"] = bahasa_baru
    _simpan_workspace_ke_disk()


def _apakah_tema_gelap() -> bool:
    """Menentukan apakah antarmuka sedang memakai tema gelap berdasarkan pilihan atau tema aktif."""
    pref = st.session_state.get("preferensi_tema_ui", "System")
    if pref == "Dark":
        return True
    if pref == "Light":
        return False
    try:
        return getattr(st.context.theme, "type", "light") == "dark"
    except Exception:
        return False


def _pilih_jalur_logo(is_dark: bool) -> Path:
    """Mengembalikan jalur file logo yang sesuai kontras mode gelap atau terang."""
    if is_dark and LOGO_DARK_PATH.exists():
        return LOGO_DARK_PATH
    return LOGO_PATH


def _minta_ganti_tema(mode_baru: str) -> None:
    """Menyimpan pilihan tema (System/Light/Dark) lalu memicu penerapan ke browser."""
    if mode_baru not in {"System", "Light", "Dark"}:
        return
    st.session_state["preferensi_tema_ui"] = mode_baru
    st.session_state["_terapkan_tema_js"] = mode_baru
    _simpan_workspace_ke_disk()


def _terapkan_pergantian_tema_jika_diminta() -> None:
    """Menerapkan tema pilihan pengguna ke penyimpanan tema asli Streamlit di browser."""
    mode_baru = st.session_state.pop("_terapkan_tema_js", None)
    if mode_baru not in {"System", "Light", "Dark"}:
        return
    val_json = json.dumps(mode_baru)
    st.html(
        f"""
        <script>
        (function() {{
            try {{
                var kunci = "stActiveTheme-" + window.location.pathname + "-v2";
                window.localStorage.setItem(kunci, {repr(val_json)});
                window.location.reload();
            }} catch (e) {{}}
        }})();
        </script>
        """,
        unsafe_allow_javascript=True,
    )


def _sinkronkan_media_untuk_ringkasan_aktif(suara_pilihan: str | None = None) -> None:
    """
    Memastikan player audio, video, dan storyboard selalu selaras dengan teks ringkasan aktif
    dan pilihan suara saat ini — memuat ulang otomatis dari cache bila sudah pernah dibuat.
    """
    teks_ringkasan = st.session_state.get("ringkasan_hasil") or ""
    if not teks_ringkasan:
        return

    lang = _bahasa_aktif()
    default_suara = next(iter(PILIHAN_SUARA_AUDIO_EN)) if lang == "en" else "Gadis (Wanita)"
    r_hash = _hash_teks(teks_ringkasan)
    sb_cache = st.session_state.get("storyboard_cache", {})
    sb_key = f"{r_hash}:{lang}"
    if sb_key in sb_cache:
        st.session_state["ringkasan_storyboard"] = deepcopy(sb_cache[sb_key])
    elif r_hash in sb_cache:
        st.session_state["ringkasan_storyboard"] = deepcopy(sb_cache[r_hash])

    suara_target = (
        suara_pilihan
        or st.session_state.get("ringkasan_audio_suara")
        or st.session_state.get("ringkasan_video_suara")
        or default_suara
    )

    audio_cache = st.session_state.get("audio_cache", {})
    kunci_a = f"{r_hash}:{lang}:{suara_target}"
    entri_a = audio_cache.get(kunci_a) or audio_cache.get(f"{r_hash}:{suara_target}")
    if isinstance(entri_a, dict) and entri_a.get("file"):
        bytes_a = _baca_media_workspace(entri_a["file"])
        if bytes_a:
            st.session_state["ringkasan_audio_file"] = entri_a["file"]
            st.session_state["ringkasan_audio_bytes"] = bytes_a
            st.session_state["ringkasan_audio_info"] = entri_a.get("info")
            st.session_state["ringkasan_audio_suara"] = entri_a.get("suara")
            st.session_state["ringkasan_audio_durasi_scene"] = deepcopy(entri_a.get("durasi_scene"))
    elif st.session_state.get("ringkasan_audio_file") and (
        st.session_state.get("ringkasan_audio_file")
        not in {e.get("file") for k, e in audio_cache.items() if k.startswith(f"{r_hash}:") and isinstance(e, dict)}
    ):
        st.session_state["ringkasan_audio_bytes"] = None
        st.session_state["ringkasan_audio_file"] = None
        st.session_state["ringkasan_audio_info"] = None
        st.session_state["ringkasan_audio_suara"] = None
        st.session_state["ringkasan_audio_durasi_scene"] = None

    video_cache = st.session_state.get("video_cache", {})
    kunci_v = f"{r_hash}:{lang}:{suara_target}"
    entri_v = video_cache.get(kunci_v) or video_cache.get(f"{r_hash}:{suara_target}")
    if isinstance(entri_v, dict) and entri_v.get("file"):
        bytes_v = _baca_media_workspace(entri_v["file"])
        if bytes_v:
            st.session_state["ringkasan_video_file"] = entri_v["file"]
            st.session_state["ringkasan_video_bytes"] = bytes_v
            st.session_state["ringkasan_video_info"] = entri_v.get("info")
            st.session_state["ringkasan_video_suara"] = entri_v.get("suara")
    elif st.session_state.get("ringkasan_video_file") and (
        st.session_state.get("ringkasan_video_file")
        not in {e.get("file") for k, e in video_cache.items() if k.startswith(f"{r_hash}:") and isinstance(e, dict)}
    ):
        st.session_state["ringkasan_video_bytes"] = None
        st.session_state["ringkasan_video_file"] = None
        st.session_state["ringkasan_video_info"] = None
        st.session_state["ringkasan_video_suara"] = None


def inisialisasi_session_state() -> None:
    """Menyiapkan nilai awal multi-sumber, cache fitur, dan pemulihan workspace di st.session_state."""
    _bersihkan_workspace_kedaluwarsa()
    provider_awal = tentukan_provider_awal()
    model_awal = KONFIGURASI_PROVIDER[provider_awal]["default_model"]

    nilai_awal = {
        # Identitas workspace terisolasi per browser
        "workspace_sid": None,
        "_workspace_sudah_dimuat": False,
        "preferensi_tema_ui": "System",
        "preferensi_bahasa_ui": "id",
        # Konfigurasi AI (diatur melalui tombol Penyedia & Model)
        "provider_aktif": provider_awal,
        "model_aktif": model_awal,
        "api_keys_lokal": {},
        "api_key_bawaan_dilepas": {},
        "dialog_key_versi": 0,
        # Multi-sesi histori belajar agar pengguna bisa membuka hasil lama tanpa request ulang
        "daftar_sesi": [],
        "sesi_aktif_id": "sesi_1",
        "sesi_counter": 1,
        # Daftar sumber pada panel kanan (simpan hingga 10, maksimal 1 sumber aktif sekaligus)
        "daftar_sumber": [],
        "sumber_counter": 0,
        "chk_sumber_versi": 0,
        "dialog_uploader_versi": 0,
        # Tab 1: Ringkasan catatan, audio, & video (+ cache anti-render ulang)
        "ringkasan_hasil": None,
        "ringkasan_gaya": None,
        "ringkasan_waktu": None,
        "ringkasan_materi_hash": None,
        "ringkasan_cache": {},
        "ringkasan_audio_bytes": None,
        "ringkasan_audio_file": None,
        "ringkasan_audio_info": None,
        "ringkasan_audio_suara": None,
        "ringkasan_audio_durasi_scene": None,
        "audio_cache": {},
        "ringkasan_storyboard": None,
        "storyboard_cache": {},
        "ringkasan_video_bytes": None,
        "ringkasan_video_file": None,
        "ringkasan_video_info": None,
        "ringkasan_video_suara": None,
        "video_cache": {},
        "video_script_cache": {},
        # Tab 2: Kuis latihan interaktif (+ cache & jawaban tersimpan)
        "kuis_data": None,
        "kuis_raw_fallback": None,
        "kuis_jawaban_user": {},
        "kuis_sudah_dinilai": False,
        "kuis_id": 0,
        "kuis_pengaturan": {},
        "kuis_cache": {},
        # Tab 3: Penjelas konsep sulit
        "riwayat_konsep": [],
        # Cache ekstraksi PDF agar tidak membaca ulang file yang sama di setiap rerun
        "pdf_cache_key": None,
        "pdf_cache_result": None,
    }
    for kunci, nilai in nilai_awal.items():
        if kunci not in st.session_state:
            st.session_state[kunci] = nilai

    _dapatkan_atau_buat_workspace_id()
    if not st.session_state.get("_workspace_sudah_dimuat"):
        _muat_workspace_dari_disk()
        st.session_state["_workspace_sudah_dimuat"] = True


def _pastikan_maksimal_satu_sumber_aktif(
    daftar: list[dict], prioritas_id: str | None = None
) -> None:
    """Memastikan maksimal hanya 1 sumber yang berstatus aktif di dalam daftar sumber."""
    sudah_ada_aktif = False
    for s in daftar:
        sid = s.get("id")
        if prioritas_id is not None:
            aktif = sid == prioritas_id
        else:
            ingin_aktif = bool(s.get("aktif", False))
            aktif = ingin_aktif and not sudah_ada_aktif
            if aktif:
                sudah_ada_aktif = True
        s["aktif"] = aktif


def tambah_sumber_ke_sesi(judul: str, tipe: str, teks: str, meta: str) -> bool:
    """Menambahkan sumber baru ke daftar panel kanan dan menjadikannya satu-satunya sumber aktif."""
    daftar = st.session_state.get("daftar_sumber", [])
    if len(daftar) >= MAX_SUMBER:
        return False

    st.session_state["sumber_counter"] = st.session_state.get("sumber_counter", 0) + 1
    sumber_id = f"src_{st.session_state['sumber_counter']}"
    judul_rapi = re.sub(r"\s+", " ", (judul or "Sumber belajar")).strip()
    if len(judul_rapi) > 48:
        judul_rapi = judul_rapi[:45] + "…"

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
    _pastikan_maksimal_satu_sumber_aktif(daftar, prioritas_id=sumber_id)
    st.session_state["daftar_sumber"] = daftar
    st.session_state["chk_sumber_versi"] = st.session_state.get("chk_sumber_versi", 0) + 1
    return True


def hapus_sumber(sumber_id: str) -> None:
    """Menghapus satu sumber; jika sumber aktif terhapus, otomatis aktifkan sumber pertama yang tersisa."""
    daftar_lama = st.session_state.get("daftar_sumber", [])
    yang_dihapus_aktif = any(s.get("id") == sumber_id and bool(s.get("aktif", False)) for s in daftar_lama)
    daftar_baru = [s for s in daftar_lama if s.get("id") != sumber_id]
    if yang_dihapus_aktif and daftar_baru:
        _pastikan_maksimal_satu_sumber_aktif(daftar_baru, prioritas_id=daftar_baru[0].get("id"))
    st.session_state["daftar_sumber"] = daftar_baru
    st.session_state["chk_sumber_versi"] = st.session_state.get("chk_sumber_versi", 0) + 1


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
    return kandidat[:28] + "…" if len(kandidat) > 28 else kandidat


def simpan_sesi_aktif_ke_histori() -> None:
    """
    Menyimpan atau memperbarui sesi belajar aktif (seluruh sumber, hasil AI, cache, audio, video)
    ke daftar histori sidebar sekaligus menyimpannya ke disk workspace agar tahan refresh.
    """
    if _sesi_aktif_punya_isi():
        sesi_id = st.session_state.get("sesi_aktif_id", "sesi_1")
        snapshot_sesi = _bangun_snapshot_sesi_aktif()
        daftar_lama = [s for s in st.session_state.get("daftar_sesi", []) if s.get("id") != sesi_id]
        st.session_state["daftar_sesi"] = [snapshot_sesi] + daftar_lama

    _simpan_workspace_ke_disk()


def _bersihkan_area_kerja_aktif() -> None:
    """Mengosongkan workspace aktif dan daftar sumber untuk memulai sesi belajar baru."""
    st.session_state["daftar_sumber"] = []
    st.session_state["chk_sumber_versi"] = st.session_state.get("chk_sumber_versi", 0) + 1
    st.session_state["dialog_uploader_versi"] = st.session_state.get("dialog_uploader_versi", 0) + 1
    st.session_state["ringkasan_hasil"] = None
    st.session_state["ringkasan_gaya"] = None
    st.session_state["ringkasan_waktu"] = None
    st.session_state["ringkasan_materi_hash"] = None
    st.session_state["ringkasan_cache"] = {}
    st.session_state["ringkasan_audio_bytes"] = None
    st.session_state["ringkasan_audio_file"] = None
    st.session_state["ringkasan_audio_info"] = None
    st.session_state["ringkasan_audio_suara"] = None
    st.session_state["ringkasan_audio_durasi_scene"] = None
    st.session_state["audio_cache"] = {}
    st.session_state["ringkasan_storyboard"] = None
    st.session_state["storyboard_cache"] = {}
    st.session_state["ringkasan_video_bytes"] = None
    st.session_state["ringkasan_video_file"] = None
    st.session_state["ringkasan_video_info"] = None
    st.session_state["ringkasan_video_suara"] = None
    st.session_state["video_cache"] = {}
    st.session_state["video_script_cache"] = {}
    st.session_state["kuis_data"] = None
    st.session_state["kuis_raw_fallback"] = None
    st.session_state["kuis_jawaban_user"] = {}
    st.session_state["kuis_sudah_dinilai"] = False
    st.session_state["kuis_id"] = st.session_state.get("kuis_id", 0) + 1
    st.session_state["kuis_pengaturan"] = {}
    st.session_state["kuis_cache"] = {}
    st.session_state["riwayat_konsep"] = []
    st.session_state["konfirmasi_kosongkan_sumber"] = False
    st.session_state["konfirmasi_hapus_konsep"] = False
    st.session_state["konfirmasi_hapus_semua"] = False


def mulai_sesi_baru() -> None:
    """Menyimpan sesi sebelumnya lalu membuat ID sesi belajar baru tanpa menghapus riwayat lama."""
    if _sesi_aktif_punya_isi():
        simpan_sesi_aktif_ke_histori()
    st.session_state["sesi_counter"] = st.session_state.get("sesi_counter", 1) + 1
    st.session_state["sesi_aktif_id"] = f"sesi_{st.session_state['sesi_counter']}"
    _bersihkan_area_kerja_aktif()
    _simpan_workspace_ke_disk()


def muat_sesi_dari_histori(sesi_id: str) -> None:
    """
    Memulihkan seluruh sumber, ringkasan, audio, video, kuis, dan riwayat konsep dari histori
    tanpa memanggil AI atau merender ulang media.
    """
    sesi_sekarang = st.session_state.get("sesi_aktif_id")
    if sesi_id != sesi_sekarang and _sesi_aktif_punya_isi():
        simpan_sesi_aktif_ke_histori()

    target = next(
        (s for s in st.session_state.get("daftar_sesi", []) if s.get("id") == sesi_id),
        None,
    )
    if target is None:
        return

    _terapkan_snapshot_ke_state(target)
    _simpan_workspace_ke_disk()


def hapus_sesi_dari_histori(sesi_id: str) -> None:
    """Menghapus satu sesi dari daftar histori di sidebar serta membersihkan file media yatimnya."""
    st.session_state["daftar_sesi"] = [
        s for s in st.session_state.get("daftar_sesi", []) if s.get("id") != sesi_id
    ]
    if st.session_state.get("sesi_aktif_id") == sesi_id:
        st.session_state["sesi_counter"] = st.session_state.get("sesi_counter", 1) + 1
        st.session_state["sesi_aktif_id"] = f"sesi_{st.session_state['sesi_counter']}"
        _bersihkan_area_kerja_aktif()
    _hapus_media_yatim()
    _simpan_workspace_ke_disk()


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
    Mengambil maksimal 1 sumber yang sedang dicentang aktif di panel kanan,
    lalu memotong aman bila melebihi batas karakter (MAX_MATERIAL_CHARS).
    Mengembalikan: (materi_aman, terpotong, panjang_asli, jumlah_sumber_aktif).
    """
    daftar_sumber = st.session_state.get("daftar_sumber", [])
    sumber_aktif = [s for s in daftar_sumber if s.get("aktif", True) and s.get("teks", "").strip()]
    if not sumber_aktif:
        return "", False, 0, 0

    sumber_tunggal = sumber_aktif[0]
    teks_sumber = f"=== SUMBER: {sumber_tunggal['judul']} ({sumber_tunggal['tipe'].upper()}) ===\n{sumber_tunggal['teks'].strip()}"
    materi_aman, terpotong, panjang_asli = potong_teks_aman(teks_sumber, MAX_MATERIAL_CHARS)
    return materi_aman, terpotong, panjang_asli, 1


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


def _dapatkan_ffmpeg_exe() -> str | None:
    """Mencari executable ffmpeg dari imageio-ffmpeg atau PATH sistem."""
    ffmpeg_exe = None
    if imageio_ffmpeg is not None:
        try:
            ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            ffmpeg_exe = None
    if not ffmpeg_exe:
        ffmpeg_exe = shutil.which("ffmpeg")
    return ffmpeg_exe


def _ukur_durasi_audio_detik(ffmpeg_exe: str, mp3_path: Path, perkiraan_default: float = 18.0) -> float:
    """Mengukur durasi file MP3 dalam detik menggunakan output ffmpeg."""
    try:
        res = subprocess.run(
            [ffmpeg_exe, "-i", str(mp3_path)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15,
        )
        cocok = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr or "")
        if cocok:
            jam = int(cocok.group(1))
            menit = int(cocok.group(2))
            detik = float(cocok.group(3))
            total = jam * 3600 + menit * 60 + detik
            if total > 0.35:
                return total
    except Exception:
        pass
    return perkiraan_default


async def _hasilkan_stream_edge_tts(teks: str, kode_suara: str, rate: str = "+4%") -> bytes:
    """Mengambil aliran audio MP3 dari edge-tts ke dalam bytes di memori."""
    komunikator = edge_tts.Communicate(teks, kode_suara, rate=rate)
    potongan_audio = bytearray()
    async for bagian in komunikator.stream():
        if bagian.get("type") == "audio":
            potongan_audio.extend(bagian["data"])
    return bytes(potongan_audio)


async def _hasilkan_semua_segmen_edge_tts(
    teks_list: list[str], kode_suara: str, rate: str = "+4%"
) -> list[bytes]:
    """Menjalankan sintesis edge-tts secara paralel untuk setiap segmen scene."""
    tugas = [_hasilkan_stream_edge_tts(t, kode_suara, rate=rate) for t in teks_list]
    return list(await asyncio.gather(*tugas))


def _bersihkan_teks_voiceover(teks: str) -> str:
    """Membersihkan karakter Markdown agar teks narasi voice over terdengar luwes."""
    teks_polos = re.sub(r"[#*`_>-]+", " ", teks or "")
    return re.sub(r"\s+", " ", teks_polos).strip()


def buat_audio_ringkasan(
    teks_markdown: str, label_suara: str = "Gadis (Wanita)", rate: str = "+4%", bahasa: str = "id"
) -> tuple[bytes | None, str | None, str]:
    """
    Mengubah teks ringkasan Markdown menjadi audio MP3 (Bahasa Indonesia / Inggris) yang natural
    memakai edge-tts gratis tanpa API key, dengan fallback otomatis ke gTTS.
    """
    teks_polos = _bersihkan_teks_voiceover(teks_markdown)
    if not teks_polos:
        return None, ("Summary text is empty." if bahasa == "en" else "Teks ringkasan kosong."), ""

    # Batasi agar pembuatan audio cepat & ringan (< 3.500 karakter)
    if len(teks_polos) > 3500:
        teks_polos = teks_polos[:3500].rsplit(" ", 1)[0]

    kode_suara, kode_gtts = _kode_suara_tts(label_suara, bahasa)

    # 1. Coba mesin utama: edge-tts
    if edge_tts is not None:
        loop = asyncio.new_event_loop()
        try:
            audio_bytes = loop.run_until_complete(
                _hasilkan_stream_edge_tts(teks_polos, kode_suara, rate=rate)
            )
            if audio_bytes:
                label_info = f"Neural Voice: {label_suara}" if bahasa == "en" else f"Suara Neural: {label_suara}"
                return audio_bytes, None, label_info
        except Exception:
            pass
        finally:
            loop.close()

    # 2. Fallback otomatis ke gTTS bila edge-tts sedang tidak dapat dijangkau
    if gTTS is not None:
        try:
            buffer_mp3 = io.BytesIO()
            tts = gTTS(text=teks_polos, lang=kode_gtts, slow=False)
            tts.write_to_fp(buffer_mp3)
            buffer_mp3.seek(0)
            return buffer_mp3.read(), None, ("Backup voice (gTTS)" if bahasa == "en" else "Suara cadangan (gTTS)")
        except Exception:
            pass

    return (
        None,
        (
            "Failed to generate summary audio. Check your internet connection and try again."
            if bahasa == "en"
            else "Gagal membuat audio ringkasan. Pastikan koneksi internet aktif lalu coba lagi."
        ),
        "",
    )


def buat_audio_per_scene_dan_gabung(
    scenes: list[dict], label_suara: str = "Gadis (Wanita)", bahasa: str = "id"
) -> tuple[bytes | None, list[float] | None, str | None, str]:
    """
    Menghasilkan audio voice over per-scene secara paralel agar pergantian scene video
    sinkron tepat saat narator selesai berbicara, lalu menggabungkannya menjadi satu MP3.
    Mengembalikan: (mp3_bytes, daftar_durasi_detik_atau_None, error_msg, info_suara).
    """
    if not scenes:
        return None, None, ("Narration scenes are empty." if bahasa == "en" else "Daftar scene narasi kosong."), ""

    teks_scenes: list[str] = []
    for s in scenes:
        t = _bersihkan_teks_voiceover(s.get("narasi", ""))
        if not t:
            t = _bersihkan_teks_voiceover(s.get("kata_kunci_utama", "Study material" if bahasa == "en" else "Materi belajar"))
        teks_scenes.append(t)

    ffmpeg_exe = _dapatkan_ffmpeg_exe()
    kode_suara, _ = _kode_suara_tts(label_suara, bahasa)
    label_info = f"Neural Voice: {label_suara}" if bahasa == "en" else f"Suara Neural: {label_suara}"

    # 1. Sintesis paralel via edge-tts agar cepat & tepat per-scene
    if edge_tts is not None:
        loop = asyncio.new_event_loop()
        try:
            seg_bytes_list = loop.run_until_complete(
                _hasilkan_semua_segmen_edge_tts(teks_scenes, kode_suara, rate="+4%")
            )
        except Exception:
            seg_bytes_list = []
        finally:
            loop.close()

        if len(seg_bytes_list) == len(teks_scenes) and all(seg_bytes_list):
            try:
                with tempfile.TemporaryDirectory() as tmp_dir:
                    tmp_path = Path(tmp_dir)
                    durasi_scene: list[float] = []
                    seg_paths: list[Path] = []
                    for idx, (seg_bytes, teks_s) in enumerate(zip(seg_bytes_list, teks_scenes)):
                        p_seg = tmp_path / f"seg_{idx:02d}.mp3"
                        p_seg.write_bytes(seg_bytes)
                        seg_paths.append(p_seg)
                        perkiraan = max(2.2, len(teks_s) / 14.5)
                        if ffmpeg_exe:
                            dur = _ukur_durasi_audio_detik(ffmpeg_exe, p_seg, perkiraan_default=perkiraan)
                        else:
                            dur = perkiraan
                        durasi_scene.append(dur)

                    # Gabungkan segmen MP3 memakai concat demuxer (-c copy) tanpa perlu re-encode
                    mp3_gabung = None
                    if ffmpeg_exe:
                        daftar_txt = tmp_path / "concat.txt"
                        daftar_txt.write_text(
                            "\n".join(f"file '{p.as_posix()}'" for p in seg_paths),
                            encoding="utf-8",
                        )
                        out_mp3 = tmp_path / "voiceover_gabung.mp3"
                        res = subprocess.run(
                            [
                                ffmpeg_exe,
                                "-y",
                                "-f",
                                "concat",
                                "-safe",
                                "0",
                                "-i",
                                str(daftar_txt),
                                "-c",
                                "copy",
                                str(out_mp3),
                            ],
                            stdin=subprocess.DEVNULL,
                            capture_output=True,
                            timeout=20,
                        )
                        if res.returncode == 0 and out_mp3.exists() and out_mp3.stat().st_size > 0:
                            mp3_gabung = out_mp3.read_bytes()

                    if not mp3_gabung:
                        mp3_gabung = b"".join(seg_bytes_list)

                    return mp3_gabung, durasi_scene, None, label_info
            except Exception:
                return b"".join(seg_bytes_list), None, None, label_info

    # 2. Fallback ke pembuatan audio tunggal (durasi dibagi proporsional oleh video engine)
    naskah_gabung = " ".join(teks_scenes)
    audio_bytes, err_msg, info_suara = buat_audio_ringkasan(naskah_gabung, label_suara=label_suara, bahasa=bahasa)
    return audio_bytes, None, err_msg, info_suara


def buat_audio_sesuai_skrip_video(
    scenes: list[dict],
    label_suara: str,
    ffmpeg_exe: str,
    tmp_path: Path,
    bahasa: str = "id",
) -> tuple[Path | None, list[float] | None, str | None, str]:
    """
    Menghasilkan audio voice over per-beat yang diselaraskan ke timeline master skrip video
    (patokan durasi dari skrip, bukan TTS mentah), tanpa memotong satu suku kata pun.
    Mengembalikan: (jalur_wav_gabung, daftar_durasi_beat_final, pesan_error, info_suara).
    """
    if not scenes:
        return None, None, ("Video script is empty." if bahasa == "en" else "Skrip video kosong."), ""

    teks_scenes: list[str] = []
    for s in scenes:
        t = _bersihkan_teks_voiceover(s.get("narasi", ""))
        if not t:
            t = _bersihkan_teks_voiceover(s.get("kata_kunci_utama", "Study material" if bahasa == "en" else "Materi belajar"))
        teks_scenes.append(t)

    seg_bytes_list: list[bytes] = []
    kode_suara, kode_gtts = _kode_suara_tts(label_suara, bahasa)
    info_suara = f"Neural Voice: {label_suara}" if bahasa == "en" else f"Suara Neural: {label_suara}"

    if edge_tts is not None:
        loop = asyncio.new_event_loop()
        try:
            seg_bytes_list = loop.run_until_complete(
                _hasilkan_semua_segmen_edge_tts(teks_scenes, kode_suara, rate="+6%")
            )
        except Exception:
            seg_bytes_list = []
        finally:
            loop.close()

    if (len(seg_bytes_list) != len(teks_scenes) or not all(seg_bytes_list)) and gTTS is not None:
        seg_bytes_list = []
        info_suara = "Backup voice (gTTS)" if bahasa == "en" else "Suara cadangan (gTTS)"
        for teks_s in teks_scenes:
            try:
                buf = io.BytesIO()
                tts = gTTS(text=teks_s, lang=kode_gtts, slow=False)
                tts.write_to_fp(buf)
                seg_bytes_list.append(buf.getvalue())
            except Exception:
                seg_bytes_list = []
                break

    if len(seg_bytes_list) != len(teks_scenes) or not all(seg_bytes_list):
        return (
            None,
            None,
            "Gagal membuat audio narasi skrip video. Pastikan koneksi internet aktif lalu coba lagi.",
            "",
        )

    fit_paths: list[Path] = []
    durasi_final: list[float] = []

    for idx, (seg_bytes, scene, teks_s) in enumerate(zip(seg_bytes_list, scenes, teks_scenes)):
        p_raw = tmp_path / f"v_raw_{idx:02d}.mp3"
        p_fit = tmp_path / f"v_fit_{idx:02d}.wav"
        p_raw.write_bytes(seg_bytes)

        perkiraan = max(2.2, len(teks_s) / 14.5)
        dur_asli = _ukur_durasi_audio_detik(ffmpeg_exe, p_raw, perkiraan_default=perkiraan)
        try:
            dur_skrip = float(scene.get("durasi_detik", 5.5))
        except (TypeError, ValueError):
            dur_skrip = 5.5
        dur_skrip = max(3.6, min(10.5, dur_skrip))

        if dur_asli <= dur_skrip:
            dur_target = dur_skrip
            af_chain = "apad"
        else:
            tempo = min(1.15, dur_asli / max(0.8, dur_skrip - 0.15))
            if (dur_asli / tempo) <= dur_skrip:
                dur_target = dur_skrip
            else:
                tempo = 1.15
                dur_target = round((dur_asli / tempo) + 0.25, 3)
            af_chain = f"atempo={tempo:.3f},apad"

        res_fit = subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-i",
                str(p_raw),
                "-af",
                af_chain,
                "-t",
                f"{dur_target:.3f}",
                "-c:a",
                "pcm_s16le",
                "-ar",
                "44100",
                "-ac",
                "2",
                str(p_fit),
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=20,
        )
        if res_fit.returncode != 0 or not p_fit.exists() or p_fit.stat().st_size == 0:
            return None, None, "Gagal menyelaraskan segmen audio ke timeline skrip.", ""

        fit_paths.append(p_fit)
        durasi_final.append(round(dur_target, 3))

    out_wav = tmp_path / "voiceover_skrip.wav"
    if len(fit_paths) == 1:
        out_wav.write_bytes(fit_paths[0].read_bytes())
        return out_wav, durasi_final, None, info_suara

    cmd_concat = [ffmpeg_exe, "-y"]
    for p_f in fit_paths:
        cmd_concat.extend(["-i", str(p_f)])
    inputs_label = "".join(f"[{i}:a]" for i in range(len(fit_paths)))
    cmd_concat.extend(
        [
            "-filter_complex",
            f"{inputs_label}concat=n={len(fit_paths)}:v=0:a=1[aout]",
            "-map",
            "[aout]",
            "-c:a",
            "pcm_s16le",
            "-ar",
            "44100",
            "-ac",
            "2",
            str(out_wav),
        ]
    )
    res_concat = subprocess.run(
        cmd_concat,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=30,
    )
    if res_concat.returncode != 0 or not out_wav.exists() or out_wav.stat().st_size == 0:
        return None, None, "Gagal menggabungkan track audio timeline skrip.", ""

    return out_wav, durasi_final, None, info_suara


@lru_cache(maxsize=64)
def _muat_font_slide(ukuran: int, tebal: bool = False):
    """Memuat font geometris modern (Plus Jakarta Sans) dengan cache agar 30 FPS cepat."""
    kandidat = (
        [
            str(FONT_BOLD_PATH),
            str(FONT_SEMI_PATH),
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
        if tebal
        else [
            str(FONT_SEMI_PATH),
            str(FONT_BOLD_PATH),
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
    """Menghilangkan simbol Markdown agar rapi diolah menjadi kata kunci dan narasi."""
    bersih = re.sub(r"\*\*(.*?)\*\*", r"\1", teks or "")
    bersih = re.sub(r"`(.*?)`", r"\1", bersih)
    bersih = re.sub(r"^\s*[-*•]\s+", "", bersih)
    return re.sub(r"\s+", " ", bersih).strip()


def _potong_kata_rapi(teks: str, maks_kar: int = 24) -> str:
    """Memendekkan frasa tepat di batas kata tanpa elipsis maupun kata sambung menggantung."""
    kata_gantung = {"di", "ke", "dari", "pada", "untuk", "yang", "dan", "atau", "dengan", "dalam", "sebagai"}
    teks_bersih = re.sub(r"\s+", " ", (teks or "")).strip(" .,;:-")
    if len(teks_bersih) <= maks_kar:
        kata_akhir = teks_bersih.split()
        while len(kata_akhir) > 1 and kata_akhir[-1].lower() in kata_gantung:
            kata_akhir.pop()
        return " ".join(kata_akhir).strip(" .,;:-")

    kata_list = teks_bersih.split()
    hasil_kata: list[str] = []
    for k in kata_list:
        kandidat = " ".join(hasil_kata + [k]) if hasil_kata else k
        if len(kandidat) <= maks_kar:
            hasil_kata.append(k)
        else:
            break
    while len(hasil_kata) > 1 and hasil_kata[-1].lower() in kata_gantung:
        hasil_kata.pop()
    if hasil_kata:
        return " ".join(hasil_kata).strip(" .,;:-")
    return teks_bersih[:maks_kar].strip(" .,;:-")


def _ekstrak_kata_kunci_pendek(teks: str, maks_kata: int = 4, maks_kar: int = 24) -> str:
    """Mengambil frasa kata kunci utuh dari kalimat tanpa terpotong elipsis dan bebas tumpang tindih."""
    bersih = _bersihkan_teks_slide(teks)
    if not bersih:
        return "Kata Kunci"

    # Jika formatnya "Istilah: penjelasan", ambil nama istilahnya saja
    if ":" in bersih:
        bagian_kiri = bersih.split(":", 1)[0].strip()
        if 2 <= len(bagian_kiri) <= maks_kar + 8:
            bersih = bagian_kiri

    kata_henti = {
        "adalah", "merupakan", "yaitu", "yakni", "untuk", "dalam", "dengan",
        "pada", "dari", "di", "ke", "yang", "dan", "atau", "bahwa", "sebagai", "oleh",
        "hal", "secara", "ketika", "saat", "berdasarkan", "terjadi", "sehingga",
        "ini", "itu", "menjadi", "membuat", "terhadap", "melalui", "berikut",
    }
    kata_list = [k.strip(".,;!?()[]{}\"'") for k in bersih.split()]
    kata_inti = [k for k in kata_list if k and k.lower() not in kata_henti]
    pilihan = kata_inti[:maks_kata] if len(kata_inti) >= 2 else kata_list[:maks_kata]
    hasil = " ".join(pilihan).strip() or bersih
    return _potong_kata_rapi(hasil, maks_kar=maks_kar) or "Kata Kunci"


def _susun_narasi_dan_scene_motion(
    teks_markdown: str, judul_topik: str, gaya: str, bahasa: str = "id"
) -> tuple[str, list[dict]]:
    """
    Fallback deterministik yang menyusun naskah voice over bergaya explainer santai
    sekaligus daftar scene motion grafis dengan variasi layout & kata kunci bersih.
    """
    is_en = bahasa == "en"
    topik_bersih = _bersihkan_teks_slide(judul_topik) or ("Study Material" if is_en else "Materi Belajar")
    topik_singkat = _ekstrak_kata_kunci_pendek(topik_bersih, maks_kata=3, maks_kar=20)

    # Kelompokkan isi ringkasan berdasarkan heading ##
    bagian_map: list[tuple[str, list[str]]] = []
    judul_bagian = "Main Takeaways" if is_en else "Intisari Utama"
    butir: list[str] = []
    for baris_mentah in (teks_markdown or "").splitlines():
        baris = baris_mentah.strip()
        if not baris:
            continue
        if baris.startswith("#"):
            if butir:
                bagian_map.append((judul_bagian, butir))
                butir = []
            judul_bagian = _bersihkan_teks_slide(baris.lstrip("#").strip()) or ("Material" if is_en else "Materi")
        else:
            teks_butir = _bersihkan_teks_slide(baris)
            if teks_butir:
                butir.append(teks_butir)
    if butir:
        bagian_map.append((judul_bagian, butir))

    intisari_kalimat: list[str] = []
    poin_kalimat: list[str] = []
    istilah_kalimat: list[str] = []
    for jdl, isi in bagian_map:
        jdl_low = jdl.lower()
        if "intisari" in jdl_low or "takeaway" in jdl_low or "overview" in jdl_low:
            intisari_kalimat.extend(isi)
        elif "istilah" in jdl_low or "term" in jdl_low or "glossary" in jdl_low:
            istilah_kalimat.extend(isi)
        else:
            poin_kalimat.extend(isi)

    if not intisari_kalimat and bagian_map:
        intisari_kalimat = bagian_map[0][1][:2]
    if not poin_kalimat and len(bagian_map) > 1:
        poin_kalimat = bagian_map[1][1]

    scenes: list[dict] = []

    # Scene 1: Cover hook
    scenes.append(
        {
            "layout": "cover",
            "label_atas": f"{gaya.upper()} MODULE"[:18] if is_en else f"MODUL {gaya.upper()}"[:18],
            "kata_kunci_utama": topik_singkat.upper(),
            "daftar_chip": (
                ["CORE IDEA", "KEY FLOW", "QUIZ READY"]
                if is_en
                else ["KONSEP INTI", "ALUR PENTING", "SIAP KUIS"]
            ),
            "narasi": (
                f"Ever wondered how {topik_bersih} actually works? "
                f"In less than a minute, let's break down the essentials in {gaya} style."
                if is_en
                else (
                    f"Pernah bingung memahami {topik_bersih}? "
                    f"Tenang, dalam beberapa puluh detik ini kita bedah intinya dengan gaya {gaya}."
                )
            ),
            "pose": 2,
        }
    )

    # Scene 2: Intisari Utama (Kartu putih modern)
    if intisari_kalimat:
        gabung_inti = " ".join(intisari_kalimat[:2])
        kata_kunci_inti = _ekstrak_kata_kunci_pendek(intisari_kalimat[0], maks_kata=3, maks_kar=20)
        potong_inti = re.split(r"(?<=[.!?])\s+", gabung_inti)
        chip_inti = [_ekstrak_kata_kunci_pendek(k, maks_kata=3, maks_kar=24) for k in potong_inti[:3] if k.strip()]
        if not chip_inti:
            chip_inti = [kata_kunci_inti]
        scenes.append(
            {
                "layout": "kartu",
                "label_atas": "CORE CONCEPT" if is_en else "KONSEP INTI",
                "kata_kunci_utama": kata_kunci_inti.upper(),
                "daftar_chip": chip_inti,
                "narasi": (f"Here is the big picture. {gabung_inti}" if is_en else f"Gambaran besarnya begini. {gabung_inti}"),
                "pose": 1,
            }
        )

    # Scene 3: Poin-Poin Penting (Mockup HP modern)
    if poin_kalimat:
        poin_terpilih = poin_kalimat[:3]
        kata_utama_poin = _ekstrak_kata_kunci_pendek(poin_terpilih[0], maks_kata=3, maks_kar=18)
        chip_poin = [_ekstrak_kata_kunci_pendek(p, maks_kata=3, maks_kar=22) for p in poin_terpilih]
        narasi_poin = (
            ("To make it stick, keep these key points in mind. " if is_en else "Biar makin kebayang, pegang poin kuncinya ini. ")
            + ". ".join(poin_terpilih)
        )
        scenes.append(
            {
                "layout": "hp",
                "label_atas": "KEY POINTS" if is_en else "POIN KUNCI",
                "kata_kunci_utama": kata_utama_poin.upper(),
                "daftar_chip": chip_poin,
                "narasi": narasi_poin,
                "pose": 3,
            }
        )

    # Scene 4: Perbandingan / Detail Lanjutan (Layout 2 kolom jika minimal 2 poin)
    if len(poin_kalimat) > 3:
        poin_lanjutan = poin_kalimat[3:6]
        kata_utama_2 = _ekstrak_kata_kunci_pendek(poin_lanjutan[0], maks_kata=3, maks_kar=18)
        chip_2 = [_ekstrak_kata_kunci_pendek(p, maks_kata=3, maks_kar=24) for p in poin_lanjutan]
        scenes.append(
            {
                "layout": "banding" if len(chip_2) >= 2 else "kartu",
                "label_atas": (
                    ("FLOW & LINKS" if len(chip_2) >= 2 else "KEY DETAILS")
                    if is_en
                    else ("ALUR & HUBUNGAN" if len(chip_2) >= 2 else "DETAIL PENTING")
                ),
                "kata_kunci_utama": kata_utama_2.upper(),
                "daftar_chip": chip_2,
                "narasi": (
                    ("Also pay attention to these next crucial details. " if is_en else "Perhatikan juga bagian penting berikutnya. ")
                    + ". ".join(poin_lanjutan)
                ),
                "pose": 1,
            }
        )

    # Scene 5: Istilah Kunci (Banding atau HP)
    if istilah_kalimat:
        istilah_terpilih = istilah_kalimat[:3]
        chip_istilah = [_ekstrak_kata_kunci_pendek(i, maks_kata=3, maks_kar=22) for i in istilah_terpilih]
        kata_istilah = chip_istilah[0] if chip_istilah else ("KEY TERMS" if is_en else "ISTILAH WAJIB")
        layout_istilah = "banding" if scenes[-1]["layout"] != "banding" and len(chip_istilah) >= 2 else "kartu"
        scenes.append(
            {
                "layout": layout_istilah,
                "label_atas": "KEY TERMS" if is_en else "ISTILAH WAJIB",
                "kata_kunci_utama": kata_istilah.upper(),
                "daftar_chip": chip_istilah,
                "narasi": (
                    ("Before any quiz, lock these essential terms into memory. " if is_en else "Sebelum ujian, kunci dulu istilah penting ini di ingatanmu. ")
                    + ". ".join(istilah_terpilih)
                ),
                "pose": 3,
            }
        )

    # Scene penutup
    scenes.append(
        {
            "layout": "outro",
            "label_atas": "SUMMARY" if is_en else "KESIMPULAN",
            "kata_kunci_utama": "TEST IN QUIZ!" if is_en else "UJI DI KUIS!",
            "daftar_chip": (
                ["GRASP IDEAS", "PRACTICE QUIZ", "EXAM READY"]
                if is_en
                else ["PAHAM KONSEP", "LATIHAN SOAL", "SIAP UJIAN"]
            ),
            "narasi": (
                "Now you have the full core picture. Head over to the Practice quiz tab to lock everything in!"
                if is_en
                else (
                    "Nah, sekarang kamu sudah pegang intisarinya. "
                    "Langsung lanjut ke tab Kuis latihan biar materinya nempel kuat!"
                )
            ),
            "pose": 0,
        }
    )

    naskah_lengkap = " ".join(s["narasi"] for s in scenes).strip()
    return naskah_lengkap, scenes


def _validasi_dan_rapikan_storyboard(teks_mentah: str) -> list[dict] | None:
    """Mem-parse dan menormalisasi JSON storyboard video dari AI agar aman dirender tanpa teks tumpuk."""
    teks = (teks_mentah or "").strip()
    if not teks:
        return None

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

    if isinstance(data, dict):
        daftar_raw = data.get("scenes") or data.get("scene") or data.get("slide")
    elif isinstance(data, list):
        daftar_raw = data
    else:
        daftar_raw = None

    if not isinstance(daftar_raw, list) or len(daftar_raw) < 3:
        return None

    layout_tengah_cadangan = ["kartu", "hp", "banding", "kartu"]
    hasil: list[dict] = []
    daftar_terpotong = daftar_raw[:6]
    total_idx = len(daftar_terpotong)

    for idx, item in enumerate(daftar_terpotong):
        if not isinstance(item, dict):
            continue

        layout_mentah = str(item.get("layout", "")).strip().lower()
        if idx == 0:
            layout = "cover"
        elif idx == total_idx - 1:
            layout = "outro"
        elif layout_mentah in {"kartu", "hp", "banding"}:
            layout = layout_mentah
        else:
            layout = layout_tengah_cadangan[(idx - 1) % len(layout_tengah_cadangan)]

        label_atas = _potong_kata_rapi(
            _bersihkan_teks_slide(str(item.get("label_atas", "POIN MATERI"))), maks_kar=18
        ).upper() or "POIN MATERI"

        kata_utama = _potong_kata_rapi(
            _bersihkan_teks_slide(str(item.get("kata_kunci_utama", "KONSEP INTI"))), maks_kar=22
        ).upper() or "KONSEP INTI"

        chip_mentah = item.get("daftar_chip") or []
        if not isinstance(chip_mentah, list):
            chip_mentah = [str(chip_mentah)]
        chip_bersih: list[str] = []
        for ch in chip_mentah[:3]:
            teks_ch = _potong_kata_rapi(_bersihkan_teks_slide(str(ch)), maks_kar=24)
            if teks_ch:
                chip_bersih.append(teks_ch)
        if not chip_bersih:
            chip_bersih = [kata_utama.title()]

        # Pastikan layout banding minimal punya 2 kartu perbandingan agar simetris
        if layout == "banding" and len(chip_bersih) < 2:
            layout = "kartu"

        narasi = _bersihkan_teks_voiceover(str(item.get("narasi", "")))
        if len(narasi.split()) < 4:
            narasi = f"Perhatikan bagian {kata_utama.lower()}. " + ", ".join(chip_bersih) + "."

        try:
            pose = int(item.get("pose", idx % 4)) % 4
        except (TypeError, ValueError):
            pose = idx % 4

        hasil.append(
            {
                "layout": layout,
                "label_atas": label_atas,
                "kata_kunci_utama": kata_utama,
                "daftar_chip": chip_bersih,
                "narasi": narasi,
                "pose": pose,
            }
        )

    if len(hasil) < 3:
        return None
    hasil[0]["layout"] = "cover"
    hasil[-1]["layout"] = "outro"
    return hasil


def buat_storyboard_motion_ai(
    teks_markdown: str,
    judul_topik: str,
    gaya: str,
    api_key: str = "",
    provider_name: str = "",
    model_name: str = "",
    bahasa: str = "id",
) -> tuple[list[dict], bool]:
    """
    Menyusun storyboard video explainer terstruktur memakai AI (anti-halusinasi) agar materi
    tajam, narasi luwes seperti mentor, dan kata kunci layar ringkas. Otomatis fallback bila offline.
    """
    if api_key and provider_name and model_name and teks_markdown.strip():
        topik_bersih = _bersihkan_teks_slide(judul_topik) or ("Study Material" if bahasa == "en" else "Materi Belajar")
        if bahasa == "en":
            prompt = f"""You are an English Educational Explainer Video Director.
Turn the study summary below into a 5-to-6-scene motion-graphics storyboard spoken like a friendly mentor explaining to a student.

STRICT RULES:
1. ZERO HALLUCINATION: Use ONLY facts and concepts present in the study summary below.
2. NARRATION ("narasi"):
   - Natural spoken English, warm, clear, and engaging.
   - NEVER read bullet points stiffly or mention Markdown symbols.
   - Keep each scene 1-2 crisp sentences (about 14-26 words).
3. ON-SCREEN KEYWORDS ONLY (NO OVERCROWDING):
   - "label_atas": 1-2 short UPPERCASE words (max 16 chars, e.g. "CORE IDEA", "STEP 1 VS 2", "KEY TERMS").
   - "kata_kunci_utama": MAX 3 UPPERCASE WORDS (max 20 chars).
   - "daftar_chip": 2 to 3 super short keyword phrases (2-4 words, max 22 chars each).
4. 5-6 SCENE FLOW: cover -> kartu -> hp -> banding -> kartu/hp -> outro (invite user to Practice quiz tab).
5. Return ONLY valid JSON without markdown fences.

JSON format:
{{
  "scenes": [
    {{
      "layout": "cover",
      "label_atas": "HOOK",
      "kata_kunci_utama": "SHORT TOPIC",
      "daftar_chip": ["CORE CONCEPT", "REAL EXAMPLE", "QUIZ READY"],
      "narasi": "A friendly, curious opening hook...",
      "pose": 2
    }}
  ]
}}

TOPIC: {topik_bersih} (Style: {gaya})
STUDY SUMMARY:
\"\"\"
{teks_markdown[:5000]}
\"\"\"
"""
        else:
            prompt = f"""Kamu adalah Sutradara Video Explainer Edukasi Bahasa Indonesia.
Ubah ringkasan materi di bawah ini menjadi storyboard video motion grafis berisi 5 sampai 6 scene yang mengalir seperti mentor ramah menjelaskan ke pelajar.

ATURAN WAJIB:
1. ANTI-HALUSINASI: Gunakan HANYA fakta dan konsep yang ada pada ringkasan materi di bawah.
2. PENYAMPAIAN NARASI ("narasi"):
   - Pakai bahasa Indonesia lisan yang akrab, santai tapi cerdas (contoh: "Pernah penasaran kenapa...", "Bayangin begini...", "Nah, kuncinya ada di tiga hal ini...").
   - DILARANG membaca daftar poin secara kaku atau menyebut simbol Markdown.
   - Setiap scene 1-2 kalimat padat (sekitar 15-28 kata) supaya ritme video hidup dan tidak bertele-tele.
3. TEKS LAYAR KHUSUS KATA KUNCI (ANTI-TUMPUK):
   - "label_atas": 1-2 kata pendek HURUF BESAR (maks 16 huruf, contoh: "KONSEP INTI", "TAHAP 1 VS 2", "ISTILAH WAJIB").
   - "kata_kunci_utama": MAKSIMAL 3 KATA HURUF BESAR (maks 20 huruf). Dilarang membuat kalimat panjang.
   - "daftar_chip": 2 sampai 3 frasa kata kunci super singkat (2-4 kata, maks 22 huruf per chip).
4. STRUKTUR 5-6 SCENE:
   - Scene 1: layout "cover" (Hook pertanyaan menarik + topik utama)
   - Scene 2: layout "kartu" (Inti konsep yang paling gampang dipahami)
   - Scene 3: layout "hp" (3 poin kunci / langkah penting)
   - Scene 4: layout "banding" (Perbandingan 2 sisi, sebab-akibat, atau analogi dari materi; wajib isi 2-3 chip)
   - Scene 5: layout "kartu" atau "hp" (Istilah wajib hafal / detail penting)
   - Scene terakhir: layout "outro" (Takeaway 1 kalimat + ajakan uji diri di tab Kuis latihan)
5. Kembalikan HANYA JSON valid tanpa markdown pembungkus.

Format JSON persis:
{{
  "scenes": [
    {{
      "layout": "cover",
      "label_atas": "HOOK BELAJAR",
      "kata_kunci_utama": "TOPIK SINGKAT",
      "daftar_chip": ["KONSEP INTI", "CONTOH NYATA", "SIAP UJIAN"],
      "narasi": "Kalimat hook yang ramah dan bikin penasaran...",
      "pose": 2
    }}
  ]
}}

TOPIK: {topik_bersih} (Gaya: {gaya})
RINGKASAN MATERI:
\"\"\"
{teks_markdown[:5000]}
\"\"\"
"""
        sukses, hasil_raw = panggil_ai(
            prompt=prompt,
            api_key=api_key,
            provider_name=provider_name,
            model_name=model_name,
            temperature=0.35,
            json_mode=True,
        )
        if sukses:
            scenes_ai = _validasi_dan_rapikan_storyboard(hasil_raw)
            if scenes_ai:
                return scenes_ai, True

    _, scenes_fallback = _susun_narasi_dan_scene_motion(teks_markdown, judul_topik, gaya, bahasa=bahasa)
    return scenes_fallback, False


IKON_PIXEL_VALID = ("book", "bolt", "brain", "leaf", "flask", "gear", "globe", "chart", "trophy", "spark")
VISUAL_MATERI_VALID = (
    "jantung",
    "paru_napas",
    "fotosintesis",
    "otak",
    "dna_sel",
    "atom_kimia",
    "tata_surya",
    "listrik_fisika",
    "komputer_ai",
    "ekonomi_grafik",
    "sejarah_peta",
    "buku_ilmu",
)
PANGGUNG_HIBIT_VALID = ("stage_hook", "stage_desk", "stage_phone", "stage_versus", "stage_diagram", "stage_outro")
AKSI_VISUAL_VALID = ("pixel_wipe", "slide_push", "cross_fade")


def _pilih_visual_materi_dari_teks(teks: str, teks_cadangan: str = "") -> str:
    """Memilih ilustrasi animasi Hi-Bit Pixel yang paling cocok dengan isi materi pelajaran (ID & EN)."""
    aturan = [
        ("jantung", ("jantung", "kardio", "serambi", "atrium", "bilik", "ventrikel", "aorta", "arteri", "vena", "kapiler", "nadi", "detak", "pompa darah", "peredaran darah", "sirkulasi darah", "hemoglobin", "heart", "cardiac", "ventricle", "blood", "pulse", "circulation")),
        ("paru_napas", ("paru", "pernapasan", "respirasi", "alveolus", "bronkus", "trakea", "napas", "diafragma", "paru-paru", "lung", "lungs", "breathing", "respiration", "alveoli", "trachea", "diaphragm")),
        ("fotosintesis", ("fotosintesis", "klorofil", "kloroplas", "tilakoid", "stroma", "calvin", "tumbuhan", "daun", "stomata", "photosynthesis", "chlorophyll", "chloroplast", "plant", "leaf", "leaves")),
        ("dna_sel", ("dna", "rna", "gen", "genetika", "kromosom", "mitosis", "meiosis", "ribosom", "nukleus", "membran sel", "eukariotik", "prokariotik", "gene", "genetics", "chromosome", "nucleus", "cell")),
        ("otak", ("otak", "neuron", "sinapsis", "saraf", "kognitif", "memori", "refleks", "psikologi", "indra", "brain", "synapse", "nerve", "cognitive", "memory", "psychology")),
        ("atom_kimia", ("atom", "elektron", "proton", "neutron", "kimia", "molekul", "ion", "kovalen", "asam", "basa", "larutan", "reaksi kimia", "tabel periodik", "ph", "chemistry", "molecule", "chemical", "acid", "electron")),
        ("tata_surya", ("tata surya", "planet", "orbit", "matahari", "bulan", "galaksi", "bintang", "rotasi", "revolusi", "gravitasi", "astronomi", "solar system", "sun", "moon", "galaxy", "gravity", "astronomy")),
        ("listrik_fisika", ("listrik", "arus", "tegangan", "volt", "ampere", "hambatan", "ohm", "rangkaian", "magnet", "dinamo", "gelombang", "listrik statis", "energi kinetik", "electric", "electricity", "voltage", "circuit", "physics", "energy", "wave")),
        ("komputer_ai", ("komputer", "algoritma", "pemrograman", "coding", "python", "ai", "kecerdasan buatan", "machine learning", "neural", "database", "jaringan komputer", "cpu", "software", "computer", "algorithm", "programming")),
        ("ekonomi_grafik", ("ekonomi", "inflasi", "permintaan", "penawaran", "pasar", "pdb", "saham", "investasi", "akuntansi", "laba", "statistik", "kurva", "persentase", "economy", "economics", "inflation", "market", "finance", "statistics")),
        ("sejarah_peta", ("sejarah", "kerajaan", "kolonial", "proklamasi", "kemerdekaan", "revolusi industri", "perang dunia", "peta", "benua", "geografi", "hukum", "konstitusi", "pancasila", "history", "kingdom", "war", "geography", "law", "constitution")),
    ]
    for sumber in ((teks or "").lower(), (teks_cadangan or "").lower()):
        if not sumber:
            continue
        for nama_visual, kata_kunci in aturan:
            if any(k in sumber for k in kata_kunci):
                return nama_visual
    return "buku_ilmu"


def _pilih_ikon_pixel_dari_teks(teks: str) -> str:
    """Memilih ikon Hi-Bit Pixel paling relevan dengan isi teks beat."""
    low = (teks or "").lower()
    aturan = [
        ("leaf", ("tumbuhan", "daun", "klorofil", "fotosintesis", "sel", "ekosistem", "hayati", "biologi", "alam")),
        ("flask", ("kimia", "reaksi", "atom", "molekul", "asam", "basa", "larutan", "zat", "oksigen", "glukosa")),
        ("bolt", ("energi", "listrik", "cepat", "hook", "kilat", "daya", "cahaya", "foton", "tegangan")),
        ("brain", ("otak", "kognitif", "konsep", "logika", "saraf", "belajar", "ai", "model", "algoritma")),
        ("gear", ("mekanisme", "proses", "tahap", "sistem", "mesin", "alur", "cara kerja", "rekayasa")),
        ("globe", ("dunia", "bumi", "sejarah", "sosial", "geografi", "internet", "negara", "lingkungan")),
        ("chart", ("data", "grafik", "statistik", "perbandingan", "persen", "ekonomi", "rasio", "hasil")),
        ("trophy", ("juara", "kuis", "ujian", "nilai", "sukses", "level", "target", "kesimpulan")),
        ("spark", ("tips", "trik", "kunci", "fakta", "unik", "ajaib", "intinya")),
    ]
    for nama_ikon, kata_kunci in aturan:
        if any(k in low for k in kata_kunci):
            return nama_ikon
    return "book"


def _estimasikan_durasi_beat_skrip(narasi: str, min_d: float = 4.2, max_d: float = 8.5) -> float:
    """Menghitung target durasi beat pada skrip Instagram explainer berdasarkan ritme bicara alami."""
    jumlah_kata = len((narasi or "").split())
    detik = max(min_d, min(max_d, round(jumlah_kata / 2.45 + 0.9, 1)))
    return detik


def _ringkas_kalimat_reels(teks: str, maks_kata: int = 20) -> str:
    """Memadatkan narasi fallback agar ritme beat tetap lincah ala Instagram Reels (12-21 kata)."""
    kalimat_pertama = re.split(r"(?<=[.!?])\s+", (teks or "").strip())[0]
    kata = kalimat_pertama.split()
    if len(kata) <= maks_kata:
        return kalimat_pertama if kalimat_pertama.endswith((".", "!", "?")) else f"{kalimat_pertama}."
    potong = " ".join(kata[:maks_kata]).rstrip(",;:-")
    return potong if potong.endswith((".", "!", "?")) else f"{potong}."


def _susun_skrip_video_instagram_fallback(
    teks_markdown: str, judul_topik: str, gaya: str, bahasa: str = "id"
) -> list[dict]:
    """
    Menyusun skrip video edukasi ala Instagram Reels secara deterministik (tersembunyi dari user)
    sebagai patokan utama durasi, panggung visual beragam, ikon bervariasi, dan narasi ringkas.
    """
    _, scenes_dasar = _susun_narasi_dan_scene_motion(teks_markdown, judul_topik, gaya, bahasa=bahasa)
    rotasi_panggung_tengah = ["stage_desk", "stage_phone", "stage_versus", "stage_diagram"]
    rotasi_aksi = ["pixel_wipe", "slide_push", "cross_fade"]
    cadangan_ikon_tengah = ["leaf", "flask", "gear", "chart", "brain", "globe", "book", "spark"]
    tahap_panggung = (
        {
            "stage_hook": "HOOK",
            "stage_desk": "CONCEPT",
            "stage_phone": "KEY POINTS",
            "stage_versus": "COMPARE",
            "stage_diagram": "FLOW",
            "stage_outro": "CTA",
        }
        if bahasa == "en"
        else {
            "stage_hook": "HOOK",
            "stage_desk": "KONSEP",
            "stage_phone": "POIN",
            "stage_versus": "PERBANDINGAN",
            "stage_diagram": "ALUR",
            "stage_outro": "CTA",
        }
    )

    hasil: list[dict] = []
    ikon_terpakai: set[str] = set()
    total = len(scenes_dasar)
    for idx, s in enumerate(scenes_dasar):
        if idx == 0:
            panggung = "stage_hook"
        elif idx == total - 1:
            panggung = "stage_outro"
        else:
            panggung = rotasi_panggung_tengah[(idx - 1) % len(rotasi_panggung_tengah)]

        chips = list(s.get("daftar_chip", []))[:3]
        if panggung == "stage_versus" and len(chips) < 2:
            chips = [chips[0] if chips else ("MAIN FACTOR" if bahasa == "en" else "FAKTOR UTAMA"), "KEY IMPACT" if bahasa == "en" else "DAMPAK LANGSUNG"]
        if panggung == "stage_diagram":
            while len(chips) < 3:
                cadangan = ["START", "CORE PROCESS", "RESULT"] if bahasa == "en" else ["TAHAP AWAL", "PROSES INTI", "HASIL AKHIR"]
                chips.append(cadangan[len(chips)])

        narasi_asli = s.get("narasi", "")
        if idx == 0:
            topik_b = _bersihkan_teks_slide(judul_topik) or ("this topic" if bahasa == "en" else "materi ini")
            narasi = (
                f"Hold on! Let us break down the core idea of {topik_b} clearly in just a few seconds."
                if bahasa == "en"
                else f"Stop sebentar! Biar paham {topik_b} dalam hitungan detik, yuk bedah intinya sekarang."
            )
        elif idx == total - 1:
            narasi = (
                "Now you have the big picture. Head to the Practice quiz tab to lock this concept in!"
                if bahasa == "en"
                else _ringkas_kalimat_reels(narasi_asli, maks_kata=19)
            )
        else:
            teks_isi = re.sub(
                r"^(Gambaran besarnya begini\.|Biar makin kebayang, pegang poin kuncinya ini\.|"
                r"Perhatikan juga bagian penting berikutnya\.|Sebelum ujian, kunci dulu istilah penting ini di ingatanmu\.)\s*",
                "",
                narasi_asli.strip(),
            )
            narasi = _ringkas_kalimat_reels(teks_isi, maks_kata=20)

        if panggung == "stage_outro":
            ikon = "trophy"
        elif panggung == "stage_hook":
            ikon = "bolt"
        else:
            kandidat_ikon = _pilih_ikon_pixel_dari_teks(f"{s.get('kata_kunci_utama', '')} {' '.join(chips)}")
            if kandidat_ikon in ikon_terpakai:
                kandidat_ikon = next(
                    (ik for ik in cadangan_ikon_tengah if ik not in ikon_terpakai),
                    kandidat_ikon,
                )
            ikon = kandidat_ikon
            ikon_terpakai.add(ikon)

        label_def = _potong_kata_rapi(s.get("label_atas", "KEY IDEA" if bahasa == "en" else "POIN MATERI"), maks_kar=18).upper()
        judul_def = _potong_kata_rapi(s.get("kata_kunci_utama", "CORE CONCEPT" if bahasa == "en" else "KONSEP INTI"), maks_kar=22).upper()
        if bahasa == "en" and panggung == "stage_outro":
            label_def = "SUMMARY"
            judul_def = "TEST IN QUIZ!"
            chips = ["GRASP CONCEPT", "PRACTICE QUIZ", "EXAM READY"]

        hasil.append(
            {
                "tahap": tahap_panggung[panggung],
                "panggung": panggung,
                "ikon_pixel": ikon,
                "visual_materi": _pilih_visual_materi_dari_teks(
                    f"{s.get('kata_kunci_utama', '')} {' '.join(chips)} {narasi}",
                    judul_topik,
                ),
                "aksi_visual": rotasi_aksi[idx % len(rotasi_aksi)],
                "durasi_detik": _estimasikan_durasi_beat_skrip(narasi, min_d=4.4, max_d=7.8),
                "label_atas": label_def,
                "kata_kunci_utama": judul_def,
                "daftar_chip": chips,
                "narasi": narasi,
                "pose": int(s.get("pose", idx % 4)) % 4,
            }
        )
    return hasil


def _validasi_skrip_video_instagram(teks_mentah: str, judul_topik: str = "") -> list[dict] | None:
    """Mem-parse dan memvalidasi JSON skrip video ala Instagram agar beragam dan bebas teks tumpuk."""
    teks = (teks_mentah or "").strip()
    if not teks:
        return None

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

    if isinstance(data, dict):
        daftar_raw = data.get("beats") or data.get("scenes") or data.get("skrip") or data.get("scene")
    elif isinstance(data, list):
        daftar_raw = data
    else:
        daftar_raw = None

    if not isinstance(daftar_raw, list) or len(daftar_raw) < 4:
        return None

    rotasi_tengah = ["stage_desk", "stage_phone", "stage_versus", "stage_diagram"]
    rotasi_aksi = list(AKSI_VISUAL_VALID)
    daftar_terpotong = daftar_raw[:6]
    total_idx = len(daftar_terpotong)
    hasil: list[dict] = []

    for idx, item in enumerate(daftar_terpotong):
        if not isinstance(item, dict):
            continue

        panggung_raw = str(item.get("panggung", "")).strip().lower()
        if idx == 0:
            panggung = "stage_hook"
        elif idx == total_idx - 1:
            panggung = "stage_outro"
        elif panggung_raw in {"stage_desk", "stage_phone", "stage_versus", "stage_diagram"}:
            panggung = panggung_raw
        else:
            panggung = rotasi_tengah[(idx - 1) % len(rotasi_tengah)]

        # Jamin tidak ada 2 beat bersebelahan memakai panggung yang sama
        if hasil and panggung == hasil[-1]["panggung"] and panggung not in {"stage_hook", "stage_outro"}:
            idx_cur = rotasi_tengah.index(panggung) if panggung in rotasi_tengah else 0
            panggung = rotasi_tengah[(idx_cur + 1) % len(rotasi_tengah)]

        label_atas = _potong_kata_rapi(
            _bersihkan_teks_slide(str(item.get("label_atas", "POIN MATERI"))), maks_kar=18
        ).upper() or "POIN MATERI"

        kata_utama = _potong_kata_rapi(
            _bersihkan_teks_slide(str(item.get("kata_kunci_utama", "KONSEP INTI"))), maks_kar=22
        ).upper() or "KONSEP INTI"

        chip_mentah = item.get("daftar_chip") or []
        if not isinstance(chip_mentah, list):
            chip_mentah = [str(chip_mentah)]
        chip_bersih: list[str] = []
        for ch in chip_mentah[:3]:
            teks_ch = _potong_kata_rapi(_bersihkan_teks_slide(str(ch)), maks_kar=24)
            if teks_ch:
                chip_bersih.append(teks_ch)
        if not chip_bersih:
            chip_bersih = [kata_utama.title()]

        if panggung == "stage_versus" and len(chip_bersih) < 2:
            chip_bersih.append("DAMPAK & MAKNA")
        if panggung == "stage_diagram":
            while len(chip_bersih) < 3:
                tahap_cad = ["AWAL PROSES", "PROSES INTI", "HASIL AKHIR"]
                chip_bersih.append(tahap_cad[len(chip_bersih)])

        narasi = _bersihkan_teks_voiceover(str(item.get("narasi", "")))
        if len(narasi.split()) < 4:
            narasi = f"Bagian pentingnya ada di {kata_utama.lower()}. " + ", ".join(chip_bersih) + "."

        try:
            durasi_detik = float(item.get("durasi_detik", _estimasikan_durasi_beat_skrip(narasi)))
        except (TypeError, ValueError):
            durasi_detik = _estimasikan_durasi_beat_skrip(narasi)
        durasi_detik = round(max(3.8, min(9.5, durasi_detik)), 1)

        ikon_raw = str(item.get("ikon_pixel", "")).strip().lower()
        ikon_pixel = (
            ikon_raw
            if ikon_raw in IKON_PIXEL_VALID
            else _pilih_ikon_pixel_dari_teks(f"{kata_utama} {' '.join(chip_bersih)} {narasi}")
        )
        visual_raw = str(item.get("visual_materi", "")).strip().lower()
        visual_materi = (
            visual_raw
            if visual_raw in VISUAL_MATERI_VALID
            else _pilih_visual_materi_dari_teks(f"{kata_utama} {' '.join(chip_bersih)} {narasi}", judul_topik)
        )

        aksi_raw = str(item.get("aksi_visual", "")).strip().lower()
        aksi_visual = aksi_raw if aksi_raw in AKSI_VISUAL_VALID else rotasi_aksi[idx % len(rotasi_aksi)]

        tahap_raw = str(item.get("tahap", "")).strip().upper()[:14] or (
            "HOOK" if idx == 0 else ("CTA" if idx == total_idx - 1 else "KONSEP")
        )
        try:
            pose = int(item.get("pose", idx % 4)) % 4
        except (TypeError, ValueError):
            pose = idx % 4

        hasil.append(
            {
                "tahap": tahap_raw,
                "panggung": panggung,
                "ikon_pixel": ikon_pixel,
                "visual_materi": visual_materi,
                "aksi_visual": aksi_visual,
                "durasi_detik": durasi_detik,
                "label_atas": label_atas,
                "kata_kunci_utama": kata_utama,
                "daftar_chip": chip_bersih,
                "narasi": narasi,
                "pose": pose,
            }
        )

    if len(hasil) < 4:
        return None
    hasil[0]["panggung"] = "stage_hook"
    hasil[-1]["panggung"] = "stage_outro"
    return hasil


def buat_skrip_video_instagram_ai(
    teks_markdown: str,
    judul_topik: str,
    gaya: str,
    api_key: str = "",
    provider_name: str = "",
    model_name: str = "",
    bahasa: str = "id",
) -> tuple[list[dict], bool]:
    """
    Menyusun skrip video edukasi pendek bergaya Instagram Reels terlebih dahulu (tersembunyi dari user)
    sebagai patokan penuh timeline, visual panggung beragam, transisi, dan narasi video Hi-Bit Pixel.
    """
    if api_key and provider_name and model_name and teks_markdown.strip():
        topik_bersih = _bersihkan_teks_slide(judul_topik) or ("Study Material" if bahasa == "en" else "Materi Belajar")
        bahasa_target = "English" if bahasa == "en" else "Bahasa Indonesia"
        prompt = f"""Kamu adalah Kreator Konten Edukasi Instagram Reels & Sutradara Animasi Hi-Bit Pixel.
Tugasmu menulis SKRIP VIDEO EXPLAINER PENDEK (5 sampai 6 beat) terlebih dahulu dalam bahasa **{bahasa_target}** sebelum video dianimasikan.
Skrip ini akan menjadi PATOKAN UTAMA durasi, pergantian panggung visual, ikon pixel, transisi, dan narasi lisan.

ATURAN WAJIB:
1. ANTI-HALUSINASI: Gunakan HANYA fakta dari ringkasan materi di bawah.
2. BAHASA OUTPUT: Seluruh teks layar ("tahap", "label_atas", "kata_kunci_utama", "daftar_chip") dan "narasi" WAJIB ditulis dalam **{bahasa_target}** yang jernih, alami, dan menarik.
3. GAYA SKRIP INSTAGRAM EDUKASI YANG JELAS & TIDAK MEMBOSANKAN:
   - Beat 1 ("stage_hook"): Hook pembuka 4-5 detik yang langsung bikin penasaran + sebut topik utama.
   - Beat 2..N-1 (WAJIB BERAGAM, DILARANG 2 beat bersebelahan memakai panggung yang sama!):
     * "stage_desk": Penjelasan konsep inti dengan gaya mentor di meja belajar.
     * "stage_phone": Poin-poin praktis bergaya kartu notifikasi Reels.
     * "stage_versus": Perbandingan 2 sisi, sebelum-sesudah, atau sebab-akibat (isi 2-3 chip jelas).
     * "stage_diagram": Alur proses 3 langkah berurutan dari awal sampai hasil (WAJIB isi 3 chip!).
   - Beat terakhir ("stage_outro"): Penutup berkesan ("LEVEL UP!") + ajakan latihan di tab Kuis.
4. DURASI & NARASI ("durasi_detik" & "narasi"):
   - Tulis "narasi" lisan berbahasa **{bahasa_target}** yang hidup dan jelas (12-22 kata per beat, tanpa simbol Markdown).
   - Tetapkan "durasi_detik" (angka desimal 4.0 sampai 8.5) sesuai waktu tayang ideal beat tersebut.
5. TEKS LAYAR SUPER RINGKAS (ANTI-TUMPUK):
   - "label_atas": maks 16 huruf HURUF BESAR.
   - "kata_kunci_utama": 2-3 kata HURUF BESAR (maks 20 huruf).
   - "daftar_chip": 2 sampai 3 kata kunci ringkas (maks 22 huruf per chip).
6. IKON & ILUSTRASI MATERI ("ikon_pixel" & "visual_materi"):
   - "ikon_pixel": pilih satu dari ["book","bolt","brain","leaf","flask","gear","globe","chart","trophy","spark"].
   - "visual_materi": pilih ilustrasi animasi yang BENAR-BENAR menggambarkan isi materi pada beat itu ("jantung", "paru_napas", "fotosintesis", "otak", "dna_sel", "atom_kimia", "tata_surya", "listrik_fisika", "komputer_ai", "ekonomi_grafik", "sejarah_peta", atau "buku_ilmu").
7. TRANSISI ("aksi_visual"): pilih bergantian dari ["pixel_wipe","slide_push","cross_fade"].
8. Kembalikan HANYA JSON valid tanpa teks tambahan.

Format JSON persis:
{{
  "beats": [
    {{
      "tahap": "HOOK",
      "panggung": "stage_hook",
      "ikon_pixel": "bolt",
      "visual_materi": "jantung",
      "aksi_visual": "pixel_wipe",
      "durasi_detik": 4.8,
      "label_atas": "HOOK",
      "kata_kunci_utama": "MAIN TOPIC",
      "daftar_chip": ["CORE IDEA", "KEY FLOW", "EXAM READY"],
      "narasi": "Spoken narration in target language...",
      "pose": 2
    }}
  ]
}}

TOPIK: {topik_bersih} (Gaya: {gaya})
RINGKASAN MATERI:
\"\"\"
{teks_markdown[:5000]}
\"\"\""""
        sukses, hasil_raw = panggil_ai(
            prompt=prompt,
            api_key=api_key,
            provider_name=provider_name,
            model_name=model_name,
            temperature=0.4,
            json_mode=True,
        )
        if sukses:
            beats_ai = _validasi_skrip_video_instagram(hasil_raw, topik_bersih)
            if beats_ai:
                return beats_ai, True

    return _susun_skrip_video_instagram_fallback(teks_markdown, judul_topik, gaya, bahasa=bahasa), False


def _gambar_kotak_pixel(
    draw,
    rect: tuple[int, int, int, int],
    fill: str,
    border: str,
    shadow: str | None = None,
    highlight: str | None = None,
    px: int = 4,
) -> None:
    """Menggambar kartu Hi-Bit Pixel Art dengan sudut bertingkat 1-langkah, bayangan blok, dan sorotan atas."""
    x1, y1, x2, y2 = int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3])
    if x2 - x1 <= px * 3 or y2 - y1 <= px * 3:
        draw.rectangle([x1, y1, x2, y2], fill=fill, outline=border, width=max(1, px // 2))
        return

    if shadow:
        sx1, sy1, sx2, sy2 = x1 + px + 2, y1 + px + 2, x2 + px + 2, y2 + px + 2
        draw.rectangle([sx1 + px, sy1, sx2 - px, sy2], fill=shadow)
        draw.rectangle([sx1, sy1 + px, sx2, sy2 - px], fill=shadow)

    # Border luar bertingkat piksel
    draw.rectangle([x1 + px, y1, x2 - px, y2], fill=border)
    draw.rectangle([x1, y1 + px, x2, y2 - px], fill=border)
    # Isi dalam
    draw.rectangle([x1 + px, y1 + px, x2 - px, y2 - px], fill=fill)
    if highlight:
        draw.rectangle([x1 + px * 2, y1 + px, x2 - px * 2, y1 + px + max(2, px // 2)], fill=highlight)


def _gambar_pil_pixel(
    draw,
    rect: tuple[int, int, int, int],
    fill: str,
    border: str | None = None,
    px: int = 3,
) -> None:
    """Menggambar badge/pil bergaya Hi-Bit Pixel."""
    x1, y1, x2, y2 = int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3])
    if border:
        draw.rectangle([x1 + px, y1, x2 - px, y2], fill=border)
        draw.rectangle([x1, y1 + px, x2, y2 - px], fill=border)
        draw.rectangle([x1 + px, y1 + px, x2 - px, y2 - px], fill=fill)
    else:
        draw.rectangle([x1 + px, y1, x2 - px, y2], fill=fill)
        draw.rectangle([x1, y1 + px, x2, y2 - px], fill=fill)


def _buat_sprite_hibit_mascot(
    pose: int = 0,
    mulut_terbuka: bool = False,
    berkedip: bool = False,
    syal_frame: int = 0,
    skala: int = 7,
):
    """
    Membuat maskot StudyBuddy AI bergaya Hi-Bit Pixel Art (22x22) dengan shading multi-nada
    (sorotan topi, kulit 2 nada, jaket kobalt, syal teal berkibar 2-frame, & outline gelap tajam).
    """
    palet = {
        "H": (30, 41, 59, 255),     # Topi navy
        "h": (51, 65, 85, 255),     # Sorotan topi
        "G": (245, 158, 11, 255),   # Rumbai emas
        "Y": (253, 224, 71, 255),   # Kilau emas
        "S": (254, 215, 170, 255),  # Kulit utama
        "s": (234, 179, 138, 255),  # Bayangan kulit
        "C": (251, 113, 133, 255),  # Pipi hangat
        "E": (15, 23, 42, 255),     # Mata hitam
        "W": (255, 255, 255, 255),  # Kilau mata / kerah
        "M": (180, 83, 60, 255),    # Mulut senyum
        "R": (239, 68, 68, 255),    # Mulut bicara
        "T": (13, 122, 117, 255),   # Syal teal utama
        "t": (45, 212, 191, 255),   # Sorotan syal teal
        "B": (46, 69, 200, 255),    # Jaket StudyBuddy kobalt
        "b": (69, 99, 235, 255),    # Sorotan jaket
        "d": (30, 46, 138, 255),    # Bayangan jaket
        "P": (30, 41, 59, 255),     # Celana
        "K": (248, 250, 252, 255),  # Sepatu putih-krisp
        "O": (239, 35, 60, 255),    # Aksen sepatu merah
    }

    if berkedip:
        mata_1 = ".....sSSSSSSSSSSs....."
        mata_2 = ".....sSEESSSSEESs....."
    else:
        mata_1 = ".....sSEWSSSSWEss....."
        mata_2 = ".....sCEESSSSEEcs.....".replace("c", "C")
        if pose == 2:
            mata_2 = ".....sCCSSSSSSCCs....."

    mulut = "......SSSMRRRMSS......" if mulut_terbuka else "......SSSSMMSSSS......"
    ekor_syal = "tT" if syal_frame % 2 == 0 else ".T"
    ekor_syal2 = "T." if syal_frame % 2 == 0 else "tT"

    if pose == 1:
        # Pose 1: Menunjuk kiri-atas ke arah papan materi
        grid = [
            ".......hhhhhhhh.......",
            "....HHHHHHhhHHHHHH....",
            "..HHHHHHHHHHHHHHHHHH..",
            "....G..HHHHHHHHH......",
            "....Y.SSSSSSSSSS......",
            mata_1,
            mata_2,
            mulut,
            f"...{ekor_syal}.ttttTTTTtt.....",
            f"..{ekor_syal2}..TTbBBBBBBbT....",
            ".SS...bBBBBYYBBBB.....",
            ".S...dbBBYYYYYYBBbSS..",
            "......dBBBBBBBBBBd....",
            "......dBBBBBBBBBBd....",
            ".......PPPPPPPPPP.....",
            ".......PPPP..PPPP.....",
            ".......PPPP..PPPP.....",
            ".......PPP....PPP.....",
            "......OOKK....KKOO....",
        ]
    elif pose == 2:
        # Pose 2: Melompat / melambai ceria
        grid = [
            ".......hhhhhhhh.......",
            "....HHHHHHhhHHHHHH....",
            "..HHHHHHHHHHHHHHHHHH..",
            "....G..HHHHHHHHH......",
            "....Y.SSSSSSSSSS......",
            mata_1,
            mata_2,
            mulut,
            f".SS{ekor_syal}ttttTTTTtt..SS..",
            f"..S{ekor_syal2}TTbBBBBBBbT.S...",
            ".....dbBBBYYBBBBb.....",
            "......dBBYYYYBBd......",
            "......dBBBBBBBBd......",
            "......dBBBBBBBBd......",
            ".......PPPPPPPP.......",
            ".......PPP..PPP.......",
            "......PPP....PPP......",
            ".....OOKK....KKOO.....",
            "......................",
        ]
    elif pose == 3:
        # Pose 3: Ide brilian / memegang kilau energi
        grid = [
            ".......hhhhhhhh....Y..",
            "....HHHHHHhhHHHHHHYGY.",
            "..HHHHHHHHHHHHHHHHHY..",
            "....G..HHHHHHHHH......",
            "....Y.SSSSSSSSSS..SS..",
            mata_1,
            mata_2,
            mulut,
            f"...{ekor_syal}.ttttTTTTtt.S...",
            f"..{ekor_syal2}..TTbBBBBBBbT....",
            ".....dbBBBYYBBBBb.....",
            "...SSdbBBYYYYYYBB.....",
            "......dBBBBBBBBd......",
            "......dBBBBBBBBd......",
            ".......PPPPPPPP.......",
            ".......PPP..PPP.......",
            ".......PPP..PPP.......",
            ".......PPP..PPP.......",
            "......OOKK..KKOO......",
        ]
    else:
        # Pose 0: Berdiri ramah
        grid = [
            ".......hhhhhhhh.......",
            "....HHHHHHhhHHHHHH....",
            "..HHHHHHHHHHHHHHHHHH..",
            "....G..HHHHHHHHH......",
            "....Y.SSSSSSSSSS......",
            mata_1,
            mata_2,
            mulut,
            f"...{ekor_syal}.ttttTTTTtt.....",
            f"..{ekor_syal2}..TTbBBBBBBbT....",
            ".....dbBBBYYBBBBb.....",
            "....SdbBBYYYYYYBBdS...",
            "....S.dBBBBBBBBBB.S...",
            "......dBBBBBBBBBB.....",
            ".......PPPPPPPP.......",
            ".......PPP..PPP.......",
            ".......PPP..PPP.......",
            ".......PPP..PPP.......",
            "......OOKK..KKOO......",
        ]

    baris_n = len(grid)
    kolom_n = 22
    spr = Image.new("RGBA", (kolom_n + 4, baris_n + 4), (0, 0, 0, 0))
    px = spr.load()
    terisi = set()
    for y, baris_raw in enumerate(grid):
        baris = baris_raw.ljust(kolom_n, ".")[:kolom_n]
        for x, ch in enumerate(baris):
            if ch in palet:
                px[x + 2, y + 2] = palet[ch]
                terisi.add((x + 2, y + 2))

    # Outline 1 piksel gelap krisp ala Hi-Bit Pixel Art
    outline_gelap = (15, 23, 42, 255)
    for x, y in list(terisi):
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nx, ny = x + dx, y + dy
            if (nx, ny) not in terisi:
                px[nx, ny] = outline_gelap

    return spr.resize((spr.width * skala, spr.height * skala), Image.Resampling.NEAREST)


def _buat_ikon_hibit_pixel(nama: str, skala: int = 5):
    """
    Membuat 10 ikon Hi-Bit Pixel 16x16 multi-nada dengan outline gelap tajam,
    disesuaikan otomatis oleh skrip video untuk topik belajar.
    """
    palet = {
        "W": (248, 250, 252, 255),
        "L": (203, 213, 225, 255),
        "B": (69, 99, 235, 255),
        "b": (46, 69, 200, 255),
        "C": (45, 212, 191, 255),
        "c": (13, 122, 117, 255),
        "Y": (253, 224, 71, 255),
        "y": (245, 158, 11, 255),
        "R": (239, 68, 68, 255),
        "r": (185, 28, 28, 255),
        "G": (74, 222, 128, 255),
        "g": (22, 163, 74, 255),
        "P": (244, 114, 182, 255),
        "p": (190, 24, 93, 255),
        "D": (51, 65, 85, 255),
    }

    ikon_grids = {
        "book": [
            "................",
            "..BBBBBBBBBB....",
            ".BWWWWWWWWWWB...",
            ".BWWWWWWWWWWb...",
            ".BWBBBBBBWWWb...",
            ".BWWWWWWWWWWb...",
            ".BWWCCCCCCWWb...",
            ".BWWWWWWWWWWb...",
            ".BWLLLLLLWWWb...",
            ".BWWWWWWWWWWb...",
            ".BWWWWWWWWWWb...",
            ".BBBBBBBBBBBb...",
            "..BYYYYYYYYb....",
            "...bbbbbbbb.....",
            "................",
            "................",
        ],
        "bolt": [
            "................",
            ".......YYYY.....",
            "......YYYY......",
            ".....YYYY.......",
            "....YYYYy.......",
            "...YYYYYYYy.....",
            "..YYYYYYYYYY....",
            "......YYYYy.....",
            ".....YYYYy......",
            "....YYYY........",
            "...YYYyy........",
            "..YYY...........",
            "..Yy............",
            ".Y..............",
            "................",
            "................",
        ],
        "brain": [
            "................",
            "...PPPP..PPPP...",
            "..PWWWWPPWWWWP..",
            ".PWPPPPPPPPPWWP.",
            ".PPPPPpPPpPPPPP.",
            ".PPpPPPPPPpPPPP.",
            ".PPPPpPPPPPPpPP.",
            ".pPPPPPpPPpPPPp.",
            "..pPPPpCCpPPPp..",
            "...ppPPCCPPpp...",
            ".....pCCCCp.....",
            "......cccc......",
            "................",
            "................",
            "................",
            "................",
        ],
        "leaf": [
            "................",
            "..........GGGG..",
            "........GGGGgG..",
            "......GGGGGGGG..",
            ".....GGGWWGGGg..",
            "....GGGWGGGGg...",
            "...GGGGGGGGGg...",
            "...GGGGCCGGGg...",
            "...GGGCCCGGg....",
            "....GGCCGGg.....",
            "....gCCCgg......",
            "...ggCcc........",
            "..gg............",
            ".g..............",
            "................",
            "................",
        ],
        "flask": [
            "................",
            ".....DDDDDD.....",
            "......LLLL......",
            "......LWWL......",
            "......LWWL......",
            ".....LWWWWL.....",
            "....LWWWWWWL....",
            "...LCCCCCCCCL...",
            "..LCCCWCCCCCCL..",
            ".LCCCCCCCCcCCCL.",
            ".LCCcCCCCCCCcCL.",
            ".LCCCCCCCCCCCCL.",
            "..LLLLLLLLLLLL..",
            "................",
            "................",
            "................",
        ],
        "gear": [
            "................",
            "......DDDD......",
            "...DD.DLLD.DD...",
            "..DLLDDDDDDLLD..",
            "..DLLLCCCCLLLD..",
            "...DLCCCCCCLD...",
            ".DDLCcDDDDcCLDD.",
            ".DLCCDDDDDDCCLD.",
            ".DLCCDDDDDDCCLD.",
            ".DDLCcDDDDcCLDD.",
            "...DLCCCCCCLD...",
            "..DLLLCCCCLLLD..",
            "..DLLDDDDDDLLD..",
            "...DD.DLLD.DD...",
            "......DDDD......",
            "................",
        ],
        "globe": [
            "................",
            ".....BBBBBB.....",
            "...BBCCBBBBBB...",
            "..BCCCCCBGGGGB..",
            ".BCCCCBBBBGGGGB.",
            ".BBBBBBBGGGGGBB.",
            ".BBCCBBBGGGGGBB.",
            ".BCCCCBBBBBBBBb.",
            ".BBCCBBBBGGGBbb.",
            "..BBBBBBGGGGbb..",
            "...BBBBBGGGbb...",
            ".....bbbbbb.....",
            "................",
            "................",
            "................",
            "................",
        ],
        "chart": [
            "................",
            ".DD.............",
            ".DD.........GG..",
            ".DD........GGG..",
            ".DD...BB...GGG..",
            ".DD...BB...GGG..",
            ".DD...BB.CCGGG..",
            ".DD.YYBB.CCGGG..",
            ".DD.YYBB.CCGGG..",
            ".DD.YYBB.CCGGG..",
            ".DD.YYBB.CCGGG..",
            ".DDDDDDDDDDDDDD.",
            "................",
            "................",
            "................",
            "................",
        ],
        "trophy": [
            "................",
            "..YYYYYYYYYYYY..",
            ".YYWWWWYYYYYYyY.",
            ".Y.YYYYYYYYYY.y.",
            ".Y.YYYYYYYYYy.y.",
            "..yYYYYYYYYYy...",
            "...yYYYYYYyy....",
            ".....yyyyyy.....",
            "......yyyy......",
            "......YYYY......",
            "....yyyyyyyy....",
            "...DDDDDDDDDD...",
            "................",
            "................",
            "................",
            "................",
        ],
        "spark": [
            "................",
            ".......YY.......",
            ".......YY.......",
            "......YYYY......",
            ".....YYWWYY.....",
            "..YYYYWWWWYYYY..",
            ".YYYYWWWWWWYYYY.",
            ".....YYWWYY.....",
            "......YYYY......",
            ".......YY...CC..",
            ".......YY..CCCC.",
            "............CC..",
            "................",
            "................",
            "................",
            "................",
        ],
    }

    grid = ikon_grids.get(nama, ikon_grids["book"])
    spr = Image.new("RGBA", (18, 18), (0, 0, 0, 0))
    px = spr.load()
    terisi = set()
    for y, baris in enumerate(grid[:16]):
        baris_rapi = baris.ljust(16, ".")[:16]
        for x, ch in enumerate(baris_rapi):
            if ch in palet:
                px[x + 1, y + 1] = palet[ch]
                terisi.add((x + 1, y + 1))

    outline = (15, 23, 42, 255)
    for x, y in list(terisi):
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nx, ny = x + dx, y + dy
            if (nx, ny) not in terisi:
                px[nx, ny] = outline

    return spr.resize((spr.width * skala, spr.height * skala), Image.Resampling.NEAREST)


def _buat_sprite_ilustrasi_pixel(nama: str, skala: int = 7):
    """
    Membuat sprite ilustrasi hero Hi-Bit Pixel Art (22x22) multi-nada yang disesuaikan
    langsung dengan topik materi (jantung, paru-paru, daun fotosintesis, otak, atom, dll).
    """
    palet = {
        "W": (248, 250, 252, 255),
        "L": (203, 213, 225, 255),
        "D": (71, 85, 105, 255),
        "N": (30, 41, 59, 255),
        "R": (239, 68, 68, 255),
        "r": (185, 28, 28, 255),
        "h": (252, 165, 165, 255),
        "P": (244, 114, 182, 255),
        "p": (219, 39, 119, 255),
        "q": (251, 207, 232, 255),
        "B": (59, 130, 246, 255),
        "b": (29, 78, 216, 255),
        "s": (147, 197, 253, 255),
        "C": (45, 212, 191, 255),
        "c": (13, 122, 117, 255),
        "G": (34, 197, 94, 255),
        "g": (21, 128, 61, 255),
        "l": (134, 239, 172, 255),
        "Y": (253, 224, 71, 255),
        "y": (245, 158, 11, 255),
        "O": (180, 83, 9, 255),
        "K": (254, 243, 199, 255),
    }

    grids = {
        "jantung": [
            "......r.r..r..........",
            "......RRR.RR..........",
            "..BB..RRR.RR..........",
            "..sB..RRRRRRR.........",
            "..bBBBBrrrrRRR........",
            "..bB..rRRRRRRRRR......",
            "....hhRRRRRRRRRRh.....",
            "...hWWWRRRRRRRRRRh....",
            "...hWWRRRRRRRRrRRr....",
            "...RRRRRRRRRRRRRrr....",
            "...RRRRRRBBBBBRRrr....",
            "...RRRRRRbRRRRRRrr....",
            "....RRRRRRRRRRRRr.....",
            "....RRRRbRRRRRRrr.....",
            ".....RRRRbRRRRrr......",
            "......RRRRRRRrr.......",
            ".......RRRRRrr........",
            "........RRRrr.........",
            ".........Rrr..........",
            "..........r...........",
        ],
        "paru_napas": [
            ".........LLLL.........",
            ".........NCCN.........",
            ".........LLLL.........",
            ".........NCCN.........",
            ".....ppppLCCLpppp.....",
            "...pqPPPPN..NPPPPpp...",
            "..pqPPPPPP..PPPPPPpp..",
            "..pPPPPPPp..pPPPPPPp..",
            ".pqPPPqPPp..pPPqPPPpp.",
            ".pPPPpCPp....pPCpPPPp.",
            ".pPPPCPp......pPCPPPp.",
            ".pPPPPPp......pPPPPPp.",
            ".pPPqPPp......pPPqPPp.",
            ".pPPPPpp......ppPPPPp.",
            ".ppPPPp........pPPPpp.",
            "..pppp..........pppp..",
            "......................",
            "......................",
            "......................",
            "......................",
        ],
        "fotosintesis": [
            ".............gggggg...",
            "..........gggGGGGGGg..",
            "........ggGGGllllGGGg.",
            "......ggGGGlWWWWllGGG.",
            ".....gGGGGlWWGGGGGGGG.",
            "....gGGGGlGGGGggGGGGG.",
            "...gGGGGlGGGGgGGgGGG..",
            "..gGGGGlGGGGgGGGGGGg..",
            "..gGGGlGGGGgGGGGGGg...",
            ".gGGGlGGGGgGGGGGGg....",
            ".gGGGgGGGgGGGGGGg.....",
            ".gGGgGGGGGGGGGGg......",
            "..ggGGGGGGGGGGg.......",
            "..g.gGGGGGGGGg........",
            ".g...ggggggg..........",
            "g.....................",
            "g.....................",
            "......................",
            "......................",
            "......................",
        ],
        "otak": [
            ".....pppppp..pppppp...",
            "...pqPPPPPPppPPPPPPp..",
            "..pqPPPqqPPPPPPqqPPpp.",
            ".pqPPqqPPPPppPPPPqqPPp",
            ".pPPPPpPPPPppPPPPpPPPp",
            ".pPPPpCCpPPppPPpCCpPPp",
            ".pPPPpPPpPPPPPPpPPpPPp",
            ".ppPPPPqqPPPPPPqqPPPpp",
            "..pPPPppppPPPPppppPPp.",
            "..ppPPPPpPPPPPPpPPPPp.",
            "...pppPPPpCCCCpPPPpp..",
            ".....ppppppCCpppppp...",
            "..........CCCC........",
            "...........cc.........",
            "......................",
            "......................",
            "......................",
            "......................",
            "......................",
            "......................",
        ],
        "atom_kimia": [
            ".......DDDDDDDD.......",
            "........LLLLLL........",
            "........LWWWWL........",
            "........LWWWWL........",
            ".......LWWWWWWL.......",
            "......LWWWWWWWWL......",
            ".....LWWWWWWWWWWL.....",
            "....LWWCCCCCCCCWWL....",
            "...LWWCCWWCCCCCCWWL...",
            "..LWWCCCCCCCCCcCCCWL..",
            ".LWWCCCCWCCCCCCcCCCWL.",
            ".LWCCCcCCCCCCCCcCCCWL.",
            ".LCCCCCCCCCCCCCCcCCCL.",
            "..LCCCCCCCCcCCCCCCcL..",
            "...LLLLLLLLLLLLLLLL...",
            "......................",
            "......................",
            "......................",
            "......................",
            "......................",
        ],
        "tata_surya": [
            "......BBBBBBBBBB......",
            "....BBssBBBBGGGGBB....",
            "...BsssBBBBGGGGGGGB...",
            "..BssBBWWWWGGGGGGGGB..",
            ".BBBBBWWWWWWGGGGGGgBB.",
            ".BBBBBBBBBBGGGGGGggGB.",
            ".BBBGGGGBBBBBBBBBBBBB.",
            ".BBGGGGGGGBBBBBWWWWBB.",
            ".BGGGGGGGGgBBBBWWWWWB.",
            ".BBGGGGGGgBBBBBBBBBBB.",
            "..BBBGGGgBBBBBBGGGBB..",
            "...BBBBBBBBBBBGGGGB...",
            "....BBBBbBBBBBBbbb....",
            "......bbbbbbbbbb......",
            "......................",
            "......................",
            "......................",
            "......................",
            "......................",
            "......................",
        ],
        "listrik_fisika": [
            "......YYYYYYYYYY......",
            "....YYWWWWWWWWWWYY....",
            "...YWWYYYYYYYYYYWWY...",
            "..YWWYYYYyyyyYYYYWWY..",
            "..YWWYYYyyyyyyYYYWWY..",
            "..YYYYYYyWWWWyYYYYYY..",
            "..YYYYYYyWWWWyYYYYYY..",
            "...YYYYYYyyyyYYYYYY...",
            "....YYYYYyWWyYYYYY....",
            ".....YYYYyWWyYYYY.....",
            "......YYYYyyYYYY......",
            ".......DDDDDDDD.......",
            ".......LLLLLLLL.......",
            ".......DDDDDDDD.......",
            ".......LLLLLLLL.......",
            "........DDDDDD........",
            "......................",
            "......................",
            "......................",
            "......................",
        ],
        "komputer_ai": [
            "....Y..Y..Y..Y..Y.....",
            "....Y..Y..Y..Y..Y.....",
            "..NNNNNNNNNNNNNNNNN...",
            "YYNDDDDDDDDDDDDDDDNYY.",
            "..NDNNNNNNNNNNNNNDN...",
            "YYNDNCCCCCCCCCCNNDNYY.",
            "..NDNCWWWWWWWWCCNDN...",
            "YYNDNCWBBBBBBWCCNDNYY.",
            "..NDNCWBYYYYBWCCNDN...",
            "YYNDNCWBBBBBBWCCNDNYY.",
            "..NDNCWWWWWWWWCCNDN...",
            "YYNDNCCCCCCCCCCNNDNYY.",
            "..NDNNNNNNNNNNNNNDN...",
            "YYNDDDDDDDDDDDDDDDNYY.",
            "..NNNNNNNNNNNNNNNNN...",
            "....Y..Y..Y..Y..Y.....",
            "....Y..Y..Y..Y..Y.....",
            "......................",
            "......................",
            "......................",
        ],
        "sejarah_peta": [
            "....KKKKKKKKKKKKKK....",
            "...KWWWWWWWWWWWWWWK...",
            "..KWWKKKKKKKKKKKKWWK..",
            "..KWWKOOOOOOOOOOOKWK..",
            "..KWWKKKKKKKKKKKKWWK..",
            "...KWKOOOKKrrKKKKWK...",
            "...KWKKKKKrrrrKKKWK...",
            "...KWKOOOOKrrKKKKWK...",
            "...KWKKKKKKKKKKKKWK...",
            "...KWKOOOOOOOKKKKWK...",
            "...KWKKKKKKKKKKKKWK...",
            "..KWWKKKKKKKKKKKKWWK..",
            "..KKKKKKKKKKKKKKKKKK..",
            "...yyyyyyyyyyyyyyyy...",
            "......................",
            "......................",
            "......................",
            "......................",
            "......................",
            "......................",
        ],
        "buku_ilmu": [
            "......................",
            ".BBBBBBBB....BBBBBBBB.",
            "BWWWWWWWWB..BWWWWWWWWB",
            "BWWLLLLWWB..BWWCCCCWWB",
            "BWWWWWWWWB..BWWWWWWWWB",
            "BWWBBBBWWB..BWWLLLLWWB",
            "BWWWWWWWWB..BWWWWWWWWB",
            "BWWLLLLWWB..BWWYYYYWWB",
            "BWWWWWWWWB..BWWWWWWWWB",
            "BWWWWWWWWB..BWWWWWWWWB",
            "BWWWWWWWWB..BWWWWWWWWB",
            ".bbbbbbbbBbbBbbbbbbbb.",
            "..LLLLLLLNNNNLLLLLLL..",
            "...bbbbbbNYYNbbbbbb...",
            "..........YY..........",
            "......................",
            "......................",
            "......................",
            "......................",
            "......................",
        ],
    }

    grid = grids.get(nama, grids["buku_ilmu"])
    spr = Image.new("RGBA", (24, 22), (0, 0, 0, 0))
    px = spr.load()
    terisi = set()
    for y, baris in enumerate(grid[:20]):
        baris_rapi = baris.ljust(22, ".")[:22]
        for x, ch in enumerate(baris_rapi):
            if ch in palet:
                px[x + 1, y + 1] = palet[ch]
                terisi.add((x + 1, y + 1))

    outline = (15, 23, 42, 255)
    for x, y in list(terisi):
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nx, ny = x + dx, y + dy
            if (nx, ny) not in terisi:
                px[nx, ny] = outline

    return spr.resize((spr.width * skala, spr.height * skala), Image.Resampling.NEAREST)


def _gambar_ilustrasi_materi_animasi(
    frame,
    draw,
    nama_visual: str,
    kotak: tuple[int, int, int, int],
    waktu_detik: float,
    progres_scene: float,
    sprite_ilustrasi: dict,
    gelap: bool = False,
) -> None:
    """
    Menggambar adegan ilustrasi Hi-Bit Pixel hidup dan teranimasi penuh sesuai topik materi
    di dalam area `kotak` (mis. jantung berdetak + aliran darah + gelombang EKG, daun + sinar surya + O2,
    heliks ganda DNA berputar, sinapsis otak menyala, elektron mengorbit, dsb.).
    """
    x1, y1, x2, y2 = kotak
    w = max(80, x2 - x1)
    h = max(80, y2 - y1)
    cx = (x1 + x2) // 2
    cy = (y1 + y2) // 2
    spr_base = sprite_ilustrasi.get(nama_visual) or sprite_ilustrasi.get("buku_ilmu")

    def _tempel_spr(img_spr, px_cx: int, px_cy: int, faktor: float = 1.0) -> None:
        if img_spr is None:
            return
        max_w = int(w * 0.62)
        max_h = int(h * 0.66)
        rasio_batas = min(1.0, max_w / float(max(1, img_spr.width)), max_h / float(max(1, img_spr.height)))
        f_final = max(0.35, rasio_batas * faktor)
        nw = max(16, int(img_spr.width * f_final))
        nh = max(16, int(img_spr.height * f_final))
        img_jadi = img_spr.resize((nw, nh), Image.Resampling.NEAREST) if abs(f_final - 1.0) > 0.02 else img_spr
        frame.paste(img_jadi, (px_cx - nw // 2, px_cy - nh // 2), img_jadi)

    if nama_visual == "jantung":
        # Detak lub-dub realistis + aliran sel darah merah/biru + monitor EKG hidup di bawah
        fase = (waktu_detik * 1.25) % 1.0
        if fase < 0.14:
            skala_detak = 1.13
        elif 0.22 <= fase < 0.34:
            skala_detak = 1.07
        else:
            skala_detak = 1.0

        # Jalur pembuluh darah piksel keluar/masuk jantung
        cy_j = cy - int(h * 0.10)
        draw.rectangle([x1 + 18, cy_j - 6, cx - 24, cy_j + 6], fill="#2563EB")
        draw.rectangle([cx + 24, cy_j - 12, x2 - 18, cy_j], fill="#DC2626")
        for i_p in range(4):
            t_p = ((waktu_detik * 0.85 + i_p * 0.25) % 1.0)
            bx_masuk = int(x1 + 22 + t_p * max(20, (cx - x1 - 54)))
            bx_keluar = int(cx + 32 + t_p * max(20, (x2 - cx - 54)))
            draw.rectangle([bx_masuk - 4, cy_j - 4, bx_masuk + 4, cy_j + 4], fill="#93C5FD")
            draw.rectangle([bx_keluar - 4, cy_j - 10, bx_keluar + 4, cy_j - 2], fill="#FCA5A5")

        _tempel_spr(spr_base, cx, cy_j, faktor=skala_detak)

        # Layar Monitor EKG piksel di bagian bawah kotak
        ekg_y1, ekg_y2 = y2 - 48, y2 - 8
        _gambar_kotak_pixel(draw, (x1 + 12, ekg_y1, x2 - 12, ekg_y2), "#07131E", "#2DD4BF", px=3)
        ekg_mid = (ekg_y1 + ekg_y2) // 2
        lebar_ekg = max(40, (x2 - 22) - (x1 + 22))
        titik_ekg: list[tuple[int, int]] = []
        for dx in range(0, lebar_ekg, 4):
            u = ((dx / float(lebar_ekg)) * 2.4 - waktu_detik * 1.1) % 1.0
            dy = 0
            if 0.30 <= u < 0.38:
                dy = -4
            elif 0.38 <= u < 0.43:
                dy = 5
            elif 0.43 <= u < 0.49:
                dy = -14
            elif 0.49 <= u < 0.55:
                dy = 9
            elif 0.62 <= u < 0.74:
                dy = -5
            titik_ekg.append((x1 + 20 + dx, ekg_mid + dy))
        if len(titik_ekg) >= 2:
            draw.line(titik_ekg, fill="#4ADE80", width=3)
        draw.rectangle([x2 - 34, ekg_y1 + 10, x2 - 24, ekg_y1 + 20], fill="#EF4444" if skala_detak > 1.02 else "#7F1D1D")

    elif nama_visual == "paru_napas":
        # Paru-paru mengembang-mengempis teratur + partikel O2 masuk melalui trakea
        napas = 0.94 + 0.14 * (0.5 + 0.5 * math.sin(waktu_detik * 2.6))
        _tempel_spr(spr_base, cx, cy + 6, faktor=napas)
        for i_o in range(5):
            t_o = (waktu_detik * 0.75 + i_o * 0.2) % 1.0
            ox = cx + int(math.sin(t_o * 6.0 + i_o) * 14) + (0 if t_o < 0.45 else (-26 if i_o % 2 == 0 else 26))
            oy = int(y1 + 14 + t_o * (h * 0.55))
            draw.rectangle([ox - 4, oy - 4, ox + 4, oy + 4], fill="#2DD4BF")
        _gambar_pil_pixel(draw, (x1 + 16, y2 - 38, x1 + 128, y2 - 12), "#102C2E", "#2DD4BF", px=2)
        _gambar_teks_tengah(draw, x1 + 72, y2 - 32, "O2 MASUK", 96, 12, 10, True, "#2DD4BF")

    elif nama_visual == "fotosintesis":
        # Matahari bersinar + berkas cahaya jatuh ke daun + gelembung O2 naik ke atas
        sx_sun, sy_sun = x1 + 48, y1 + 44
        denyut_s = int(4 * math.sin(waktu_detik * 4.0))
        draw.rectangle([sx_sun - 22 - denyut_s, sy_sun - 22 - denyut_s, sx_sun + 22 + denyut_s, sy_sun + 22 + denyut_s], fill="#F59E0B")
        draw.rectangle([sx_sun - 14, sy_sun - 14, sx_sun + 14, sy_sun + 14], fill="#FDE047")
        for i_r in range(4):
            tr = (waktu_detik * 0.9 + i_r * 0.25) % 1.0
            rx = int(sx_sun + 16 + tr * (cx - sx_sun + 10))
            ry = int(sy_sun + 14 + tr * (cy - sy_sun + 10))
            draw.rectangle([rx - 4, ry - 4, rx + 4, ry + 4], fill="#FDE047")
        _tempel_spr(spr_base, cx + 12, cy + 16, faktor=1.02)
        for i_b in range(5):
            tb = (waktu_detik * 0.65 + i_b * 0.21) % 1.0
            bx = cx + 32 + (i_b - 2) * 26
            by = int(cy + 10 - tb * (h * 0.52))
            draw.rectangle([bx - 5, by - 5, bx + 5, by + 5], fill="#2DD4BF", outline="#0F172A", width=1)

    elif nama_visual == "otak":
        # Otak dengan jalur saraf & percikan sinapsis menyala bolak-balik
        for i_w, dy in enumerate((-48, 0, 48)):
            draw.rectangle([x1 + 20, cy + dy - 2, x2 - 20, cy + dy + 2], fill="#334155" if gelap else "#CBD5E1")
            t_s = (waktu_detik * 1.1 + i_w * 0.33) % 1.0
            sx_k = int(cx - t_s * (w * 0.42))
            sx_r = int(cx + t_s * (w * 0.42))
            warna_s = "#2DD4BF" if i_w % 2 == 0 else "#FBBF24"
            draw.rectangle([sx_k - 5, cy + dy - 5, sx_k + 5, cy + dy + 5], fill=warna_s)
            draw.rectangle([sx_r - 5, cy + dy - 5, sx_r + 5, cy + dy + 5], fill=warna_s)
        _tempel_spr(spr_base, cx, cy, faktor=1.02 + 0.04 * math.sin(waktu_detik * 4.0))

    elif nama_visual == "dna_sel":
        # Heliks Ganda DNA Hi-Bit Pixel berputar secara prosedural
        amp_x = min(78, int(w * 0.26))
        langkah_n = 12
        y_atas = y1 + 26
        y_bawah = y2 - 26
        jarak_y = max(12, (y_bawah - y_atas) // max(1, langkah_n - 1))
        for i_d in range(langkah_n):
            yy = y_atas + i_d * jarak_y
            sudut = waktu_detik * 3.4 + i_d * 0.55
            dx = int(math.sin(sudut) * amp_x)
            x_a = cx - dx
            x_b = cx + dx
            # Anak tangga pasangan basa
            kiri, kanan = min(x_a, x_b), max(x_a, x_b)
            if kanan - kiri > 8:
                draw.rectangle([kiri, yy - 3, cx, yy + 3], fill="#FBBF24")
                draw.rectangle([cx, yy - 3, kanan, yy + 3], fill="#F472B6")
            # Dua untai heliks utama
            s_a = 9 if math.cos(sudut) >= 0 else 6
            s_b = 6 if math.cos(sudut) >= 0 else 9
            draw.rectangle([x_a - s_a, yy - s_a, x_a + s_a, yy + s_a], fill="#2DD4BF", outline="#0F172A", width=2)
            draw.rectangle([x_b - s_b, yy - s_b, x_b + s_b, yy + s_b], fill="#4563EB", outline="#0F172A", width=2)

    elif nama_visual == "atom_kimia":
        # Inti atom menyala + 3 elektron mengorbit + labu erlenmeyer mini di sudut
        r_x, r_y = min(115, int(w * 0.34)), min(64, int(h * 0.24))
        warna_orb = "#334155" if gelap else "#CBD5E1"
        draw.ellipse([cx - r_x, cy - r_y, cx + r_x, cy + r_y], outline=warna_orb, width=3)
        draw.ellipse([cx - r_y, cy - r_x // 2 - 20, cx + r_y, cy + r_x // 2 + 20], outline=warna_orb, width=3)
        # Inti proton-neutron
        draw.rectangle([cx - 16, cy - 16, cx + 16, cy + 16], fill="#EF4444", outline="#0F172A", width=2)
        draw.rectangle([cx - 4, cy - 14, cx + 14, cy + 4], fill="#FBBF24")
        # 3 Elektron mengorbit
        for i_e, (rx, ry, spd, warna_e) in enumerate(((r_x, r_y, 2.8, "#2DD4BF"), (r_y, r_x // 2 + 20, -3.4, "#FBBF24"), (r_x - 24, r_y - 16, 2.2, "#4563EB"))):
            ang = waktu_detik * spd + i_e * 2.1
            ex = cx + int(math.cos(ang) * rx)
            ey = cy + int(math.sin(ang) * ry)
            draw.rectangle([ex - 7, ey - 7, ex + 7, ey + 7], fill=warna_e, outline="#0F172A", width=2)
        if spr_base is not None:
            _tempel_spr(spr_base, x2 - 58, y2 - 58, faktor=0.52)

    elif nama_visual == "tata_surya":
        # Orbit planet dengan Bumi berotasi & Bulan mengorbit
        for bx, by in ((x1 + 32, y1 + 28), (x2 - 36, y1 + 42), (x1 + 42, y2 - 36)):
            _gambar_bintang_pixel(draw, bx, by, waktu_detik * 3.0 + bx, "#FDE047", 5)
        r_orb = min(110, int(min(w, h) * 0.38))
        draw.ellipse([cx - r_orb, cy - int(r_orb * 0.65), cx + r_orb, cy + int(r_orb * 0.65)], outline="#334155" if gelap else "#CBD5E1", width=3)
        _tempel_spr(spr_base, cx, cy, faktor=0.95)
        ang_m = waktu_detik * 2.2
        mx = cx + int(math.cos(ang_m) * r_orb)
        my = cy + int(math.sin(ang_m) * (r_orb * 0.65))
        draw.rectangle([mx - 10, my - 10, mx + 10, my + 10], fill="#E2E8F0", outline="#0F172A", width=2)

    elif nama_visual == "listrik_fisika":
        # Rangkaian listrik piksel + muatan mengalir + bohlam menyala
        pad = 24
        draw.rectangle([x1 + pad, cy, x2 - pad, y2 - pad], outline="#F59E0B", width=4)
        for i_c in range(6):
            t_c = (waktu_detik * 0.9 + i_c / 6.0) % 1.0
            cx_dot = int(x1 + pad + t_c * (w - 2 * pad))
            draw.rectangle([cx_dot - 4, y2 - pad - 4, cx_dot + 4, y2 - pad + 4], fill="#FDE047")
        _tempel_spr(spr_base, cx, cy - 16, faktor=1.0 + 0.05 * math.sin(waktu_detik * 6.0))
        _gambar_bintang_pixel(draw, cx - 84, cy - 36, waktu_detik * 5.0, "#FDE047", 7)
        _gambar_bintang_pixel(draw, cx + 84, cy - 36, waktu_detik * 5.0 + 1.5, "#2DD4BF", 7)

    elif nama_visual == "komputer_ai":
        # Chip AI dengan paket data bercahaya meluncur di jalur bus
        for dx_d, dy_d in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            lx = cx + dx_d * int(w * 0.36)
            ly = cy + dy_d * int(h * 0.34)
            draw.line([(cx, cy), (lx, ly)], fill="#2DD4BF", width=4)
            t_d = (waktu_detik * 1.4) % 1.0
            px_d = int(cx + dx_d * t_d * (w * 0.34))
            py_d = int(cy + dy_d * t_d * (h * 0.32))
            draw.rectangle([px_d - 5, py_d - 5, px_d + 5, py_d + 5], fill="#FBBF24")
            draw.rectangle([lx - 8, ly - 8, lx + 8, ly + 8], fill="#4563EB", outline="#0F172A", width=2)
        _tempel_spr(spr_base, cx, cy, faktor=0.96)

    elif nama_visual == "ekonomi_grafik":
        # Grafik batang piksel naik bertahap + garis tren emas + koin berkilau
        base_y = y2 - 34
        draw.rectangle([x1 + 26, base_y, x2 - 26, base_y + 4], fill="#64748B")
        tinggi_bar = [0.32, 0.48, 0.62, 0.78, 0.94]
        warna_bar = ["#4563EB", "#2DD4BF", "#4563EB", "#2DD4BF", "#FBBF24"]
        lebar_slot = max(24, (w - 84) // len(tinggi_bar))
        titik_tren: list[tuple[int, int]] = []
        for idx_b, rasio_h in enumerate(tinggi_bar):
            muncul_b = _ease_out_cubic(min(1.0, max(0.08, (progres_scene - idx_b * 0.08) / 0.30)))
            bh = int((h - 86) * rasio_h * muncul_b)
            bx1 = x1 + 42 + idx_b * lebar_slot
            bx2 = bx1 + max(16, lebar_slot - 14)
            _gambar_kotak_pixel(draw, (bx1, base_y - bh, bx2, base_y), warna_bar[idx_b], "#0F172A", px=3)
            titik_tren.append(((bx1 + bx2) // 2, base_y - bh - 12))
        if len(titik_tren) >= 2:
            draw.line(titik_tren, fill="#EF4444", width=4)
        _gambar_bintang_pixel(draw, titik_tren[-1][0], titik_tren[-1][1] - 12, waktu_detik * 4.0, "#FBBF24", 7)

    elif nama_visual == "sejarah_peta":
        # Gulungan sejarah + garis waktu 3 tonggak menyala berurutan
        _tempel_spr(spr_base, cx, cy - 22, faktor=0.92)
        yt = y2 - 34
        draw.rectangle([x1 + 36, yt - 2, x2 - 36, yt + 2], fill="#D97706")
        for idx_t in range(3):
            tx = x1 + 64 + idx_t * ((w - 128) // 2)
            aktif = progres_scene >= (0.12 + idx_t * 0.20)
            draw.rectangle([tx - 10, yt - 10, tx + 10, yt + 10], fill="#FBBF24" if aktif else "#64748B", outline="#0F172A", width=2)

    else:
        # buku_ilmu: Buku terbuka melayang + partikel bintang ide naik ke atas
        oy = int(5 * math.sin(waktu_detik * 3.0))
        _tempel_spr(spr_base, cx, cy + oy + 8, faktor=1.0)
        for idx_s in range(4):
            ts = (waktu_detik * 0.6 + idx_s * 0.25) % 1.0
            sx_p = cx + (idx_s - 1.5) * 38
            sy_p = int(cy - 18 - ts * (h * 0.34))
            _gambar_bintang_pixel(draw, int(sx_p), sy_p, waktu_detik * 3.0 + idx_s, "#FBBF24" if idx_s % 2 == 0 else "#2DD4BF", 6)


def _buat_latar_panggung_hibit(panggung: str, lebar: int = 960, tinggi: int = 540):
    """
    Membuat 6 latar panggung Hi-Bit Pixel Art yang benar-benar berbeda per scene
    (di-cache sekali per scene agar 30 FPS ringan dan anti-monoton).
    """
    if panggung == "stage_hook":
        kanvas = Image.new("RGB", (lebar, tinggi), "#0B1120")
        draw = ImageDraw.Draw(kanvas)
        pita_langit = [(0, 140, "#0B1120"), (140, 270, "#131D31"), (270, 390, "#19294A"), (390, 540, "#1E3A5F")]
        for y1, y2, warna in pita_langit:
            draw.rectangle([0, y1, lebar, y2], fill=warna)
        # Pita dithering pixel horizontal
        for x in range(0, lebar, 12):
            draw.rectangle([x, 266, x + 6, 272], fill="#19294A")
            draw.rectangle([x + 6, 386, x + 12, 392], fill="#1E3A5F")
        # Siluet kota / bukit pixel di horizon bawah
        tinggi_gedung = [74, 48, 92, 60, 108, 52, 84, 68, 96, 56, 80, 62, 104, 54, 86, 66]
        lebar_gedung = lebar // len(tinggi_gedung)
        for i_g, h_g in enumerate(tinggi_gedung):
            gx1 = i_g * lebar_gedung
            gx2 = gx1 + lebar_gedung
            gy1 = 478 - h_g
            draw.rectangle([gx1, gy1, gx2, 478], fill="#0F172A")
            if h_g > 65:
                draw.rectangle([gx1 + 12, gy1 + 14, gx1 + 18, gy1 + 20], fill="#FDE047")
                draw.rectangle([gx1 + 28, gy1 + 26, gx1 + 34, gy1 + 32], fill="#2DD4BF")
        draw.rectangle([0, 478, lebar, tinggi], fill="#080D1A")
        return kanvas

    if panggung == "stage_desk":
        kanvas = Image.new("RGB", (lebar, tinggi), "#FBF6EC")
        draw = ImageDraw.Draw(kanvas)
        for y in range(20, 420, 28):
            for x in range(20, lebar, 28):
                draw.rectangle([x, y, x + 3, y + 3], fill="#EBDFC8")
        # Jendela piksel di pojok kanan atas
        _gambar_kotak_pixel(draw, (654, 70, 910, 232), "#BAE6FD", "#78350F", shadow="#E7DCC9", px=4)
        draw.rectangle([670, 182, 894, 224], fill="#7DD3FC")
        # Awan pixel di jendela
        draw.rectangle([700, 104, 756, 120], fill="#FFFFFF")
        draw.rectangle([714, 94, 744, 106], fill="#FFFFFF")
        draw.rectangle([808, 128, 866, 144], fill="#FFFFFF")
        draw.rectangle([778, 74, 784, 228], fill="#78350F")
        draw.rectangle([658, 146, 906, 152], fill="#78350F")
        # Meja belajar kayu piksel di bawah
        draw.rectangle([0, 422, lebar, 430], fill="#78350F")
        draw.rectangle([0, 430, lebar, 444], fill="#D97706")
        draw.rectangle([0, 444, lebar, 480], fill="#92400E")
        draw.rectangle([0, 480, lebar, tinggi], fill="#F1E7D5")
        # Cangkir piksel hangat di atas meja (bebas bentrok dengan maskot & kartu)
        _gambar_kotak_pixel(draw, (524, 396, 558, 424), "#FFFFFF", "#1E293B", px=3)
        draw.rectangle([530, 402, 552, 412], fill="#92400E")
        return kanvas

    if panggung == "stage_phone":
        kanvas = Image.new("RGB", (lebar, tinggi), "#F1F5F9")
        draw = ImageDraw.Draw(kanvas)
        for y in range(18, tinggi, 24):
            for x in range(18, lebar, 24):
                draw.rectangle([x, y, x + 3, y + 3], fill="#CBD5E1")
        # Blok aksen geometris piksel di sisi kanan
        draw.rectangle([500, 56, 960, 120], fill="#E0E7FF")
        draw.rectangle([580, 120, 960, 220], fill="#ECFDF5")
        draw.rectangle([660, 420, 960, 482], fill="#FEF3C7")
        return kanvas

    if panggung == "stage_versus":
        kanvas = Image.new("RGB", (lebar, tinggi), "#F8FAFC")
        draw = ImageDraw.Draw(kanvas)
        # Sisi kiri slate-biru, sisi kanan mint-teal
        draw.rectangle([0, 0, lebar // 2, tinggi], fill="#F8FAFC")
        draw.rectangle([lebar // 2, 0, lebar, tinggi], fill="#ECFDF5")
        for y in range(20, tinggi, 24):
            for x in range(20, lebar // 2 - 12, 24):
                draw.rectangle([x, y, x + 3, y + 3], fill="#DBEAFE")
            for x in range(lebar // 2 + 16, lebar, 24):
                draw.rectangle([x, y, x + 3, y + 3], fill="#A7F3D0")
        # Garis pemisah piksel tengah
        draw.rectangle([lebar // 2 - 3, 56, lebar // 2 + 3, 476], fill="#1E293B")
        return kanvas

    if panggung == "stage_diagram":
        kanvas = Image.new("RGB", (lebar, tinggi), "#0B1120")
        draw = ImageDraw.Draw(kanvas)
        # Blueprint pixel grid
        for x in range(24, lebar, 32):
            draw.line([(x, 0), (x, tinggi)], fill="#162238", width=1)
        for y in range(24, tinggi, 32):
            draw.line([(0, y), (lebar, y)], fill="#162238", width=1)
        # Siku blueprint menyala di sudut area
        for sx, sy, dx, dy in ((28, 60, 1, 1), (lebar - 28, 60, -1, 1), (28, 476, 1, -1), (lebar - 28, 476, -1, -1)):
            draw.rectangle([min(sx, sx + dx * 22), sy, max(sx, sx + dx * 22), sy + dy * 4 if dy > 0 else sy], fill="#2DD4BF")
            draw.rectangle([sx, min(sy, sy + dy * 22), sx + dx * 4 if dx > 0 else sx, max(sy, sy + dy * 22)], fill="#2DD4BF")
        return kanvas

    # stage_outro: Senja kemenangan piksel RPG + lantai emas
    kanvas = Image.new("RGB", (lebar, tinggi), "#131D31")
    draw = ImageDraw.Draw(kanvas)
    for y1, y2, warna in ((0, 160, "#131D31"), (160, 290, "#1E2F52"), (290, 390, "#312E81"), (390, 446, "#92400E"), (446, 540, "#0F172A")):
        draw.rectangle([0, y1, lebar, y2], fill=warna)
    for x in range(0, lebar, 16):
        draw.rectangle([x, 386, x + 8, 394], fill="#F59E0B")
    return kanvas


def _gambar_teks_tengah(
    draw,
    cx: int,
    y: int,
    teks: str,
    lebar_maks: int,
    ukuran_awal: int,
    ukuran_min: int,
    tebal: bool,
    warna: str,
) -> int:
    """Menggambar satu baris teks rata tengah tepat pada cx tanpa terpotong."""
    teks_bersih = _potong_kata_rapi(teks, maks_kar=48)
    for ukuran in range(ukuran_awal, ukuran_min - 1, -2):
        font = _muat_font_slide(ukuran, tebal=tebal)
        bbox = draw.textbbox((0, 0), teks_bersih, font=font)
        w = bbox[2] - bbox[0]
        if w <= lebar_maks:
            draw.text((cx - w // 2, y), teks_bersih, fill=warna, font=font)
            return bbox[3]

    font_min = _muat_font_slide(ukuran_min, tebal=tebal)
    kata_list = teks_bersih.split()
    while len(kata_list) > 1:
        kata_list.pop()
        kandidat = " ".join(kata_list)
        bbox = draw.textbbox((0, 0), kandidat, font=font_min)
        w = bbox[2] - bbox[0]
        if w <= lebar_maks:
            draw.text((cx - w // 2, y), kandidat, fill=warna, font=font_min)
            return bbox[3]
    bbox = draw.textbbox((0, 0), teks_bersih[:14], font=font_min)
    draw.text((cx - (bbox[2] - bbox[0]) // 2, y), teks_bersih[:14], fill=warna, font=font_min)
    return int(ukuran_min * 1.2)


def _gambar_teks_pas_kotak(
    draw,
    posisi: tuple[int, int],
    teks: str,
    lebar_maks: int,
    ukuran_awal: int,
    ukuran_min: int,
    tebal: bool,
    warna: str,
) -> int:
    """Menggambar satu baris teks dengan auto-fit ukuran font agar rapi tanpa keluar kotak."""
    teks_bersih = _potong_kata_rapi(teks, maks_kar=48)
    for ukuran in range(ukuran_awal, ukuran_min - 1, -2):
        font = _muat_font_slide(ukuran, tebal=tebal)
        bbox = draw.textbbox((0, 0), teks_bersih, font=font)
        if (bbox[2] - bbox[0]) <= lebar_maks:
            draw.text(posisi, teks_bersih, fill=warna, font=font)
            return bbox[3]

    font_min = _muat_font_slide(ukuran_min, tebal=tebal)
    kata_list = teks_bersih.split()
    while len(kata_list) > 1:
        kata_list.pop()
        kandidat = " ".join(kata_list)
        bbox = draw.textbbox((0, 0), kandidat, font=font_min)
        if (bbox[2] - bbox[0]) <= lebar_maks:
            draw.text(posisi, kandidat, fill=warna, font=font_min)
            return bbox[3]

    potong = teks_bersih
    while len(potong) > 3:
        bbox = draw.textbbox((0, 0), potong, font=font_min)
        if (bbox[2] - bbox[0]) <= lebar_maks:
            draw.text(posisi, potong, fill=warna, font=font_min)
            return bbox[3]
        potong = potong[:-1]
    draw.text(posisi, teks_bersih[:4], fill=warna, font=font_min)
    return int(ukuran_min * 1.2)


def _gambar_teks_bungkus_kotak(
    draw,
    posisi: tuple[int, int],
    teks: str,
    lebar_maks: int,
    ukuran_awal: int,
    ukuran_min: int,
    tebal: bool,
    warna: str,
    maks_baris: int = 2,
) -> int:
    """Menggambar teks kata kunci maksimal 2-3 baris rapi di dalam kartu sempit."""
    teks_bersih = _potong_kata_rapi(teks, maks_kar=48)
    kata = teks_bersih.split()
    for ukuran in range(ukuran_awal, ukuran_min - 1, -2):
        font = _muat_font_slide(ukuran, tebal=tebal)
        baris_list: list[str] = []
        baris_aktif = ""
        for k in kata:
            kandidat = f"{baris_aktif} {k}".strip()
            bbox = draw.textbbox((0, 0), kandidat, font=font)
            if (bbox[2] - bbox[0]) <= lebar_maks:
                baris_aktif = kandidat
            else:
                if baris_aktif:
                    baris_list.append(baris_aktif)
                baris_aktif = k
        if baris_aktif:
            baris_list.append(baris_aktif)

        if len(baris_list) <= maks_baris:
            semua_muat = all(
                (draw.textbbox((0, 0), b, font=font)[2] - draw.textbbox((0, 0), b, font=font)[0]) <= lebar_maks
                for b in baris_list
            )
            if semua_muat:
                y_cur = posisi[1]
                tinggi_baris = int(ukuran * 1.32)
                for b in baris_list:
                    draw.text((posisi[0], y_cur), b, fill=warna, font=font)
                    y_cur += tinggi_baris
                return y_cur - posisi[1]

    return _gambar_teks_pas_kotak(draw, posisi, teks_bersih, lebar_maks, ukuran_min, max(12, ukuran_min - 4), tebal, warna)


def _ease_out_cubic(t: float) -> float:
    """Kurva easing halus agar elemen UI masuk cepat lalu melambat mulus."""
    t_clamp = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t_clamp) ** 3


def _ease_out_back(t: float) -> float:
    """Kurva spring overshoot halus agar elemen terasa hidup tanpa berlebihan."""
    t_clamp = max(0.0, min(1.0, t))
    c1 = 1.25
    c3 = c1 + 1.0
    return 1.0 + c3 * ((t_clamp - 1.0) ** 3) + c1 * ((t_clamp - 1.0) ** 2)


def _gambar_panah_kanan(draw, cx: int, cy: int, ukuran: int, warna: str) -> None:
    """Menggambar chevron '>' geometris mulus agar tidak bergantung pada glif Unicode."""
    draw.line(
        [(cx - ukuran // 2, cy - ukuran), (cx + ukuran // 2, cy), (cx - ukuran // 2, cy + ukuran)],
        fill=warna,
        width=4,
    )


def _gambar_equalizer_pixel(draw, x1: int, y1: int, waktu_detik: float, gelap: bool = False) -> None:
    """Menggambar pill visualizer suara bergaya Hi-Bit Pixel Art."""
    lebar_eq = 148
    tinggi_eq = 34
    isi = "#131D31" if gelap else "#FFFFFF"
    tepi = "#2DD4BF" if gelap else "#CBD5E1"
    _gambar_pil_pixel(draw, (x1, y1, x1 + lebar_eq, y1 + tinggi_eq), isi, tepi, px=3)
    draw.rectangle([x1 + 12, y1 + 12, x1 + 22, y1 + 22], fill="#EF4444")
    mid_y = y1 + tinggi_eq // 2
    for idx_bar in range(7):
        bx = x1 + 36 + idx_bar * 14
        amp = abs(math.sin(waktu_detik * (6.4 + idx_bar * 0.7) + idx_bar * 0.9))
        sh = 3 + int(amp * 9)
        w_bar = "#2DD4BF" if idx_bar % 2 == 0 else "#FBBF24"
        draw.rectangle([bx, mid_y - sh, bx + 6, mid_y + sh], fill=w_bar)


def _gambar_bintang_pixel(draw, cx: int, cy: int, fase: float, warna: str, ukuran: int = 6) -> None:
    """Menggambar kilau bintang '+' piksel yang berkedip."""
    if math.sin(fase) > 0.15:
        draw.rectangle([cx - ukuran, cy - 2, cx + ukuran, cy + 2], fill=warna)
        draw.rectangle([cx - 2, cy - ukuran, cx + 2, cy + ukuran], fill=warna)
    else:
        draw.rectangle([cx - 2, cy - 2, cx + 2, cy + 2], fill=warna)


def _terapkan_transisi_hibit(frame_lalu, frame_baru, aksi_visual: str, t: float):
    """Menerapkan transisi skrip (pixel_wipe / slide_push / cross_fade) antar beat video."""
    eased = _ease_out_cubic(max(0.0, min(1.0, t)))
    lebar, tinggi = frame_baru.size

    if aksi_visual == "pixel_wipe":
        hasil = frame_lalu.copy()
        blok = 24
        batas_x = int(lebar * eased)
        kolom_penuh = (batas_x // blok) * blok
        if kolom_penuh > 0:
            potongan = frame_baru.crop((0, 0, kolom_penuh, tinggi))
            hasil.paste(potongan, (0, 0))
        draw = ImageDraw.Draw(hasil)
        # Efek blok piksel bertangga di tepi sapuan agar terasa Hi-Bit
        for y in range(0, tinggi, blok):
            geser = blok if ((y // blok) % 2 == 0) else 0
            bx = min(lebar - blok, max(0, kolom_penuh + geser))
            if bx > 0 and bx + blok <= lebar:
                kotak_baru = frame_baru.crop((bx, y, bx + blok, min(tinggi, y + blok)))
                hasil.paste(kotak_baru, (bx, y))
                draw.rectangle([bx, y, bx + 4, min(tinggi, y + blok)], fill="#2DD4BF")
        return hasil

    if aksi_visual == "slide_push":
        geser = int(lebar * eased)
        hasil = Image.new("RGB", (lebar, tinggi))
        if geser < lebar:
            hasil.paste(frame_lalu, (-geser, 0))
        hasil.paste(frame_baru, (lebar - geser, 0))
        return hasil

    return Image.blend(frame_lalu, frame_baru, eased)


def _render_frame_motion(
    latar_dasar,
    logo_light,
    logo_dark,
    sprites_pixel: dict,
    ikon_cache: dict,
    scene: dict,
    indeks_scene: int,
    total_scene: int,
    progres_scene: float,
    progres_total: float,
    waktu_detik: float,
    sprite_ilustrasi: dict | None = None,
):
    """
    Merender 1 frame video Hi-Bit Pixel 960x540 30 FPS dengan ilustrasi visual topik yang hidup
    sesuai materi (jantung, fotosintesis, paru, DNA, otak, atom, dll.), 6 panggung berbeda, & HUD adaptif.
    """
    frame = latar_dasar.copy()
    draw = ImageDraw.Draw(frame)
    lebar, tinggi = frame.size
    sprite_ilustrasi = sprite_ilustrasi or {}

    panggung = scene.get("panggung", "stage_desk")
    gelap = panggung in {"stage_hook", "stage_diagram", "stage_outro"}

    kobalt = "#2E45C8"
    kobalt_terang = "#4563EB"
    teal = "#0D7A75"
    teal_cerah = "#2DD4BF"
    merah = "#EF4444"
    emas = "#FBBF24"
    tinta_gelap = "#132238"
    tinta_abu = "#4B5E77"
    tinta_putih = "#F8FAFC"

    # 1. Top HUD Bar (logo adaptif & counter scene piksel)
    logo_pakai = logo_dark if (gelap and logo_dark is not None) else logo_light
    if logo_pakai is not None:
        frame.paste(logo_pakai, (36, 15), logo_pakai)
    else:
        _gambar_teks_pas_kotak(draw, (36, 20), "StudyBuddy AI", 180, 20, 16, True, tinta_putih if gelap else tinta_gelap)

    tahap_teks = str(scene.get("tahap", "MATERI"))[:12].upper()
    teks_counter = f"{indeks_scene + 1:02d}/{total_scene:02d}"
    _gambar_pil_pixel(
        draw,
        (lebar - 224, 16, lebar - 104, 46),
        "#1E293B" if gelap else "#E0E7FF",
        teal_cerah if gelap else kobalt,
        px=3,
    )
    _gambar_teks_tengah(
        draw,
        lebar - 164,
        22,
        tahap_teks,
        104,
        12,
        10,
        True,
        teal_cerah if gelap else kobalt,
    )
    _gambar_pil_pixel(
        draw,
        (lebar - 98, 16, lebar - 36, 46),
        kobalt_terang if gelap else "#FFFFFF",
        "#F8FAFC" if gelap else tinta_gelap,
        px=3,
    )
    _gambar_teks_tengah(
        draw,
        lebar - 67,
        22,
        teks_counter,
        52,
        13,
        10,
        True,
        "#FFFFFF" if gelap else tinta_gelap,
    )

    # Pilih sprite maskot, ikon, & visual materi sesuai beat
    pose_dasar = int(scene.get("pose", 0)) % 4
    pose_aktif = pose_dasar if int(waktu_detik * 2.2) % 3 != 0 else 0
    mulut_terbuka = (int(waktu_detik * 8.0) % 3 == 1) and (0.04 < progres_scene < 0.96)
    berkedip = (waktu_detik % 3.1) > 2.95
    syal_frame = int(waktu_detik * 4.5) % 2
    sprite_full = sprites_pixel.get((pose_aktif, mulut_terbuka, berkedip, syal_frame)) or sprites_pixel[(0, False, False, 0)]

    ikon_nama = scene.get("ikon_pixel", "book")
    ikon_sprite = ikon_cache.get(ikon_nama) or ikon_cache.get("book")
    visual_materi = scene.get("visual_materi") or _pilih_visual_materi_dari_teks(
        f"{scene.get('kata_kunci_utama', '')} {' '.join(scene.get('daftar_chip', []))} {scene.get('narasi', '')}"
    )

    masuk = _ease_out_back(min(1.0, progres_scene / 0.22))
    geser_y = int((1.0 - masuk) * 24)
    gelombang = math.sin(waktu_detik * 4.4)
    lompat_y = int(6 * gelombang)
    daftar_chip = scene.get("daftar_chip", [])[:3]

    # 2. Enam Panggung Visual dengan Ilustrasi Materi Hidup Sebagai Pusat Perhatian
    if panggung == "stage_hook":
        # PANGGUNG 1: Viewport Ilustrasi Topik Hidup (KIRI) + Headline Hook & Pil (KANAN)
        for idx_b, (bx, by, warna_b) in enumerate(((118, 66, emas), (432, 62, teal_cerah), (866, 86, emas))):
            _gambar_bintang_pixel(draw, bx, by, waktu_detik * 3.0 + idx_b * 1.1, warna_b, ukuran=5)
        awan_x = (80 + int(waktu_detik * 14)) % (lebar + 120) - 100
        draw.rectangle([awan_x, 126, awan_x + 88, 146], fill="#243B67")
        draw.rectangle([awan_x + 18, 114, awan_x + 68, 128], fill="#243B67")

        # Viewport ilustrasi materi besar di kiri
        _gambar_kotak_pixel(draw, (42, 74 + geser_y, 396, 404 + geser_y), "#07131E", teal_cerah, shadow="#050914", px=4)
        _gambar_pil_pixel(draw, (58, 88 + geser_y, 212, 114 + geser_y), "#102C2E", teal_cerah, px=2)
        _gambar_teks_tengah(draw, 135, 93 + geser_y, "VISUAL MATERI", 136, 11, 10, True, teal_cerah)
        _gambar_ilustrasi_materi_animasi(
            frame,
            draw,
            visual_materi,
            (52, 118 + geser_y, 386, 394 + geser_y),
            waktu_detik,
            progres_scene,
            sprite_ilustrasi,
            gelap=True,
        )
        _gambar_pil_pixel(draw, (42, 418, 396, 456), "#19294A", emas, px=3)
        _gambar_teks_tengah(draw, 219, 427, scene["label_atas"], 320, 15, 11, True, emas)

        # Headline & 3 pil kunci di kanan
        _gambar_kotak_pixel(draw, (418, 74 + geser_y, 920, 166 + geser_y), "#131D31", emas, shadow="#050914", highlight="#263754", px=4)
        _gambar_teks_pas_kotak(draw, (440, 92 + geser_y), scene["kata_kunci_utama"], 456, 32, 18, True, "#FFFFFF")
        gw = int(200 * _ease_out_cubic(min(1.0, progres_scene / 0.30)))
        draw.rectangle([440, 142 + geser_y, 440 + max(18, gw), 148 + geser_y], fill=teal_cerah)

        yc = 184
        for idx_c, chip in enumerate(daftar_chip):
            ambang = 0.14 + idx_c * 0.14
            if progres_scene < ambang:
                yc += 46
                continue
            muncul = _ease_out_back((progres_scene - ambang) / 0.14)
            gx = int((1.0 - muncul) * 20)
            _gambar_pil_pixel(draw, (418 + gx, yc, 920 + gx, yc + 38), "#1E2F52", teal_cerah if idx_c != 1 else emas, px=3)
            draw.rectangle([434 + gx, yc + 11, 448 + gx, yc + 27], fill=emas if idx_c == 1 else teal_cerah)
            _gambar_teks_pas_kotak(draw, (462 + gx, yc + 9), chip, 440, 16, 12, True, "#F8FAFC")
            yc += 46

        maskot_kecil = sprite_full.resize((int(sprite_full.width * 0.82), int(sprite_full.height * 0.82)), Image.Resampling.NEAREST)
        mx = 548 - maskot_kecil.width // 2
        my = 324 + lompat_y // 2
        draw.rectangle([504, 462, 592, 470], fill="#050914")
        frame.paste(maskot_kecil, (mx, my), maskot_kecil)
        _gambar_equalizer_pixel(draw, 650, 396, waktu_detik, gelap=True)

    elif panggung == "stage_desk":
        # PANGGUNG 2: Panggung Visual Materi Besar di KIRI + Poin Terhubung & Maskot Menunjuk di KANAN
        kx1, ky1, kx2, ky2 = 38, 68 + geser_y, 504, 418 + geser_y
        _gambar_kotak_pixel(draw, (kx1, ky1, kx2, ky2), "#FFFFFF", tinta_gelap, shadow="#DFD3BF", highlight="#E2E8F0", px=4)
        _gambar_pil_pixel(draw, (kx1 + 16, ky1 + 16, kx1 + 178, ky1 + 42), "#FEF3C7", "#D97706", px=2)
        _gambar_teks_pas_kotak(draw, (kx1 + 26, ky1 + 21), scene["label_atas"], 140, 12, 10, True, "#92400E")
        _gambar_teks_pas_kotak(draw, (kx1 + 188, ky1 + 17), scene["kata_kunci_utama"], (kx2 - kx1) - 206, 22, 14, True, kobalt)

        # Kanvas gelap kontras untuk animasi ilustrasi topik
        vx1, vy1, vx2, vy2 = kx1 + 14, ky1 + 54, kx2 - 14, ky2 - 14
        _gambar_kotak_pixel(draw, (vx1, vy1, vx2, vy2), "#0B1120", kobalt, px=3)
        _gambar_ilustrasi_materi_animasi(
            frame,
            draw,
            visual_materi,
            (vx1 + 8, vy1 + 8, vx2 - 8, vy2 - 8),
            waktu_detik,
            progres_scene,
            sprite_ilustrasi,
            gelap=True,
        )

        # Zona kanan: 3 callout strip kompak dengan garis penunjuk ke arah visual + Maskot menunjuk
        yc = 72
        for idx_c, chip in enumerate(daftar_chip):
            ambang = 0.14 + idx_c * 0.15
            if progres_scene < ambang:
                yc += 58
                continue
            m = _ease_out_back((progres_scene - ambang) / 0.15)
            gx = int((1.0 - m) * 18)
            draw.rectangle([504, yc + 22, 526 + gx, yc + 26], fill=kobalt if idx_c % 2 == 0 else teal)
            _gambar_kotak_pixel(draw, (526 + gx, yc, 922 + gx, yc + 48), "#FFFFFF", tinta_gelap, shadow="#DFD3BF", px=3)
            draw.rectangle([540 + gx, yc + 14, 554 + gx, yc + 34], fill=kobalt if idx_c % 2 == 0 else teal)
            _gambar_teks_pas_kotak(draw, (566 + gx, yc + 13), chip, 338, 17, 12, True, tinta_gelap)
            yc += 58

        mx = 696 - sprite_full.width // 2
        my = 276 + lompat_y
        draw.rectangle([696 - 52, 412, 696 + 52, 420], fill="#78350F")
        frame.paste(sprite_full, (mx, my), sprite_full)
        _gambar_equalizer_pixel(draw, 766, 384, waktu_detik, gelap=False)

    elif panggung == "stage_phone":
        # PANGGUNG 3: Langkah Poin & Maskot di KIRI + Layar Showcase Visual Hidup di KANAN
        _gambar_kotak_pixel(draw, (38, 68 + geser_y, 444, 152 + geser_y), "#FFFFFF", kobalt, shadow="#CBD5E1", px=4)
        _gambar_pil_pixel(draw, (54, 80 + geser_y, 214, 106 + geser_y), "#E6F5F4", teal, px=2)
        _gambar_teks_pas_kotak(draw, (64, 85 + geser_y), scene["label_atas"], 136, 12, 10, True, teal)
        _gambar_teks_pas_kotak(draw, (54, 112 + geser_y), scene["kata_kunci_utama"], 372, 24, 15, True, tinta_gelap)

        yc = 166
        for idx_c, chip in enumerate(daftar_chip):
            ambang = 0.14 + idx_c * 0.15
            if progres_scene < ambang:
                yc += 56
                continue
            m = _ease_out_back((progres_scene - ambang) / 0.15)
            gx = int((1.0 - m) * 20)
            _gambar_kotak_pixel(draw, (38 + gx, yc, 444 + gx, yc + 48), "#FFFFFF", "#CBD5E1", shadow="#CBD5E1", px=3)
            _gambar_pil_pixel(draw, (50 + gx, yc + 11, 78 + gx, yc + 37), kobalt if idx_c != 1 else teal, None, px=2)
            _gambar_teks_tengah(draw, 64 + gx, yc + 15, str(idx_c + 1), 22, 13, 11, True, "#FFFFFF")
            _gambar_teks_pas_kotak(draw, (90 + gx, yc + 14), chip, 336, 17, 12, True, tinta_gelap)
            yc += 56

        maskot_s = sprite_full.resize((int(sprite_full.width * 0.78), int(sprite_full.height * 0.78)), Image.Resampling.NEAREST)
        draw.rectangle([90, 464, 182, 472], fill="#CBD5E1")
        frame.paste(maskot_s, (136 - maskot_s.width // 2, 338 + lompat_y // 2), maskot_s)
        _gambar_equalizer_pixel(draw, 224, 412, waktu_detik, gelap=False)

        # Layar Monitor Reels Hi-Bit di Kanan menampilkan ilustrasi topik secara besar
        hp_x1, hp_y1, hp_x2, hp_y2 = 464, 66 + geser_y, 920, 466 + geser_y
        _gambar_kotak_pixel(draw, (hp_x1, hp_y1, hp_x2, hp_y2), "#0F172A", "#334155", shadow="#CBD5E1", px=5)
        lx1, ly1, lx2, ly2 = hp_x1 + 14, hp_y1 + 14, hp_x2 - 14, hp_y2 - 14
        _gambar_kotak_pixel(draw, (lx1, ly1, lx2, ly2), "#0B1120", teal_cerah, px=3)
        draw.rectangle([hp_x1 + 165, ly1 + 6, hp_x2 - 165, ly1 + 17], fill="#0F172A")
        _gambar_pil_pixel(draw, (lx1 + 16, ly1 + 22, lx1 + 190, ly1 + 48), "#102C2E", teal_cerah, px=2)
        _gambar_teks_tengah(draw, lx1 + 103, ly1 + 27, "SIMULASI VISUAL", 156, 11, 10, True, teal_cerah)
        _gambar_ilustrasi_materi_animasi(
            frame,
            draw,
            visual_materi,
            (lx1 + 16, ly1 + 54, lx2 - 16, ly2 - 14),
            waktu_detik,
            progres_scene,
            sprite_ilustrasi,
            gelap=True,
        )

    elif panggung == "stage_versus":
        # PANGGUNG 4: Split-Screen 50/50 penuh dengan badge topik visual di header & VS di tengah
        _gambar_kotak_pixel(draw, (44, 66 + geser_y, 916, 148 + geser_y), "#FFFFFF", tinta_gelap, shadow="#CBD5E1", px=4)
        spr_v = sprite_ilustrasi.get(visual_materi) or ikon_sprite
        if spr_v is not None:
            spr_vk = spr_v.resize((54, 54), Image.Resampling.NEAREST)
            frame.paste(spr_vk, (62, 80 + geser_y), spr_vk)
        _gambar_pil_pixel(draw, (132, 78 + geser_y, 290, 104 + geser_y), "#E0E7FF", kobalt, px=3)
        _gambar_teks_pas_kotak(draw, (144, 83 + geser_y), scene["label_atas"], 134, 12, 10, True, kobalt)
        _gambar_teks_pas_kotak(draw, (132, 108 + geser_y), scene["kata_kunci_utama"], 760, 28, 18, True, tinta_gelap)

        # Kartu Kiri (01)
        if progres_scene >= 0.08:
            m1 = _ease_out_back((progres_scene - 0.08) / 0.16)
            gy1 = int((1.0 - m1) * 18)
            _gambar_kotak_pixel(draw, (44, 170 + gy1, 444, 370 + gy1), "#FFFFFF", kobalt, shadow="#CBD5E1", px=4)
            draw.rectangle([48, 174 + gy1, 440, 220 + gy1], fill=kobalt)
            _gambar_teks_pas_kotak(draw, (68, 185 + gy1), "01  ·  SISI PERTAMA", 340, 16, 13, True, "#FFFFFF")
            _gambar_teks_bungkus_kotak(
                draw,
                (68, 244 + gy1),
                daftar_chip[0] if daftar_chip else "POIN UTAMA",
                344,
                26,
                16,
                True,
                tinta_gelap,
                maks_baris=3,
            )
            draw.rectangle([68, 344 + gy1, 420, 352 + gy1], fill="#DBEAFE")

        # Kartu Kanan (02)
        if progres_scene >= 0.22:
            m2 = _ease_out_back((progres_scene - 0.22) / 0.16)
            gy2 = int((1.0 - m2) * 18)
            _gambar_kotak_pixel(draw, (516, 170 + gy2, 916, 370 + gy2), "#FFFFFF", teal, shadow="#A7F3D0", px=4)
            draw.rectangle([520, 174 + gy2, 912, 220 + gy2], fill=teal)
            _gambar_teks_pas_kotak(draw, (540, 185 + gy2), "02  ·  SISI KEDUA", 340, 16, 13, True, "#FFFFFF")
            _gambar_teks_bungkus_kotak(
                draw,
                (540, 244 + gy2),
                daftar_chip[1] if len(daftar_chip) > 1 else "SISI PEMBANDING",
                344,
                26,
                16,
                True,
                tinta_gelap,
                maks_baris=3,
            )
            draw.rectangle([540, 344 + gy2, 892, 352 + gy2], fill="#CCFBF1")

            pulse = int(3 * math.sin(waktu_detik * 5.0))
            _gambar_kotak_pixel(draw, (446 - pulse, 238 - pulse, 514 + pulse, 302 + pulse), emas, tinta_gelap, px=4)
            _gambar_teks_tengah(draw, 480, 256, "VS", 52, 24, 18, True, tinta_gelap)

        # Bar sintesis bawah + avatar mini maskot
        if progres_scene >= 0.38:
            m3 = _ease_out_back((progres_scene - 0.38) / 0.16)
            gy3 = int((1.0 - m3) * 16)
            teks_bawah = daftar_chip[2] if len(daftar_chip) >= 3 else "Bandingkan keduanya agar tidak tertukar saat ujian"
            _gambar_kotak_pixel(draw, (44, 392 + gy3, 916, 464 + gy3), "#132238", emas, px=4)
            _gambar_pil_pixel(draw, (64, 410 + gy3, 176, 446 + gy3), emas, None, px=3)
            _gambar_teks_tengah(draw, 120, 417 + gy3, "INTINYA", 94, 14, 11, True, tinta_gelap)
            _gambar_teks_pas_kotak(draw, (194, 415 + gy3), teks_bawah, 636, 20, 14, True, "#F8FAFC")
            mini_m = sprite_full.resize((68, 68), Image.Resampling.NEAREST)
            frame.paste(mini_m, (838, 392 + gy3), mini_m)

    elif panggung == "stage_diagram":
        # PANGGUNG 5: Alur 3-Node Blueprint Gelap dengan Pulsa Energi Pixel Bergerak + Sprite Topik
        _gambar_kotak_pixel(draw, (44, 64 + geser_y, 916, 152 + geser_y), "#131D31", teal_cerah, shadow="#050914", px=4)
        spr_d = sprite_ilustrasi.get(visual_materi) or ikon_sprite
        if spr_d is not None:
            spr_dk = spr_d.resize((54, 54), Image.Resampling.NEAREST)
            frame.paste(spr_dk, (64, 80 + geser_y), spr_dk)
        _gambar_pil_pixel(draw, (134, 76 + geser_y, 300, 104 + geser_y), "#102C2E", teal_cerah, px=3)
        _gambar_teks_pas_kotak(draw, (148, 82 + geser_y), scene["label_atas"], 140, 12, 10, True, teal_cerah)
        _gambar_teks_pas_kotak(draw, (134, 108 + geser_y), scene["kata_kunci_utama"], 760, 28, 18, True, "#FFFFFF")

        y_jalur = 286
        draw.rectangle([290, y_jalur - 4, 358, y_jalur + 4], fill="#263754")
        draw.rectangle([602, y_jalur - 4, 670, y_jalur + 4], fill="#263754")
        pos_pulsa = (progres_scene * 2.2) % 1.0
        px_1 = 294 + int(pos_pulsa * 56)
        px_2 = 606 + int(pos_pulsa * 56)
        draw.rectangle([px_1, y_jalur - 6, px_1 + 12, y_jalur + 6], fill=emas)
        draw.rectangle([px_2, y_jalur - 6, px_2 + 12, y_jalur + 6], fill=teal_cerah)

        posisi_node = [(44, 294), (355, 605), (666, 916)]
        warna_node = [kobalt_terang, emas, teal_cerah]
        for idx_n, (nx1, nx2) in enumerate(posisi_node):
            ambang = 0.08 + idx_n * 0.16
            if progres_scene < ambang:
                continue
            m = _ease_out_back((progres_scene - ambang) / 0.16)
            ny_o = int((1.0 - m) * 20)
            w_aksen = warna_node[idx_n]
            _gambar_kotak_pixel(draw, (nx1, 190 + ny_o, nx2, 384 + ny_o), "#131D31", w_aksen, shadow="#050914", px=4)
            draw.rectangle([nx1 + 16, 206 + ny_o, nx2 - 16, 212 + ny_o], fill=w_aksen)
            _gambar_pil_pixel(draw, (nx1 + 20, 224 + ny_o, nx1 + 88, 254 + ny_o), w_aksen, None, px=3)
            _gambar_teks_tengah(draw, nx1 + 54, 230 + ny_o, f"0{idx_n + 1}", 54, 15, 12, True, "#0B1120")
            teks_n = daftar_chip[idx_n] if idx_n < len(daftar_chip) else f"Tahap {idx_n + 1}"
            _gambar_teks_bungkus_kotak(draw, (nx1 + 20, 272 + ny_o), teks_n, (nx2 - nx1) - 40, 22, 14, True, "#F8FAFC", maks_baris=3)

        _gambar_pil_pixel(draw, (44, 412, 742, 456), "#1A2740", "#263754", px=3)
        _gambar_teks_pas_kotak(draw, (64, 424), "Ikuti urutan 01 -> 02 -> 03 agar alur konsep langsung nempel.", 510, 15, 11, False, "#CBD5E1")
        _gambar_equalizer_pixel(draw, 588, 417, waktu_detik, gelap=True)
        mini_m = sprite_full.resize((96, 96), Image.Resampling.NEAREST)
        frame.paste(mini_m, (804, 384 + lompat_y // 2), mini_m)

    else:
        # PANGGUNG 6: stage_outro — Perayaan Level-Up RPG dengan konfeti piksel jatuh
        warna_konfeti = (emas, teal_cerah, merah, "#F8FAFC")
        for idx_k in range(16):
            kx = (idx_k * 61 + int(math.sin(waktu_detik * 2 + idx_k) * 14)) % (lebar - 24) + 12
            ky = (idx_k * 37 + int(waktu_detik * (64 + (idx_k % 3) * 20))) % 410 + 54
            draw.rectangle([kx, ky, kx + 8, ky + 8], fill=warna_konfeti[idx_k % len(warna_konfeti)])
        for idx_b, (bx, by) in enumerate(((88, 92), (296, 118), (866, 86))):
            _gambar_bintang_pixel(draw, bx, by, waktu_detik * 3.5 + idx_b, emas, 7)

        ikon_tutup = ikon_cache.get("trophy") or ikon_sprite
        if ikon_tutup is not None:
            ix = 186 - ikon_tutup.width // 2
            iy = 112 + int(6 * math.sin(waktu_detik * 3.6))
            _gambar_kotak_pixel(draw, (ix - 12, iy - 12, ix + ikon_tutup.width + 12, iy + ikon_tutup.height + 12), "#1E2F52", emas, px=4)
            frame.paste(ikon_tutup, (ix, iy), ikon_tutup)

        draw.rectangle([130, 444, 244, 452], fill="#050914")
        frame.paste(sprite_full, (186 - sprite_full.width // 2, 240 + int(8 * math.sin(waktu_detik * 5.2))), sprite_full)
        _gambar_equalizer_pixel(draw, 112, 434, waktu_detik, gelap=True)

        kx1, ky1, kx2, ky2 = 344, 78 + geser_y, 916, 464 + geser_y
        _gambar_kotak_pixel(draw, (kx1, ky1, kx2, ky2), "#131D31", emas, shadow="#050914", highlight="#FDE68A", px=5)
        _gambar_pil_pixel(draw, (kx1 + 26, ky1 + 24, kx1 + 196, ky1 + 56), emas, None, px=3)
        _gambar_teks_tengah(draw, kx1 + 111, ky1 + 31, "LEVEL UP!", 150, 15, 12, True, "#0B1120")

        h_u = _gambar_teks_pas_kotak(draw, (kx1 + 26, ky1 + 70), scene["kata_kunci_utama"], (kx2 - kx1) - 52, 36, 20, True, "#FFFFFF")
        yg = ky1 + 70 + h_u + 12
        draw.rectangle([kx1 + 26, yg, kx1 + 220, yg + 6], fill=teal_cerah)

        yc = yg + 20
        for idx_c, chip in enumerate(daftar_chip):
            ambang = 0.14 + idx_c * 0.14
            if progres_scene < ambang:
                continue
            m = _ease_out_back((progres_scene - ambang) / 0.14)
            gx = int((1.0 - m) * 20)
            _gambar_kotak_pixel(draw, (kx1 + 26 + gx, yc, kx2 - 26 + gx, yc + 50), "#1A2740", teal_cerah, px=3)
            draw.rectangle([kx1 + 42 + gx, yc + 15, kx1 + 60 + gx, yc + 35], fill=emas)
            _gambar_teks_pas_kotak(draw, (kx1 + 74 + gx, yc + 13), chip, (kx2 - kx1) - 116, 19, 13, True, "#F8FAFC")
            yc += 60

    # 3. Bottom HUD: Caption & Segmented Pixel Progress Bar adaptif
    warna_cap = "#CBD5E1" if gelap else tinta_abu
    _gambar_teks_pas_kotak(draw, (36, 486), "StudyBuddy AI · Hi-Bit Pixel 30 FPS", 340, 13, 11, False, warna_cap)
    bx1, by1, bx2, by2 = 36, 510, lebar - 36, 520
    gap = 8
    total_w = bx2 - bx1 - gap * max(0, total_scene - 1)
    seg_w = max(20, total_w // max(1, total_scene))
    warna_kosong = "#1E293B" if gelap else "#DCE4EE"
    warna_isi = teal_cerah if gelap else kobalt
    for i_seg in range(total_scene):
        sx1 = bx1 + i_seg * (seg_w + gap)
        sx2 = bx2 if i_seg == total_scene - 1 else sx1 + seg_w
        draw.rectangle([sx1, by1, sx2, by2], fill=warna_kosong)
        if i_seg < indeks_scene:
            draw.rectangle([sx1, by1, sx2, by2], fill=warna_isi)
        elif i_seg == indeks_scene:
            isi = max(8, int((sx2 - sx1) * max(0.05, min(1.0, progres_scene))))
            draw.rectangle([sx1, by1, sx1 + isi, by2], fill=warna_isi)
            draw.rectangle([sx1 + isi - 5, by1 - 2, sx1 + isi + 5, by2 + 2], fill=emas)

    return frame


def _muat_logo_mini_video(jalur_logo: Path, target_w: int = 124):
    """Memuat dan mengecilkan logo PNG transparan untuk HUD video Hi-Bit Pixel."""
    if not jalur_logo.exists():
        return None
    try:
        img = Image.open(jalur_logo).convert("RGBA")
        rasio = target_w / float(img.width)
        return img.resize((target_w, max(1, int(img.height * rasio))), Image.Resampling.LANCZOS)
    except Exception:
        return None


def buat_video_ringkasan(
    teks_markdown: str,
    judul_topik: str = "Ringkasan Materi Belajar",
    gaya: str = "Ringkas",
    label_suara: str = "Gadis (Wanita)",
    skrip_scenes: list[dict] | None = None,
    pakai_ai_skrip: bool = False,
    api_key: str = "",
    provider_name: str = "",
    model_name: str = "",
    bahasa: str = "id",
) -> tuple[bytes | None, str | None, str, list[dict], bool]:
    """
    Membuat video Hi-Bit Pixel Art 540p 30 FPS (.mp4) dengan skrip ala Instagram sebagai patokan utama
    timeline, transisi skrip, 6 panggung visual berbeda, dan narasi suara yang diselaraskan ke skrip.
    """
    if Image is None or ImageDraw is None or ImageFont is None:
        return None, "Library `Pillow` belum terpasang untuk menggambar video piksel.", "", [], False

    ffmpeg_exe = _dapatkan_ffmpeg_exe()
    if not ffmpeg_exe:
        return None, "Mesin `ffmpeg` (`imageio-ffmpeg`) belum tersedia untuk merender video MP4.", "", [], False

    if skrip_scenes:
        scenes = skrip_scenes
        pakai_ai = pakai_ai_skrip
    else:
        scenes, pakai_ai = buat_skrip_video_instagram_ai(
            teks_markdown=teks_markdown,
            judul_topik=judul_topik,
            gaya=gaya,
            api_key=api_key,
            provider_name=provider_name,
            model_name=model_name,
            bahasa=bahasa,
        )

    if not scenes:
        return None, ("Summary is empty, cannot render video." if bahasa == "en" else "Ringkasan kosong sehingga video animasi tidak dapat dibuat."), "", [], False

    durasi_beat: list[float] | None = None
    info_suara = label_suara
    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            wav_path, durasi_beat, err_audio, info_suara = buat_audio_sesuai_skrip_video(
                scenes=scenes,
                label_suara=label_suara,
                ffmpeg_exe=ffmpeg_exe,
                tmp_path=tmp_path,
                bahasa=bahasa,
            )
            if err_audio or not wav_path or not durasi_beat:
                return None, err_audio or "Gagal menyusun audio sesuai timeline skrip.", "", scenes, pakai_ai

            mp4_path = tmp_path / "studybuddy_hibit.mp4"
            fps = 30
            total_durasi = sum(durasi_beat)
            total_frames = max(fps * 4, int(round(total_durasi * fps)))

            batas_frame: list[tuple[int, int]] = []
            kursor_f = 0
            for idx_s, d_beat in enumerate(durasi_beat):
                if idx_s == len(durasi_beat) - 1:
                    akhir_f = total_frames
                else:
                    jatah = max(fps * 2, int(round(d_beat * fps)))
                    sisa_scene = len(durasi_beat) - idx_s - 1
                    maks_boleh = max(kursor_f + 1, total_frames - sisa_scene * fps)
                    akhir_f = min(maks_boleh, kursor_f + jatah)
                batas_frame.append((kursor_f, max(kursor_f + 1, akhir_f)))
                kursor_f = akhir_f

            # Cache seluruh aset statis per-panggung & sprite agar render 30 FPS ringan
            latar_panggung_cache = {
                pg: _buat_latar_panggung_hibit(pg, 960, 540)
                for pg in {s.get("panggung", "stage_desk") for s in scenes}
            }
            sprites_pixel = {
                (p, m, k, sy): _buat_sprite_hibit_mascot(
                    pose=p, mulut_terbuka=m, berkedip=k, syal_frame=sy, skala=7
                )
                for p in (0, 1, 2, 3)
                for m in (False, True)
                for k in (False, True)
                for sy in (0, 1)
            }
            ikon_dibutuhkan = {s.get("ikon_pixel", "book") for s in scenes} | {"trophy"}
            ikon_cache = {ik: _buat_ikon_hibit_pixel(ik, skala=4) for ik in ikon_dibutuhkan}
            visual_dibutuhkan = {s.get("visual_materi", "buku_ilmu") for s in scenes} | {"buku_ilmu"}
            sprite_ilustrasi = {
                vis: _buat_sprite_ilustrasi_pixel(vis, skala=7)
                for vis in visual_dibutuhkan
                if vis not in {"dna_sel", "ekonomi_grafik"}
            }

            logo_light = _muat_logo_mini_video(LOGO_PATH, target_w=124)
            logo_dark = _muat_logo_mini_video(LOGO_DARK_PATH, target_w=124)

            cmd = [
                ffmpeg_exe,
                "-y",
                "-f",
                "rawvideo",
                "-vcodec",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-s",
                "960x540",
                "-r",
                str(fps),
                "-i",
                "pipe:0",
                "-i",
                str(wav_path),
                "-c:v",
                "libx264",
                "-profile:v",
                "main",
                "-level",
                "3.1",
                "-preset",
                "veryfast",
                "-crf",
                "26",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-ar",
                "44100",
                "-ac",
                "2",
                "-shortest",
                "-movflags",
                "+faststart",
                str(mp4_path),
            ]

            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

            trans_frames = 9  # 0.30 detik transisi skrip antar panggung
            try:
                for f_idx in range(total_frames):
                    indeks_s = len(scenes) - 1
                    awal_s, akhir_s = batas_frame[-1]
                    for i_b, (a, z) in enumerate(batas_frame):
                        if a <= f_idx < z:
                            indeks_s = i_b
                            awal_s, akhir_s = a, z
                            break

                    scene_aktif = scenes[indeks_s]
                    panggung_aktif = scene_aktif.get("panggung", "stage_desk")
                    progres_scene = (f_idx - awal_s) / float(max(1, akhir_s - awal_s))
                    progres_total = f_idx / float(max(1, total_frames - 1))
                    waktu_detik = f_idx / float(fps)

                    frame_img = _render_frame_motion(
                        latar_dasar=latar_panggung_cache[panggung_aktif],
                        logo_light=logo_light,
                        logo_dark=logo_dark,
                        sprites_pixel=sprites_pixel,
                        ikon_cache=ikon_cache,
                        scene=scene_aktif,
                        indeks_scene=indeks_s,
                        total_scene=len(scenes),
                        progres_scene=progres_scene,
                        progres_total=progres_total,
                        waktu_detik=waktu_detik,
                        sprite_ilustrasi=sprite_ilustrasi,
                    )

                    f_lokal = f_idx - awal_s
                    if indeks_s > 0 and f_lokal < trans_frames:
                        scene_lalu = scenes[indeks_s - 1]
                        panggung_lalu = scene_lalu.get("panggung", "stage_desk")
                        frame_lalu = _render_frame_motion(
                            latar_dasar=latar_panggung_cache[panggung_lalu],
                            logo_light=logo_light,
                            logo_dark=logo_dark,
                            sprites_pixel=sprites_pixel,
                            ikon_cache=ikon_cache,
                            scene=scene_lalu,
                            indeks_scene=indeks_s - 1,
                            total_scene=len(scenes),
                            progres_scene=1.0,
                            progres_total=progres_total,
                            waktu_detik=waktu_detik,
                            sprite_ilustrasi=sprite_ilustrasi,
                        )
                        aksi_t = scene_aktif.get("aksi_visual", "cross_fade")
                        frame_img = _terapkan_transisi_hibit(
                            frame_lalu, frame_img, aksi_t, f_lokal / float(trans_frames)
                        )

                    if proc.stdin:
                        proc.stdin.write(frame_img.tobytes())

                if proc.stdin:
                    proc.stdin.close()
                _, _ = proc.communicate(timeout=120)
            except Exception:
                proc.kill()
                proc.communicate()
                raise

            if proc.returncode != 0 or not mp4_path.exists():
                return None, "Gagal merender video animasi Hi-Bit Pixel. Silakan coba lagi.", "", scenes, pakai_ai

            mp4_bytes = mp4_path.read_bytes()
            info_video = f"Hi-Bit Pixel 540p · 30 FPS · {len(scenes)} beat visual · {info_suara}"
            return mp4_bytes, None, info_video, scenes, pakai_ai

    except subprocess.TimeoutExpired:
        return None, "Waktu pembuatan video animasi habis. Coba ringkasan gaya Ringkas.", "", scenes, pakai_ai
    except Exception:
        return None, "Terjadi kendala saat membuat video animasi Hi-Bit Pixel. Silakan coba lagi.", "", scenes, pakai_ai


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
# GAYA ANTARMUKA TERPADU (TERANG & GELAP, MIKRO-INTERAKSI, AKSESIBILITAS)
# ==============================================================================
def terapkan_gaya_antarmuka(is_dark: bool) -> None:
    """
    Menerapkan 17 variabel palet warna Light & Dark Theme, gaya sidebar bawaan yang bersih,
    mikro-interaksi halus, ring fokus aksesibel, angka tabular, dan prefers-reduced-motion.
    """
    skema = "dark" if is_dark else "light"
    if is_dark:
        var_css = """
        --bg-base: #0B1120;
        --bg-surface: #131D31;
        --bg-subtle: #1A2740;
        --border-color: #263754;
        --text-primary: #F1F5F9;
        --text-secondary: #94A3B8;
        --brand-primary: #4563EB;
        --brand-primary-hover: #5A76F2;
        --brand-secondary: #2DD4BF;
        --brand-secondary-tint: #102C2E;
        --ai-surface: #19244A;
        --success-text: #34D399;
        --success-bg: #0F2E26;
        --warning-text: #FBBF24;
        --warning-bg: #2D2412;
        --error-text: #F87171;
        --error-bg: #33171D;
        """
    else:
        var_css = """
        --bg-base: #F8FAFC;
        --bg-surface: #FFFFFF;
        --bg-subtle: #EEF3F8;
        --border-color: #DCE4EE;
        --text-primary: #132238;
        --text-secondary: #4B5E77;
        --brand-primary: #2E45C8;
        --brand-primary-hover: #2336A3;
        --brand-secondary: #0D7A75;
        --brand-secondary-tint: #E6F5F4;
        --ai-surface: #EBF0FF;
        --success-text: #15803D;
        --success-bg: #DCFCE7;
        --warning-text: #B45309;
        --warning-bg: #FEF3C7;
        --error-text: #DC2626;
        --error-bg: #FEE2E2;
        """

    st.html(
        f"""
        <style>
        :root {{
            color-scheme: {skema};
            {var_css}
        }}

        /* Tipografi, teks sekunder, & pencegahan teks panjang keluar batas */
        h1, h2, h3 {{
            text-wrap: balance;
            color: var(--text-primary);
        }}
        [data-testid="stCaptionContainer"] {{
            color: var(--text-secondary) !important;
        }}
        [data-testid="stMetricValue"],
        .st-key-panel_sumber_kanan,
        [data-testid="stBadge"] {{
            font-variant-numeric: tabular-nums;
        }}
        .st-key-panel_sumber_kanan,
        [data-testid="stMarkdownContainer"] {{
            overflow-wrap: anywhere;
        }}

        /* Kontrol interaktif: respons sentuhan & ring fokus keyboard yang jelas */
        button, [role="tab"], label, summary {{
            touch-action: manipulation;
        }}
        button:focus-visible,
        [role="tab"]:focus-visible,
        input:focus-visible,
        textarea:focus-visible,
        select:focus-visible,
        a:focus-visible {{
            outline: 2px solid var(--brand-primary) !important;
            outline-offset: 2px !important;
        }}

        /* Satu skala radius seragam (10px) & warna tombol utama/sekunder */
        .st-key-btn_percakapan_baru button,
        .st-key-btn_tambah_sumber button,
        .st-key-btn_tambah_sumber_utama button,
        .st-key-btn_penyedia_model button,
        .st-key-btn_toggle_tema button {{
            border-radius: 10px !important;
            font-weight: 600 !important;
        }}
        button[kind="primary"] {{
            background-color: var(--brand-primary) !important;
            border-color: var(--brand-primary) !important;
            color: #FFFFFF !important;
        }}
        button[kind="primary"]:hover:not(:disabled) {{
            background-color: var(--brand-primary-hover) !important;
            border-color: var(--brand-primary-hover) !important;
        }}
        .st-key-btn_penyedia_model button {{
            background-color: var(--bg-surface) !important;
            border-color: var(--border-color) !important;
            color: var(--text-primary) !important;
        }}
        .st-key-btn_penyedia_model button:hover {{
            background-color: var(--ai-surface) !important;
            border-color: var(--brand-primary) !important;
            color: var(--brand-primary) !important;
        }}

        /* Aksen sekunder pada tab aktif & progress bar */
        button[role="tab"][aria-selected="true"] {{
            color: var(--brand-secondary) !important;
        }}
        [data-testid="stTabs"] [data-baseweb="tab-highlight"] {{
            background-color: var(--brand-secondary) !important;
        }}
        [data-testid="stProgress"] [role="progressbar"] > div,
        [data-testid="stProgress"] > div > div > div > div {{
            background-color: var(--brand-secondary) !important;
        }}

        /* Permukaan kartu, panel sumber kanan, dan boks AI/onboarding */
        [data-testid="stVerticalBlockBorderWrapper"] {{
            border-color: var(--border-color);
        }}
        .st-key-panel_sumber_kanan {{
            background-color: var(--bg-surface) !important;
            border-color: var(--border-color) !important;
        }}
        .st-key-panel_sumber_kanan [data-testid="stVerticalBlockBorderWrapper"] {{
            background-color: var(--bg-base);
            border-color: var(--border-color);
        }}
        .st-key-kartu_mulai_cepat {{
            background-color: var(--ai-surface) !important;
            border-color: var(--border-color) !important;
        }}

        /* Mikro-interaksi tombol halus hanya pada perangkat pointer presisi */
        @media (hover: hover) and (pointer: fine) {{
            button {{
                transition: transform 150ms cubic-bezier(0.2, 0.8, 0.2, 1),
                            background-color 150ms ease,
                            border-color 150ms ease,
                            box-shadow 150ms ease !important;
            }}
            button:hover:not(:disabled) {{
                transform: translateY(-1px);
            }}
            button:active:not(:disabled) {{
                transform: translateY(1px) scale(0.985);
                transition-duration: 90ms !important;
            }}
        }}

        /* Animasi masuk halus satu kali untuk header utama */
        @keyframes sbHeroMasuk {{
            from {{
                opacity: 0;
                transform: translateY(6px);
            }}
            to {{
                opacity: 1;
                transform: translateY(0);
            }}
        }}
        .st-key-hero_header_utama {{
            animation: sbHeroMasuk 420ms cubic-bezier(0.22, 1, 0.36, 1) both;
        }}

        /* Gaya sidebar kiri bawaan agar otomatis mendorong area utama tanpa menutupi logo/konten */
        section[data-testid="stSidebar"] {{
            background-color: var(--bg-subtle) !important;
            border-right: 1px solid var(--border-color) !important;
        }}

        /* Area daftar riwayat & footer tetap stabil di dasar sidebar */
        .st-key-sidebar_histori_list {{
            min-height: max(180px, calc(100vh - 305px)) !important;
            max-height: max(180px, calc(100vh - 305px)) !important;
            overflow-y: auto !important;
            overscroll-behavior: contain !important;
            padding-right: 4px !important;
        }}
        .st-key-sidebar_footer {{
            padding-top: 12px !important;
            border-top: 1px solid var(--border-color) !important;
        }}

        /* Target sentuh minimal 44px pada layar ponsel */
        @media (max-width: 640px) {{
            button[kind="primary"],
            button[kind="secondary"] {{
                min-height: 44px !important;
            }}
        }}

        /* Hormati preferensi pengurangan gerak pengguna */
        @media (prefers-reduced-motion: reduce) {{
            *, *::before, *::after {{
                animation: none !important;
                transition: none !important;
                transform: none !important;
            }}
        }}
        </style>
        """
    )


@st.dialog("Pengaturan / Settings")
def tampilkan_dialog_pengaturan() -> None:
    """Menampilkan modal pengaturan bahasa, tema antarmuka, penyedia AI, model, dan API key lepas-pasang."""
    lang = _bahasa_aktif()
    bahasa_opsi = {"Indonesia": "id", "English": "en"}
    bahasa_default = "English" if lang == "en" else "Indonesia"
    bahasa_pilihan_label = st.segmented_control(
        _tr("Bahasa aplikasi", "App language"),
        options=list(bahasa_opsi.keys()),
        default=bahasa_default,
        selection_mode="single",
        required=True,
        key=f"ctrl_bahasa_dialog_{lang}",
        help=_tr("Pilih bahasa tampilan antarmuka & respons AI.", "Choose UI display language and AI output language."),
    )
    bahasa_baru = bahasa_opsi.get(bahasa_pilihan_label or bahasa_default, lang)

    label_ke_mode = (
        {"Auto": "System", "Light": "Light", "Dark": "Dark"}
        if lang == "en"
        else {"Otomatis": "System", "Terang": "Light", "Gelap": "Dark"}
    )
    mode_ke_label = {v: k for k, v in label_ke_mode.items()}
    tema_awal_label = mode_ke_label.get(
        st.session_state.get("preferensi_tema_ui", "System"),
        "Auto" if lang == "en" else "Otomatis",
    )

    tema_pilihan_label = st.segmented_control(
        _tr("Tampilan antarmuka", "Interface theme"),
        options=list(label_ke_mode.keys()),
        default=tema_awal_label,
        selection_mode="single",
        required=True,
        key=f"ctrl_tema_dialog_{lang}",
        help=_tr(
            "Pilih mode Terang, Gelap, atau ikuti pengaturan perangkat secara otomatis.",
            "Choose Light, Dark, or follow your device setting automatically.",
        ),
    )
    mode_tema_baru = label_ke_mode.get(tema_pilihan_label or tema_awal_label, "System")

    provider_sekarang = st.session_state.get("provider_aktif", DAFTAR_PROVIDER[0])
    if provider_sekarang not in KONFIGURASI_PROVIDER:
        provider_sekarang = DAFTAR_PROVIDER[0]

    provider_pilihan = st.selectbox(
        _tr("Penyedia AI gratis", "Free AI provider"),
        options=DAFTAR_PROVIDER,
        index=DAFTAR_PROVIDER.index(provider_sekarang),
        help=_tr(
            "OpenRouter memakai auto-router model gratis (openrouter/free); Groq tersedia sebagai cadangan.",
            "OpenRouter uses a free model auto-router (openrouter/free); Groq is available as backup.",
        ),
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
        _tr("Model AI", "AI model"),
        options=daftar_model,
        index=indeks_model,
        help=_tr(
            "Pilih model cadangan jika ingin mencoba variasi jawaban.",
            "Choose a backup model to try different responses.",
        ),
    )

    st.space("small")
    secret_key = cfg["secret_key"]
    api_key_otomatis, sumber_key = ambil_api_key_otomatis(provider_pilihan)
    kunci_lokal_tersimpan = st.session_state.get("api_keys_lokal", {}).get(secret_key, "").strip()
    bawaan_dilepas = bool(st.session_state.get("api_key_bawaan_dilepas", {}).get(secret_key, False))
    versi_key = int(st.session_state.get("dialog_key_versi", 0))

    if kunci_lokal_tersimpan:
        pratinjau = (
            f"{kunci_lokal_tersimpan[:6]}…{kunci_lokal_tersimpan[-4:]}"
            if len(kunci_lokal_tersimpan) > 10
            else "••••••"
        )
        st.badge(_tr("API kustom terpasang", "Custom API key active"), icon=":material/check_circle:", color="green")
        st.caption(
            _tr(
                f"Memakai kunci kustom sesi ini (`{pratinjau}`). Tempel kunci baru di bawah untuk mengganti, atau klik **Lepas API key** untuk mencopotnya.",
                f"Using custom session key (`{pratinjau}`). Paste a new key below to replace it, or click **Detach API key**.",
            )
        )
    elif api_key_otomatis and not bawaan_dilepas:
        st.badge(_tr("API bawaan aktif", "Default API key active"), icon=":material/check_circle:", color="green")
        st.caption(
            _tr(
                f"Sumber aktif: {sumber_key}. Kamu tetap bisa menempel API key lain di bawah untuk mengganti, atau klik **Lepas API key** untuk mencopot sementara.",
                f"Active source: {sumber_key}. Paste another API key below to override, or click **Detach API key**.",
            )
        )
    else:
        st.badge(_tr("API belum terpasang", "No API key set"), icon=":material/vpn_key:", color="orange")
        if api_key_otomatis and bawaan_dilepas:
            st.caption(
                _tr(
                    "API key bawaan sedang dilepas untuk sesi ini. Tempel API key baru di bawah atau klik **Pakai kunci bawaan** untuk memasang kembali.",
                    "Default API key is detached for this session. Paste a new key below or click **Use default key**.",
                )
            )
        else:
            tautan_label = _tr("Buat API key gratis di sini", "Get a free API key here")
            st.caption(f"{cfg['info_kunci']} [{tautan_label}]({cfg['tautan_kunci']})")

    input_kunci_lokal = st.text_input(
        _tr(f"{cfg['label_kunci']} (lepas-pasang)", f"API Key ({secret_key})"),
        value=kunci_lokal_tersimpan,
        type="password",
        placeholder=cfg["placeholder_kunci"],
        help=_tr(
            "Tempel API key baru untuk mengganti kunci aktif, atau kosongkan dan klik Simpan untuk mencopot kunci kustom.",
            "Paste a new API key to replace the active key, or clear and click Save to remove the custom key.",
        ),
        key=f"dialog_key_{secret_key}_{versi_key}",
    )

    kunci_sedang_aktif = bool(kunci_lokal_tersimpan or (api_key_otomatis and not bawaan_dilepas))
    bisa_kembali_bawaan = bool(api_key_otomatis and (kunci_lokal_tersimpan or bawaan_dilepas))
    if kunci_sedang_aktif or bisa_kembali_bawaan:
        with st.container(horizontal=True, gap="small"):
            if kunci_sedang_aktif:
                if st.button(
                    _tr("Lepas API key", "Detach API key"),
                    icon=":material/link_off:",
                    type="secondary",
                    key=f"btn_lepas_key_{secret_key}",
                ):
                    st.session_state["api_keys_lokal"][secret_key] = ""
                    st.session_state["api_key_bawaan_dilepas"][secret_key] = True
                    st.session_state["dialog_key_versi"] = versi_key + 1
                    st.toast(
                        _tr("API key berhasil dilepas untuk sesi ini.", "API key detached for this session."),
                        icon=":material/link_off:",
                    )
                    st.rerun()
            if bisa_kembali_bawaan:
                if st.button(
                    _tr("Pakai kunci bawaan", "Use default key"),
                    icon=":material/restart_alt:",
                    type="secondary",
                    key=f"btn_pakai_bawaan_{secret_key}",
                ):
                    st.session_state["api_keys_lokal"][secret_key] = ""
                    st.session_state["api_key_bawaan_dilepas"][secret_key] = False
                    st.session_state["dialog_key_versi"] = versi_key + 1
                    st.toast(
                        _tr("Kembali memakai API key bawaan.", "Switched back to default API key."),
                        icon=":material/check_circle:",
                    )
                    st.rerun()

    with st.expander(_tr("Ruang lingkup versi 1", "Version 1 scope"), icon=":material/info:"):
        st.markdown(
            _tr(
                "- **Fokus inti:** Ringkasan terstruktur, audio TTS, video Hi-Bit Pixel 30 FPS, kuis interaktif, dan penjelas konsep dari 1 sumber per sesi (PDF, web, YouTube, audio/video, atau teks).\n"
                "- **Anti-halusinasi:** Jawaban bertumpu pada sumber yang kamu tambahkan.\n"
                "- **Batasan V1:** Tanpa login akun, tanpa database permanen, dan tanpa OCR PDF hasil scan.",
                "- **Core focus:** Structured summary, TTS audio, 30 FPS Hi-Bit Pixel video, interactive quiz, and concept explainer from 1 source per session (PDF, web, YouTube, audio/video, or text).\n"
                "- **Grounded AI:** Responses rely strictly on your added source.\n"
                "- **V1 limits:** No user login, no permanent database, and no OCR for scanned PDFs.",
            )
        )

    konfirmasi_hapus_semua = bool(st.session_state.get("konfirmasi_hapus_semua", False))
    if konfirmasi_hapus_semua:
        st.warning(_tr("Semua sesi riwayat & berkas media tersimpan akan dihapus. Lanjutkan?", "All saved history sessions and media files will be deleted. Continue?"))
        k1, k2 = st.columns(2, gap="small")
        with k1:
            if st.button(
                _tr("Ya, hapus semua", "Yes, delete all"),
                icon=":material/delete_forever:",
                type="primary",
                width="stretch",
                key="btn_konfirmasi_hapus_semua",
            ):
                st.session_state["konfirmasi_hapus_semua"] = False
                st.session_state["daftar_sesi"] = []
                mulai_sesi_baru()
                _hapus_media_yatim()
                st.rerun()
        with k2:
            if st.button(
                _tr("Batal", "Cancel"),
                type="secondary",
                width="stretch",
                key="btn_batal_hapus_semua",
            ):
                st.session_state["konfirmasi_hapus_semua"] = False
                st.rerun()
    else:
        kolom_hapus, kolom_simpan = st.columns([1, 1.3], vertical_alignment="center")
        with kolom_hapus:
            if st.button(
                _tr("Hapus semua riwayat", "Clear all history"),
                icon=":material/delete_sweep:",
                type="tertiary",
                width="stretch",
                key="btn_hapus_semua_histori",
            ):
                st.session_state["konfirmasi_hapus_semua"] = True
                st.rerun()

        with kolom_simpan:
            if st.button(
                _tr("Simpan pengaturan", "Save settings"),
                icon=":material/check:",
                type="primary",
                width="stretch",
                key="btn_simpan_pengaturan",
            ):
                tema_berubah = mode_tema_baru != st.session_state.get("preferensi_tema_ui", "System")
                st.session_state["preferensi_bahasa_ui"] = bahasa_baru
                st.session_state["provider_aktif"] = provider_pilihan
                st.session_state["model_aktif"] = model_pilihan
                kunci_baru = (input_kunci_lokal or "").strip()
                if kunci_baru:
                    st.session_state["api_keys_lokal"][secret_key] = kunci_baru
                    st.session_state["api_key_bawaan_dilepas"][secret_key] = False
                elif kunci_lokal_tersimpan:
                    st.session_state["api_keys_lokal"][secret_key] = ""
                if tema_berubah:
                    _minta_ganti_tema(mode_tema_baru)
                else:
                    _simpan_workspace_ke_disk()
                st.toast(_tr("Pengaturan disimpan.", "Settings saved."), icon=":material/check_circle:")
                st.rerun()


@st.dialog("Tambahkan sumber / Add source", width="large", icon=":material/library_add:")
def tampilkan_dialog_sumber() -> None:
    """Modal input sumber untuk menambahkan 1 materi referensi (PDF/TXT/MD, tautan web/YouTube, audio/video, atau teks)."""
    lang = _bahasa_aktif()
    daftar_sumber = st.session_state.get("daftar_sumber", [])
    sisa_slot = MAX_SUMBER - len(daftar_sumber)

    st.caption(
        _tr(
            "Tambahkan 1 materi referensi per sesi (file PDF/teks, tautan artikel web/YouTube, audio/video, atau catatan langsung).",
            "Add 1 study reference per session (PDF/text file, web/YouTube link, audio/video, or pasted notes).",
        )
    )

    if sisa_slot <= 0:
        st.warning(
            _tr(
                f"Kapasitas maksimal {MAX_SUMBER} sumber per sesi sudah terisi. "
                "Hapus sumber di panel kanan terlebih dahulu jika ingin mengganti dengan sumber baru.",
                f"Maximum capacity of {MAX_SUMBER} source per session is already filled. "
                "Remove the source in the right panel first to replace it.",
            ),
            title=_tr("Batas sumber tercapai", "Source limit reached"),
            icon=":material/warning:",
        )
        st.progress(1.0)
        st.caption(
            f"{len(daftar_sumber)}/{MAX_SUMBER} " + _tr("sumber ditambahkan", "source added")
        )
        return

    opsi_mode = [
        f":material/upload_file: {_tr('Upload file', 'Upload file')}",
        f":material/language: {_tr('Situs web', 'Website')}",
        f":material/play_circle: {_tr('Audio & Video', 'Audio & Video')}",
        f":material/content_paste: {_tr('Teks disalin', 'Pasted text')}",
    ]
    mode_sumber = st.segmented_control(
        _tr("Pilih jenis sumber", "Choose source type"),
        options=opsi_mode,
        default=opsi_mode[0],
        selection_mode="single",
        required=True,
        key=f"mode_tambah_sumber_ctrl_{lang}",
    )
    mode_aktif = mode_sumber or opsi_mode[0]
    unit_kar = _tr("kar", "chars")

    # Mode 1: Upload 1 file (PDF berbasis teks, TXT, MD)
    if mode_aktif == opsi_mode[0]:
        file_terpilih = st.file_uploader(
            _tr(
                "Tarik lalu lepas 1 file atau klik untuk memilih",
                "Drag and drop 1 file or click to browse",
            ),
            type=["pdf", "txt", "md"],
            accept_multiple_files=False,
            key=f"dialog_uploader_{st.session_state.get('dialog_uploader_versi', 0)}",
            help=_tr(
                "Jenis file yang didukung: PDF berbasis teks, TXT, dan Markdown (.md).",
                "Supported formats: text-based PDF, TXT, and Markdown (.md).",
            ),
        )
        if st.button(
            _tr("Tambahkan file terpilih", "Add selected file"),
            icon=":material/add_circle:",
            type="primary",
            width="stretch",
            key="btn_proses_upload_sumber",
        ):
            if file_terpilih is None:
                st.warning(_tr("Pilih satu file PDF, TXT, atau MD terlebih dahulu.", "Please choose a PDF, TXT, or MD file first."))
            else:
                berhasil_tambah = 0
                for berkas in [file_terpilih]:
                    if len(st.session_state.get("daftar_sumber", [])) >= MAX_SUMBER:
                        st.warning(_tr(f"Batas maksimal {MAX_SUMBER} sumber tercapai.", f"Maximum limit of {MAX_SUMBER} source reached."))
                        break

                    ekstensi = Path(berkas.name).suffix.lower()
                    if ekstensi == ".pdf":
                        hasil_pdf = ekstrak_teks_pdf(berkas)
                        if hasil_pdf["error"]:
                            st.error(f"**{berkas.name}**: {hasil_pdf['error']}")
                        elif hasil_pdf["is_scan"]:
                            st.warning(
                                _tr(
                                    f"**{berkas.name}** tampaknya berupa PDF hasil scan tanpa lapisan teks "
                                    "(Versi 1 belum mendukung OCR). Gunakan mode **Teks disalin** untuk file ini.",
                                    f"**{berkas.name}** looks like a scanned PDF without a text layer "
                                    "(v1 does not support OCR yet). Use **Pasted text** for this file.",
                                )
                            )
                        else:
                            tambah_sumber_ke_sesi(
                                judul=berkas.name,
                                tipe="pdf",
                                teks=hasil_pdf["teks"],
                                meta=f"PDF · {hasil_pdf['halaman_terbaca']} {_tr('hal', 'pp')} · {_format_angka_id(len(hasil_pdf['teks']))} {unit_kar}",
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
                            st.warning(
                                _tr(
                                    f"**{berkas.name}** kosong dan tidak memiliki teks.",
                                    f"**{berkas.name}** is empty and contains no text.",
                                )
                            )
                        else:
                            tambah_sumber_ke_sesi(
                                judul=berkas.name,
                                tipe="file",
                                teks=teks_berkas,
                                meta=f"{ekstensi.upper().lstrip('.')} · {_format_angka_id(len(teks_berkas))} {unit_kar}",
                            )
                            berhasil_tambah += 1

                if berhasil_tambah > 0:
                    st.session_state["dialog_uploader_versi"] += 1
                    simpan_sesi_aktif_ke_histori()
                    st.toast(_tr("File berhasil ditambahkan ke sumber.", "File added to sources."), icon=":material/check_circle:")
                    st.rerun()

    # Mode 2: Ambil teks dari 1 tautan situs web
    elif mode_aktif == opsi_mode[1]:
        url_tunggal = st.text_input(
            _tr("Masukkan tautan situs web", "Enter website URL"),
            placeholder="https://en.wikipedia.org/wiki/Photosynthesis" if lang == "en" else "https://id.wikipedia.org/wiki/Fotosintesis",
            key="input_url_sumber",
        )
        if st.button(
            _tr("Ambil & tambahkan dari web", "Fetch & add from web"),
            icon=":material/travel_explore:",
            type="primary",
            width="stretch",
            key="btn_proses_web_sumber",
        ):
            daftar_url = [url_tunggal.strip()] if url_tunggal.strip() else []
            if not daftar_url:
                st.warning(_tr("Masukkan minimal satu alamat URL halaman web.", "Enter a valid website URL first."))
            else:
                berhasil_web = 0
                with st.spinner(_tr("Mengambil teks dari situs web…", "Fetching text from website…")):
                    for tautan in daftar_url:
                        if len(st.session_state.get("daftar_sumber", [])) >= MAX_SUMBER:
                            st.warning(_tr(f"Batas maksimal {MAX_SUMBER} sumber tercapai.", f"Maximum limit of {MAX_SUMBER} source reached."))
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
                                meta=f"Web ({domain}) · {_format_angka_id(len(hasil_web['teks']))} {unit_kar}",
                            )
                            berhasil_web += 1

                if berhasil_web > 0:
                    simpan_sesi_aktif_ke_histori()
                    st.toast(_tr("Sumber web berhasil ditambahkan.", "Web source added."), icon=":material/check_circle:")
                    st.rerun()

    # Mode 3: Sumber Audio & Video (link YouTube atau file audio/video singkat)
    elif mode_aktif == opsi_mode[2]:
        with st.container(border=True):
            st.markdown(
                f"**:material/smart_display: {_tr('Dari tautan video YouTube (gratis & cepat)', 'From YouTube video link (free & fast)')}**"
            )
            url_yt = st.text_input(
                _tr("Masukkan tautan YouTube yang memiliki subtitle/CC", "Enter a YouTube link with subtitles/CC"),
                placeholder="https://www.youtube.com/watch?v=…",
                key="input_youtube_sumber",
            )
            if st.button(
                _tr("Ambil transkrip video YouTube", "Fetch YouTube transcript"),
                icon=":material/subtitles:",
                type="primary",
                width="stretch",
                key="btn_proses_yt_sumber",
            ):
                if not url_yt.strip():
                    st.warning(_tr("Tempel tautan video YouTube terlebih dahulu.", "Paste a YouTube link first."))
                else:
                    with st.spinner(_tr("Mengambil transkrip video YouTube…", "Fetching YouTube transcript…")):
                        hasil_yt = ambil_transkrip_youtube(url_yt)
                    if hasil_yt["error"]:
                        st.error(hasil_yt["error"])
                    else:
                        tambah_sumber_ke_sesi(
                            judul=hasil_yt["judul"],
                            tipe="video",
                            teks=hasil_yt["teks"],
                            meta=f"YouTube · {_format_angka_id(len(hasil_yt['teks']))} {unit_kar}",
                        )
                        simpan_sesi_aktif_ke_histori()
                        st.toast(_tr("Transkrip YouTube berhasil ditambahkan ke sumber!", "YouTube transcript added to sources!"), icon=":material/check_circle:")
                        st.rerun()

        st.space("small")
        with st.container(border=True):
            st.markdown(
                f"**:material/graphic_eq: {_tr('Atau unggah file Audio / Video singkat (maks. 12 MB)', 'Or upload a short Audio / Video file (max 12 MB)')}**"
            )
            st.caption(
                _tr(
                    "Audio/video akan dirangkum AI menjadi catatan teks agar bisa diringkas, dibuat kuis, dan ditanyakan.",
                    "AI converts audio/video into text notes so you can summarize, quiz, and ask questions.",
                )
            )
            file_media = st.file_uploader(
                _tr(
                    "Pilih file audio (.mp3, .wav, .m4a, .ogg) atau video (.mp4, .webm, .mov)",
                    "Choose an audio (.mp3, .wav, .m4a, .ogg) or video (.mp4, .webm, .mov) file",
                ),
                type=["mp3", "wav", "m4a", "ogg", "mp4", "webm", "mov"],
                key=f"dialog_media_uploader_{st.session_state.get('dialog_uploader_versi', 0)}",
            )
            if st.button(
                _tr("Proses & ringkas media ke sumber", "Process & add media as source"),
                icon=":material/auto_awesome:",
                type="secondary",
                width="stretch",
                key="btn_proses_media_sumber",
            ):
                if file_media is None:
                    st.warning(_tr("Pilih file audio atau video terlebih dahulu.", "Please choose an audio or video file first."))
                else:
                    ekstensi = Path(file_media.name).suffix.lower().lstrip(".")
                    jenis = "audio" if ekstensi in {"mp3", "wav", "m4a", "ogg"} else "video"
                    api_key_aktif, provider_aktif, _ = ambil_konfigurasi_ai_aktif()
                    file_media.seek(0)
                    isi_bytes = file_media.read()
                    with st.spinner(
                        _tr(
                            f"AI sedang menganalisis {jenis} `{file_media.name}`…",
                            f"AI is analyzing {jenis} `{file_media.name}`…",
                        )
                    ):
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
                            meta=f"{jenis.capitalize()} AI · {_format_angka_id(len(hasil_m))} {unit_kar}",
                        )
                        st.session_state["dialog_uploader_versi"] += 1
                        simpan_sesi_aktif_ke_histori()
                        st.toast(_tr(f"Sumber {jenis} berhasil ditambahkan!", f"{jenis.capitalize()} source added!"), icon=":material/check_circle:")
                        st.rerun()

    # Mode 4: Teks yang disalin langsung
    else:
        judul_catatan = st.text_input(
            _tr("Judul sumber (opsional)", "Source title (optional)"),
            placeholder=_tr(
                "Contoh: Catatan Biologi Bab 3 — Fotosintesis",
                "Example: Biology Chapter 3 Notes — Photosynthesis",
            ),
            key="input_judul_teks_sumber",
        )
        isi_catatan = st.text_area(
            _tr("Tempel teks catatan atau materi", "Paste study notes or text"),
            height=165,
            placeholder=_tr(
                "Tempel ringkasan bab buku, materi dosen, atau catatan belajar kamu di sini…",
                "Paste textbook chapters, lecture notes, or study material here…",
            ),
            key="input_isi_teks_sumber",
        )
        if st.button(
            _tr("Tambahkan teks sebagai sumber", "Add text as source"),
            icon=":material/note_add:",
            type="primary",
            width="stretch",
            key="btn_proses_teks_sumber",
        ):
            isi_bersih = isi_catatan.strip()
            if not isi_bersih:
                st.warning(_tr("Kotak teks catatan masih kosong.", "The text area is empty."))
            else:
                judul_jadi = judul_catatan.strip() or (
                    next((b.strip() for b in isi_bersih.splitlines() if b.strip()), _tr("Catatan teks", "Text notes"))
                )
                tambah_sumber_ke_sesi(
                    judul=judul_jadi,
                    tipe="teks",
                    teks=isi_bersih,
                    meta=f"{_tr('Teks', 'Text')} · {_format_angka_id(len(isi_bersih))} {unit_kar}",
                )
                simpan_sesi_aktif_ke_histori()
                st.toast(_tr("Catatan teks berhasil ditambahkan ke sumber.", "Text notes added to sources."), icon=":material/check_circle:")
                st.rerun()

    st.space("small")
    jumlah_kini = len(st.session_state.get("daftar_sumber", []))
    st.progress(min(jumlah_kini / MAX_SUMBER, 1.0))
    st.caption(f"{jumlah_kini}/{MAX_SUMBER} " + _tr("sumber ditambahkan", "source added"))


# ==============================================================================
# KOMPONEN ANTARMUKA PENGGUNA (3 PANEL: HISTORI KIRI · KERJA TENGAH · SUMBER KANAN)
# ==============================================================================
def render_sidebar(is_dark: bool) -> tuple[str, str, str]:
    """
    Menampilkan panel kiri (collapsible bawaan Streamlit) berisi tombol Percakapan baru,
    daftar riwayat sesi, dan tombol Penyedia & Model di bagian bawah.
    """
    terapkan_gaya_antarmuka(is_dark)
    _terapkan_pergantian_tema_jika_diminta()

    logo_aktif = _pilih_jalur_logo(is_dark)
    if logo_aktif.exists():
        st.logo(
            str(logo_aktif),
            size="large",
            icon_image=str(ICON_PATH) if ICON_PATH.exists() else None,
        )

    api_key_aktif, provider_aktif, model_aktif = ambil_konfigurasi_ai_aktif()

    with st.sidebar:
        if st.button(
            _tr("Percakapan baru", "New chat"),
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
            st.caption(f"**{_tr('Riwayat belajar', 'Study history')} ({len(daftar_sesi)})**")
            if api_key_aktif:
                st.badge(_tr("Siap", "Ready"), color="green")
            else:
                st.badge(_tr("Butuh key", "Key needed"), color="orange")

        with st.container(key="sidebar_histori_list", border=False):
            if not daftar_sesi:
                st.caption(
                    _tr(
                        "Belum ada riwayat tersimpan. Buat ringkasan, kuis, atau tanya konsep agar sesi otomatis tersimpan di sini.",
                        "No saved history yet. Generate a summary, quiz, or concept guide to save this session here.",
                    )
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
                            help=_tr("Hapus riwayat ini", "Delete this session"),
                            key=f"btn_hapus_histori_{sesi['id']}",
                        ):
                            hapus_sesi_dari_histori(sesi["id"])
                            st.rerun()

        with st.container(key="sidebar_footer", border=False):
            st.caption(f"{_tr('Model aktif', 'Active model')}: `{model_aktif}`")
            if st.button(
                _tr("Penyedia & Model", "Provider & Model"),
                icon=":material/settings:",
                type="secondary",
                width="stretch",
                key="btn_penyedia_model",
            ):
                st.session_state["konfirmasi_hapus_semua"] = False
                tampilkan_dialog_pengaturan()

    return api_key_aktif, provider_aktif, model_aktif


def render_hero_header(
    is_dark: bool, jumlah_sumber_aktif: int, panjang_karakter: int
) -> None:
    """Menampilkan header utama lengkap dengan logo adaptif tema, status ringkas, pemilih bahasa, & Mode Terang/Gelap."""
    lang = _bahasa_aktif()
    with st.container(key="hero_header_utama"):
        with st.container(
            horizontal=True,
            horizontal_alignment="distribute",
            vertical_alignment="center",
        ):
            logo_aktif = _pilih_jalur_logo(is_dark)
            if logo_aktif.exists():
                st.image(str(logo_aktif), width=235, alt="Logo StudyBuddy AI")
            else:
                st.title("StudyBuddy AI", icon=":material/school:")

            with st.container(horizontal=True, vertical_alignment="center"):
                if jumlah_sumber_aktif > 0:
                    st.badge(
                        _tr(
                            f"1 sumber aktif · {_format_angka_id(panjang_karakter)} kar",
                            f"1 active source · {_format_angka_id(panjang_karakter)} chars",
                        ),
                        icon=":material/check_circle:",
                        color="green",
                    )
                else:
                    st.badge(
                        _tr("Belum ada sumber aktif", "No active source yet"),
                        icon=":material/folder_open:",
                        color="gray",
                    )

                if st.button(
                    "ID" if lang == "en" else "EN",
                    icon=":material/translate:",
                    type="secondary",
                    key="btn_toggle_bahasa",
                    help=_tr("Switch to English", "Ganti ke Bahasa Indonesia"),
                ):
                    _set_bahasa_ui("id" if lang == "en" else "en")
                    st.rerun()

                if st.button(
                    _tr("Mode terang", "Light mode") if is_dark else _tr("Mode gelap", "Dark mode"),
                    icon=":material/light_mode:" if is_dark else ":material/dark_mode:",
                    type="secondary",
                    key="btn_toggle_tema",
                    help=_tr("Ganti antara tema terang dan tema gelap", "Switch between light and dark theme"),
                ):
                    _minta_ganti_tema("Light" if is_dark else "Dark")
                    st.rerun()

        st.caption(
            _tr(
                "Asisten belajar berbasis sumbermu sendiri — ringkasan terstruktur, narasi audio, video Hi-Bit Pixel 30 FPS, kuis latihan, dan penjelas konsep.",
                "Source-grounded study assistant — structured summaries, neural audio, 30 FPS Hi-Bit Pixel video, practice quizzes, and concept explainer.",
            )
        )


def render_panel_sumber_kanan() -> None:
    """
    Merender panel kanan yang menampilkan 1 sumber aktif tanpa checkbox (otomatis aktif)
    beserta tombol Tambahkan sumber dan Kosongkan.
    """
    daftar_sumber = st.session_state.get("daftar_sumber", [])
    _pastikan_maksimal_satu_sumber_aktif(daftar_sumber)
    jumlah_total = len(daftar_sumber)
    jumlah_aktif = 1 if jumlah_total > 0 else 0
    for s in daftar_sumber:
        s["aktif"] = True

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
            st.subheader(_tr("Sumber", "Source"), icon=":material/library_books:")
            st.badge(
                f"{jumlah_aktif}/1 {_tr('aktif', 'active')}",
                color="green" if jumlah_aktif > 0 else "gray",
            )

        st.caption(
            _tr(
                "1 sumber per sesi agar analisis AI tetap utuh dan hemat token.",
                "1 source per session to keep AI analysis accurate and token-efficient.",
            )
        )

        if not daftar_sumber:
            with st.container(border=True):
                st.caption(
                    _tr(
                        "Belum ada sumber materi. Klik **Tambahkan sumber** di bawah untuk mengunggah PDF, tautan web/YouTube, atau catatan teks.",
                        "No study source added yet. Click **Add source** below to upload a PDF, web/YouTube link, or paste notes.",
                    )
                )
        else:
            for sumber in daftar_sumber:
                sid = sumber["id"]
                ikon = ikon_tipe.get(sumber.get("tipe", "teks"), ":material/description:")
                with st.container(border=True):
                    kolom_judul, kolom_del = st.columns([5.5, 1], vertical_alignment="center", gap="small")
                    with kolom_judul:
                        st.markdown(f"{ikon} **{sumber['judul']}**")
                    with kolom_del:
                        if st.button(
                            "",
                            icon=":material/close:",
                            type="tertiary",
                            help=_tr("Hapus sumber ini", "Remove this source"),
                            key=f"btn_hapus_sumber_{sid}",
                        ):
                            hapus_sumber(sid)
                            simpan_sesi_aktif_ke_histori()
                            st.rerun()

                    st.caption(sumber.get("meta", ""))

        st.space("small")
        if st.button(
            _tr("Tambahkan sumber", "Add source"),
            icon=":material/add:",
            type="primary",
            width="stretch",
            key="btn_tambah_sumber",
        ):
            tampilkan_dialog_sumber()

        st.progress(min(jumlah_total / MAX_SUMBER, 1.0))
        konfirmasi_kosongkan = bool(st.session_state.get("konfirmasi_kosongkan_sumber", False))
        if jumlah_total > 0 and konfirmasi_kosongkan:
            with st.container(
                horizontal=True,
                horizontal_alignment="distribute",
                vertical_alignment="center",
            ):
                st.caption(_tr("Hapus sumber?", "Remove source?"))
                with st.container(horizontal=True, vertical_alignment="center"):
                    if st.button(_tr("Ya", "Yes"), type="primary", key="btn_ya_kosongkan_sumber"):
                        st.session_state["konfirmasi_kosongkan_sumber"] = False
                        for s in list(daftar_sumber):
                            hapus_sumber(s["id"])
                        simpan_sesi_aktif_ke_histori()
                        st.rerun()
                    if st.button(_tr("Batal", "Cancel"), type="tertiary", key="btn_batal_kosongkan_sumber"):
                        st.session_state["konfirmasi_kosongkan_sumber"] = False
                        st.rerun()
        else:
            with st.container(
                horizontal=True,
                horizontal_alignment="distribute",
                vertical_alignment="center",
            ):
                st.caption(
                    f"{_tr('Kapasitas', 'Capacity')} {jumlah_total}/{MAX_SUMBER} {_tr('sumber', 'source')}"
                )
                if jumlah_total > 0:
                    if st.button(
                        _tr("Kosongkan", "Clear"),
                        type="tertiary",
                        key="btn_kosongkan_sumber",
                    ):
                        st.session_state["konfirmasi_kosongkan_sumber"] = True
                        st.rerun()


def _jalankan_audio_ringkasan(
    teks_ringkasan: str,
    gaya_tersimpan: str,
    suara_aktif: str,
    api_key: str,
    provider_name: str,
    model_name: str,
    paksa_ulang: bool = False,
) -> None:
    """Mengambil audio dari cache workspace atau membuat narasi per-scene baru lalu menyimpannya."""
    lang = _bahasa_aktif()
    r_hash = _hash_teks(teks_ringkasan)
    kunci_a = f"{r_hash}:{lang}:{suara_aktif}"
    audio_cache = st.session_state.get("audio_cache", {})
    entri_ada = audio_cache.get(kunci_a)

    if not paksa_ulang and isinstance(entri_ada, dict) and entri_ada.get("file"):
        bytes_ada = _baca_media_workspace(entri_ada["file"])
        if bytes_ada:
            st.session_state["ringkasan_audio_file"] = entri_ada["file"]
            st.session_state["ringkasan_audio_bytes"] = bytes_ada
            st.session_state["ringkasan_audio_info"] = entri_ada.get("info")
            st.session_state["ringkasan_audio_suara"] = suara_aktif
            st.session_state["ringkasan_audio_durasi_scene"] = deepcopy(entri_ada.get("durasi_scene"))
            simpan_sesi_aktif_ke_histori()
            st.toast(
                _tr(
                    "Audio dimuat dari cache tersimpan (tanpa render ulang)!",
                    "Audio loaded from saved cache!",
                ),
                icon=":material/bolt:",
            )
            return

    daftar_src = st.session_state.get("daftar_sumber", [])
    judul_topik = daftar_src[0]["judul"] if daftar_src else _tr("Ringkasan Materi Belajar", "Study Summary")
    sb_cache = st.session_state.get("storyboard_cache", {})
    sb_key = f"{r_hash}:{lang}"
    sb_simpan = None if paksa_ulang else sb_cache.get(sb_key)

    with st.spinner(
        _tr(
            f"Menyusun naskah & suara voice over ({suara_aktif})…",
            f"Generating voice-over script & audio ({suara_aktif})…",
        )
    ):
        if sb_simpan and sb_simpan.get("scenes"):
            scenes_vo = sb_simpan["scenes"]
        else:
            scenes_vo, pakai_ai_vo = buat_storyboard_motion_ai(
                teks_markdown=teks_ringkasan,
                judul_topik=judul_topik,
                gaya=gaya_tersimpan,
                api_key=api_key,
                provider_name=provider_name,
                model_name=model_name,
                bahasa=lang,
            )
            sb_obj = {"scenes": scenes_vo, "pakai_ai": pakai_ai_vo}
            st.session_state["ringkasan_storyboard"] = sb_obj
            sb_cache[sb_key] = sb_obj
            st.session_state["storyboard_cache"] = sb_cache

        audio_bytes, durasi_scene, err_audio, info_suara = buat_audio_per_scene_dan_gabung(
            scenes_vo, suara_aktif, bahasa=lang
        )

    if err_audio or not audio_bytes:
        st.error(err_audio or _tr("Gagal membuat audio voice over.", "Failed to generate voice-over audio."))
        return

    nama_file = _simpan_media_workspace(audio_bytes, "audio", _hash_teks(kunci_a), "mp3")
    audio_cache[kunci_a] = {
        "file": nama_file,
        "info": info_suara,
        "suara": suara_aktif,
        "durasi_scene": durasi_scene,
    }
    st.session_state["audio_cache"] = audio_cache
    st.session_state["ringkasan_audio_file"] = nama_file
    st.session_state["ringkasan_audio_bytes"] = audio_bytes
    st.session_state["ringkasan_audio_info"] = info_suara
    st.session_state["ringkasan_audio_suara"] = suara_aktif
    st.session_state["ringkasan_audio_durasi_scene"] = durasi_scene
    simpan_sesi_aktif_ke_histori()


def _jalankan_video_ringkasan(
    teks_ringkasan: str,
    gaya_tersimpan: str,
    suara_aktif: str,
    api_key: str,
    provider_name: str,
    model_name: str,
    paksa_ulang: bool = False,
) -> None:
    """Mengambil video Hi-Bit Pixel dari cache atau merender dengan patokan skrip video tersembunyi."""
    lang = _bahasa_aktif()
    r_hash = _hash_teks(teks_ringkasan)
    kunci_v = f"{r_hash}:{lang}:{suara_aktif}"
    video_cache = st.session_state.get("video_cache", {})
    entri_v = video_cache.get(kunci_v)

    if not paksa_ulang and isinstance(entri_v, dict) and entri_v.get("file"):
        bytes_v = _baca_media_workspace(entri_v["file"])
        if bytes_v:
            st.session_state["ringkasan_video_file"] = entri_v["file"]
            st.session_state["ringkasan_video_bytes"] = bytes_v
            st.session_state["ringkasan_video_info"] = entri_v.get("info")
            st.session_state["ringkasan_video_suara"] = suara_aktif
            simpan_sesi_aktif_ke_histori()
            st.toast(
                _tr(
                    "Video dimuat dari cache tersimpan (tanpa render ulang)!",
                    "Video loaded from saved cache!",
                ),
                icon=":material/bolt:",
            )
            return

    daftar_src = st.session_state.get("daftar_sumber", [])
    judul_topik = daftar_src[0]["judul"] if daftar_src else _tr("Ringkasan Materi Belajar", "Study Summary")
    vscript_cache = st.session_state.get("video_script_cache", {})
    vscript_key = f"{r_hash}:{lang}"
    skrip_simpan = (None if paksa_ulang else vscript_cache.get(vscript_key)) or {}

    pesan_proses = _tr(
        f"Menyusun skrip visual & merender video Hi-Bit Pixel 30 FPS ({suara_aktif})…",
        f"Building visual script & rendering Hi-Bit Pixel 30 FPS video ({suara_aktif})…",
    )
    with st.spinner(pesan_proses):
        (
            mp4_bytes,
            err_video,
            info_video,
            skrip_dipakai,
            pakai_ai_skrip,
        ) = buat_video_ringkasan(
            teks_ringkasan,
            judul_topik=judul_topik,
            gaya=gaya_tersimpan,
            label_suara=suara_aktif,
            skrip_scenes=skrip_simpan.get("scenes"),
            pakai_ai_skrip=bool(skrip_simpan.get("pakai_ai", False)),
            api_key=api_key,
            provider_name=provider_name,
            model_name=model_name,
            bahasa=lang,
        )

    if err_video or not mp4_bytes:
        st.error(err_video or _tr("Gagal merender video Hi-Bit Pixel.", "Failed to render Hi-Bit Pixel video."))
        return

    nama_v = _simpan_media_workspace(mp4_bytes, "video", _hash_teks(kunci_v), "mp4")
    video_cache[kunci_v] = {
        "file": nama_v,
        "info": info_video,
        "suara": suara_aktif,
    }
    st.session_state["video_cache"] = video_cache
    st.session_state["ringkasan_video_file"] = nama_v
    st.session_state["ringkasan_video_bytes"] = mp4_bytes
    st.session_state["ringkasan_video_info"] = info_video
    st.session_state["ringkasan_video_suara"] = suara_aktif

    if skrip_dipakai:
        # Disimpan diam-diam di cache tersembunyi untuk pemakaian suara lain, tidak pernah ditampilkan di UI
        vscript_cache[vscript_key] = {"scenes": skrip_dipakai, "pakai_ai": pakai_ai_skrip}
        st.session_state["video_script_cache"] = vscript_cache

    simpan_sesi_aktif_ke_histori()
    st.toast(
        _tr("Video Hi-Bit Pixel 30 FPS siap ditonton!", "Hi-Bit Pixel 30 FPS video is ready!"),
        icon=":material/movie:",
    )


def render_tab_ringkasan(
    materi: str, api_key: str, provider_name: str, model_name: str
) -> None:
    """Merender Tab 1: Ringkasan catatan dengan cache anti-render ulang, audio, dan video 30 FPS."""
    lang = _bahasa_aktif()
    gaya_opsi_en = {"Ringkas": "Concise", "Mendalam": "In-depth", "Siap ujian": "Exam-ready"}
    gaya_dari_en = {v: k for k, v in gaya_opsi_en.items()}
    panduan_gaya = {
        "Ringkas": _tr(
            "Padat, langsung ke inti pembahasan, dan mudah dibaca dalam 1–2 menit.",
            "Tight, straight to the core ideas, and readable in 1–2 minutes.",
        ),
        "Mendalam": _tr(
            "Menjelaskan hubungan antar konsep secara menyeluruh dengan detail penting dari materi.",
            "Explains how concepts connect thoroughly while keeping essential details.",
        ),
        "Siap ujian": _tr(
            "Menonjolkan konsep yang sering diujikan, perbandingan penting, dan hal wajib diingat.",
            "Highlights frequently tested concepts, key comparisons, and must-remember facts.",
        ),
    }

    with st.container(border=True):
        st.subheader(
            _tr("Ringkasan catatan terstruktur", "Structured study summary"),
            icon=":material/description:",
        )
        st.caption(
            _tr(
                "Ubah sumber belajar menjadi satu catatan belajar rapi dengan struktur tetap siap unduh.",
                "Turn your study material into clean, consistently structured notes ready to download.",
            )
        )

        kolom_gaya, kolom_tombol = st.columns([3, 1.25], vertical_alignment="bottom")
        with kolom_gaya:
            opsi_tampil = [gaya_opsi_en[k] for k in panduan_gaya] if lang == "en" else list(panduan_gaya.keys())
            gaya_pilihan = st.segmented_control(
                _tr("Pilih gaya ringkasan", "Choose summary style"),
                options=opsi_tampil,
                default=opsi_tampil[0],
                selection_mode="single",
                required=True,
                key=f"gaya_ringkasan_ctrl_{lang}",
            )
        with kolom_tombol:
            klik_ringkas = st.button(
                _tr("Buat ringkasan", "Generate summary"),
                icon=":material/auto_awesome:",
                type="primary",
                width="stretch",
                key="btn_buat_ringkasan",
            )

        gaya_tampil = gaya_pilihan or opsi_tampil[0]
        gaya_aktif = gaya_dari_en.get(gaya_tampil, gaya_tampil)
        st.caption(
            _tr(
                f"Fokus gaya **{gaya_tampil}**: {panduan_gaya[gaya_aktif]}",
                f"**{gaya_tampil}** focus: {panduan_gaya[gaya_aktif]}",
            )
        )

    paksa_ulang_ringkasan = bool(st.session_state.pop("_paksa_ulang_ringkasan", False))
    if klik_ringkas or paksa_ulang_ringkasan:
        if not materi:
            st.warning(
                _tr(
                    "Klik tombol **Tambahkan sumber** di panel kanan untuk menambahkan 1 sumber belajar.",
                    "Click **Add source** in the right panel to add a study source first.",
                ),
                title=_tr("Belum ada sumber materi aktif", "No active study source"),
                icon=":material/warning:",
            )
        else:
            materi_hash = _hash_teks(materi)
            kunci_r = f"{materi_hash}:{gaya_aktif}:{lang}"
            ringkasan_cache = st.session_state.get("ringkasan_cache", {})
            entri_r = ringkasan_cache.get(kunci_r) or (
                ringkasan_cache.get(f"{materi_hash}:{gaya_aktif}") if lang == "id" else None
            )

            if not paksa_ulang_ringkasan and isinstance(entri_r, dict) and entri_r.get("hasil"):
                st.session_state["ringkasan_hasil"] = entri_r["hasil"]
                st.session_state["ringkasan_gaya"] = entri_r.get("gaya", gaya_aktif)
                st.session_state["ringkasan_waktu"] = entri_r.get("waktu", "-")
                st.session_state["ringkasan_materi_hash"] = materi_hash
                _sinkronkan_media_untuk_ringkasan_aktif()
                simpan_sesi_aktif_ke_histori()
                st.toast(
                    _tr(
                        "Ringkasan dimuat dari cache tersimpan (tanpa generate ulang)!",
                        "Summary loaded from saved cache!",
                    ),
                    icon=":material/bolt:",
                )
            elif not api_key:
                st.warning(
                    _tr(
                        "Klik tombol **Pengaturan** di bagian bawah sidebar kiri untuk memasukkan API key.",
                        "Click **Settings** at the bottom of the left sidebar to enter your API key.",
                    ),
                    title=_tr("API key belum diisi", "API key missing"),
                    icon=":material/key:",
                )
            else:
                if lang == "en":
                    prompt = f"""Task: Write a structured study summary in English based ONLY on the source material below.

Strict rules:
1. Never invent facts or formulas not present in the source material (zero hallucination).
2. Summary style: {gaya_tampil} ({panduan_gaya[gaya_aktif]}).
3. Use Markdown with EXACTLY these three section headings:
## Main Takeaways
(Write 1-2 short paragraphs summarizing the big picture.)

## Key Points
(Write bullet points `-` covering key facts, concepts, or steps from the material.)

## Key Terms
(Write important terms and brief definitions in `- **Term**: Explanation` format.)

STUDY MATERIAL:
\"\"\"
{materi}
\"\"\"
"""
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
                with st.spinner(_tr("Merangkum sumber aktif…", "Summarizing active source…")):
                    sukses, hasil = panggil_ai(
                        prompt=prompt,
                        api_key=api_key,
                        provider_name=provider_name,
                        model_name=model_name,
                        temperature=0.3,
                        json_mode=False,
                    )

                if sukses:
                    waktu_kini = datetime.now().strftime("%d-%m-%Y %H:%M")
                    st.session_state["ringkasan_hasil"] = hasil
                    st.session_state["ringkasan_gaya"] = gaya_aktif
                    st.session_state["ringkasan_waktu"] = waktu_kini
                    st.session_state["ringkasan_materi_hash"] = materi_hash
                    ringkasan_cache[kunci_r] = {
                        "hasil": hasil,
                        "gaya": gaya_aktif,
                        "waktu": waktu_kini,
                        "materi_hash": materi_hash,
                    }
                    st.session_state["ringkasan_cache"] = ringkasan_cache
                    st.session_state["ringkasan_audio_bytes"] = None
                    st.session_state["ringkasan_audio_file"] = None
                    st.session_state["ringkasan_audio_info"] = None
                    st.session_state["ringkasan_audio_suara"] = None
                    st.session_state["ringkasan_audio_durasi_scene"] = None
                    st.session_state["ringkasan_storyboard"] = None
                    st.session_state["ringkasan_video_bytes"] = None
                    st.session_state["ringkasan_video_file"] = None
                    st.session_state["ringkasan_video_info"] = None
                    st.session_state["ringkasan_video_suara"] = None
                    simpan_sesi_aktif_ke_histori()
                    st.toast(_tr("Ringkasan catatan selesai dibuat!", "Summary ready!"), icon=":material/check_circle:")
                else:
                    st.error(hasil, title=_tr("Gagal membuat ringkasan", "Failed to generate summary"), icon=":material/error:")

    if st.session_state.get("ringkasan_hasil"):
        gaya_tersimpan = st.session_state.get("ringkasan_gaya", "-")
        gaya_badge = gaya_opsi_en.get(gaya_tersimpan, gaya_tersimpan) if lang == "en" else gaya_tersimpan
        waktu_tersimpan = st.session_state.get("ringkasan_waktu", "-")
        teks_ringkasan_aktif = st.session_state["ringkasan_hasil"]
        konten_unduh = (
            f"# {_tr('Ringkasan Belajar', 'Study Summary')} — StudyBuddy AI\n"
            f"- {_tr('Gaya', 'Style')}: {gaya_badge}\n"
            f"- {_tr('Waktu', 'Created')}: {waktu_tersimpan}\n\n"
            f"{teks_ringkasan_aktif}\n"
        )

        peta_suara = PILIHAN_SUARA_AUDIO_EN if lang == "en" else PILIHAN_SUARA_AUDIO
        opsi_suara = list(peta_suara.keys())

        with st.container(border=True):
            with st.container(
                horizontal=True,
                horizontal_alignment="distribute",
                vertical_alignment="center",
            ):
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.badge(gaya_badge, icon=":material/style:", color="primary")
                    st.caption(_tr(f"Dibuat pada {waktu_tersimpan}", f"Created {waktu_tersimpan}"))
                    if st.button(
                        _tr("Buat ulang", "Regenerate"),
                        icon=":material/refresh:",
                        type="tertiary",
                        key="btn_buat_ulang_ringkasan",
                        help=_tr("Minta AI membuat versi ringkasan baru", "Ask AI to generate a fresh summary"),
                    ):
                        st.session_state["_paksa_ulang_ringkasan"] = True
                        st.rerun()
                with st.container(horizontal=True, vertical_alignment="center"):
                    suara_pilihan = st.segmented_control(
                        _tr("Suara audio", "Voice"),
                        options=opsi_suara,
                        default=opsi_suara[0],
                        selection_mode="single",
                        required=True,
                        label_visibility="collapsed",
                        key=f"pilihan_suara_ctrl_{lang}",
                    )
                    suara_aktif = suara_pilihan or opsi_suara[0]
                    _sinkronkan_media_untuk_ringkasan_aktif(suara_aktif)

                    if st.button(
                        _tr("Dengarkan audio", "Listen audio"),
                        icon=":material/volume_up:",
                        key="btn_audio_ringkasan",
                        width="content",
                    ):
                        _jalankan_audio_ringkasan(
                            teks_ringkasan=teks_ringkasan_aktif,
                            gaya_tersimpan=gaya_tersimpan,
                            suara_aktif=suara_aktif,
                            api_key=api_key,
                            provider_name=provider_name,
                            model_name=model_name,
                            paksa_ulang=False,
                        )
                    if st.button(
                        _tr("Buat video", "Create video"),
                        icon=":material/movie:",
                        key="btn_video_ringkasan",
                        width="content",
                    ):
                        _jalankan_video_ringkasan(
                            teks_ringkasan=teks_ringkasan_aktif,
                            gaya_tersimpan=gaya_tersimpan,
                            suara_aktif=suara_aktif,
                            api_key=api_key,
                            provider_name=provider_name,
                            model_name=model_name,
                            paksa_ulang=False,
                        )
                    st.download_button(
                        label=_tr("Unduh (.md)", "Download (.md)"),
                        data=konten_unduh.encode("utf-8"),
                        file_name="studybuddy_summary.md" if lang == "en" else "ringkasan_studybuddy.md",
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
                    st.caption(st.session_state.get("ringkasan_audio_info") or _tr("Audio ringkasan", "Summary audio"))
                    with st.container(horizontal=True, vertical_alignment="center"):
                        if st.button(
                            _tr("Render ulang", "Re-render"),
                            icon=":material/refresh:",
                            type="tertiary",
                            key="btn_ulang_audio",
                            help=_tr("Buat ulang suara audio baru", "Re-render audio voice-over"),
                        ):
                            _jalankan_audio_ringkasan(
                                teks_ringkasan=teks_ringkasan_aktif,
                                gaya_tersimpan=gaya_tersimpan,
                                suara_aktif=suara_aktif,
                                api_key=api_key,
                                provider_name=provider_name,
                                model_name=model_name,
                                paksa_ulang=True,
                            )
                            st.rerun()
                        st.download_button(
                            label=_tr("Unduh audio (.mp3)", "Download audio (.mp3)"),
                            data=st.session_state["ringkasan_audio_bytes"],
                            file_name="studybuddy_audio.mp3" if lang == "en" else "ringkasan_studybuddy.mp3",
                            mime="audio/mpeg",
                            icon=":material/audio_file:",
                            type="tertiary",
                            key="btn_unduh_mp3",
                            width="content",
                        )
                st.audio(
                    st.session_state["ringkasan_audio_bytes"],
                    format="audio/mp3",
                    alt=_tr("Narasi audio ringkasan materi", "Audio narration of study summary"),
                )

            if st.session_state.get("ringkasan_video_bytes"):
                with st.container(
                    horizontal=True,
                    horizontal_alignment="distribute",
                    vertical_alignment="center",
                ):
                    st.caption(st.session_state.get("ringkasan_video_info") or _tr("Video motion grafis 30 FPS", "30 FPS motion video"))
                    with st.container(horizontal=True, vertical_alignment="center"):
                        if st.button(
                            _tr("Render ulang", "Re-render"),
                            icon=":material/refresh:",
                            type="tertiary",
                            key="btn_ulang_video",
                            help=_tr("Render ulang video motion grafis baru", "Re-render explainer video"),
                        ):
                            _jalankan_video_ringkasan(
                                teks_ringkasan=teks_ringkasan_aktif,
                                gaya_tersimpan=gaya_tersimpan,
                                suara_aktif=suara_aktif,
                                api_key=api_key,
                                provider_name=provider_name,
                                model_name=model_name,
                                paksa_ulang=True,
                            )
                            st.rerun()
                        st.download_button(
                            label=_tr("Unduh video (.mp4)", "Download video (.mp4)"),
                            data=st.session_state["ringkasan_video_bytes"],
                            file_name="studybuddy_video.mp4" if lang == "en" else "video_ringkasan_studybuddy.mp4",
                            mime="video/mp4",
                            icon=":material/video_file:",
                            type="tertiary",
                            key="btn_unduh_mp4",
                            width="content",
                        )
                st.video(
                    st.session_state["ringkasan_video_bytes"],
                    format="video/mp4",
                    alt=_tr("Video motion grafis ringkasan materi", "Explainer video of study summary"),
                )

            st.markdown(teks_ringkasan_aktif)


def render_tab_kuis(
    materi: str, api_key: str, provider_name: str, model_name: str
) -> None:
    """Merender Tab 2: Kuis latihan interaktif dengan JSON terstruktur, skor otomatis, dan pembahasan."""
    lang = _bahasa_aktif()
    level_opsi_en = {"Mudah": "Easy", "Sedang": "Medium", "Sulit": "Hard"}
    level_dari_en = {v: k for k, v in level_opsi_en.items()}

    with st.container(border=True):
        st.subheader(_tr("Kuis latihan interaktif", "Interactive practice quiz"), icon=":material/quiz:")
        st.caption(
            _tr(
                "Uji pemahamanmu langsung dari sumber aktif dengan soal pilihan ganda dan pembahasan otomatis.",
                "Test your understanding directly from the active source with multiple-choice questions and explanations.",
            )
        )

        kolom_jml, kolom_level, kolom_btn = st.columns([1.8, 2, 1.4], vertical_alignment="bottom")
        with kolom_jml:
            jumlah_soal = st.slider(
                _tr("Jumlah soal", "Questions"),
                min_value=3,
                max_value=10,
                value=5,
                step=1,
            )
        with kolom_level:
            opsi_level = ["Easy", "Medium", "Hard"] if lang == "en" else ["Mudah", "Sedang", "Sulit"]
            tingkat_kesulitan = st.segmented_control(
                _tr("Tingkat kesulitan", "Difficulty"),
                options=opsi_level,
                default=opsi_level[1],
                selection_mode="single",
                required=True,
                key=f"kesulitan_kuis_ctrl_{lang}",
            )
        with kolom_btn:
            klik_buat_kuis = st.button(
                _tr("Buat kuis latihan", "Generate quiz"),
                icon=":material/play_arrow:",
                type="primary",
                width="stretch",
                key="btn_buat_kuis",
            )

    level_tampil = tingkat_kesulitan or opsi_level[1]
    level_aktif = level_dari_en.get(level_tampil, level_tampil)
    paksa_ulang_kuis = bool(st.session_state.pop("_paksa_ulang_kuis", False))

    if klik_buat_kuis or paksa_ulang_kuis:
        if not materi:
            st.warning(
                _tr(
                    "Klik tombol **Tambahkan sumber** di panel kanan untuk menambahkan 1 sumber belajar.",
                    "Click **Add source** in the right panel to add a study source first.",
                ),
                title=_tr("Belum ada sumber materi aktif", "No active study source"),
                icon=":material/warning:",
            )
        else:
            materi_hash = _hash_teks(materi)
            kunci_k = f"{materi_hash}:{jumlah_soal}:{level_aktif}:{lang}"
            kuis_cache = st.session_state.get("kuis_cache", {})
            entri_k = kuis_cache.get(kunci_k) or (
                kuis_cache.get(f"{materi_hash}:{jumlah_soal}:{level_aktif}") if lang == "id" else None
            )

            if not paksa_ulang_kuis and isinstance(entri_k, dict) and entri_k.get("data"):
                st.session_state["kuis_id"] += 1
                st.session_state["kuis_data"] = deepcopy(entri_k["data"])
                st.session_state["kuis_raw_fallback"] = None
                st.session_state["kuis_jawaban_user"] = _normalisasi_jawaban_kuis(
                    entri_k.get("jawaban_user")
                )
                st.session_state["kuis_sudah_dinilai"] = bool(entri_k.get("sudah_dinilai", False))
                st.session_state["kuis_pengaturan"] = deepcopy(
                    entri_k.get(
                        "pengaturan",
                        {"jumlah": len(entri_k["data"]), "kesulitan": level_aktif, "materi_hash": materi_hash},
                    )
                )
                simpan_sesi_aktif_ke_histori()
                st.toast(
                    _tr("Kuis dimuat dari cache tersimpan (tanpa generate ulang)!", "Quiz loaded from saved cache!"),
                    icon=":material/bolt:",
                )
            elif not api_key:
                st.warning(
                    _tr(
                        "Klik tombol **Pengaturan** di bagian bawah sidebar kiri untuk memasukkan API key.",
                        "Click **Settings** at the bottom of the left sidebar to enter your API key.",
                    ),
                    title=_tr("API key belum diisi", "API key missing"),
                    icon=":material/key:",
                )
            else:
                panduan_kesulitan = {
                    "Mudah": _tr(
                        "Menguji ingatan definisi dasar dan fakta eksplisit dalam materi.",
                        "Tests basic definitions and explicit facts in the material.",
                    ),
                    "Sedang": _tr(
                        "Menguji pemahaman konsep, hubungan sebab-akibat, dan contoh penerapan.",
                        "Tests conceptual understanding, cause-and-effect, and practical examples.",
                    ),
                    "Sulit": _tr(
                        "Menguji analisis mendalam, perbandingan konsep, atau studi kasus berbasis materi.",
                        "Tests deep analysis, concept comparisons, or material-based case scenarios.",
                    ),
                }
                if lang == "en":
                    prompt = f"""Create exactly {jumlah_soal} multiple-choice questions in English at difficulty "{level_tampil}" ({panduan_kesulitan[level_aktif]}) grounded ONLY in the study material below.

Strict rules:
1. Never ask about anything outside the provided material.
2. Return ONLY a valid JSON object without introductory or closing text.
3. Each question must have 4 options ("A", "B", "C", "D"), exactly 1 "jawaban_benar" ("A", "B", "C", or "D"), and a concise "pembahasan" explaining why the answer is right based on the material. All text values (questions, options, explanations) must be in clear English, keeping the exact JSON keys below:
{{
  "soal": [
    {{
      "pertanyaan": "Question text in English",
      "pilihan": {{
        "A": "Option A text",
        "B": "Option B text",
        "C": "Option C text",
        "D": "Option D text"
      }},
      "jawaban_benar": "A",
      "pembahasan": "Brief explanation in English based on the material."
    }}
  ]
}}

STUDY MATERIAL:
\"\"\"
{materi}
\"\"\"
"""
                else:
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
                with st.spinner(
                    _tr(
                        f"Menyusun {jumlah_soal} soal kuis ({level_tampil})…",
                        f"Generating {jumlah_soal} quiz questions ({level_tampil})…",
                    )
                ):
                    sukses, hasil = panggil_ai(
                        prompt=prompt,
                        api_key=api_key,
                        provider_name=provider_name,
                        model_name=model_name,
                        temperature=0.3,
                        json_mode=True,
                    )

                if not sukses:
                    st.error(hasil, title=_tr("Gagal membuat kuis", "Failed to generate quiz"), icon=":material/error:")
                else:
                    daftar_soal, pesan_error_json = bersihkan_dan_parse_json_kuis(hasil)
                    if daftar_soal is None:
                        st.session_state["kuis_raw_fallback"] = hasil
                        st.warning(pesan_error_json, title=_tr("Format kuis perlu diulang", "Quiz format needs retry"), icon=":material/warning:")
                    else:
                        pengaturan_baru = {
                            "jumlah": len(daftar_soal),
                            "kesulitan": level_aktif,
                            "bahasa": lang,
                            "materi_hash": materi_hash,
                        }
                        st.session_state["kuis_id"] += 1
                        st.session_state["kuis_data"] = daftar_soal
                        st.session_state["kuis_raw_fallback"] = None
                        st.session_state["kuis_jawaban_user"] = {}
                        st.session_state["kuis_sudah_dinilai"] = False
                        st.session_state["kuis_pengaturan"] = pengaturan_baru
                        kuis_cache[kunci_k] = {
                            "data": deepcopy(daftar_soal),
                            "jawaban_user": {},
                            "sudah_dinilai": False,
                            "pengaturan": deepcopy(pengaturan_baru),
                        }
                        st.session_state["kuis_cache"] = kuis_cache
                        simpan_sesi_aktif_ke_histori()
                        st.toast(
                            _tr(
                                f"Kuis siap dikerjakan ({len(daftar_soal)} soal · {level_tampil}).",
                                f"Quiz ready ({len(daftar_soal)} questions · {level_tampil}).",
                            ),
                            icon=":material/check_circle:",
                        )

    if st.session_state.get("kuis_raw_fallback"):
        with st.expander(
            _tr("Lihat respons mentah AI (untuk pengecekan)", "Inspect raw AI output"),
            icon=":material/code:",
            expanded=False,
        ):
            st.code(st.session_state["kuis_raw_fallback"][:2000], language="text")

    daftar_kuis = st.session_state.get("kuis_data")
    if not daftar_kuis:
        return

    info_kuis = st.session_state.get("kuis_pengaturan", {})
    kuis_id = st.session_state.get("kuis_id", 0)
    k_lang = info_kuis.get("bahasa") or lang
    kunci_k_aktif = (
        f"{info_kuis.get('materi_hash') or _hash_teks(materi)}:"
        f"{info_kuis.get('jumlah') or len(daftar_kuis)}:{info_kuis.get('kesulitan') or level_aktif}:{k_lang}"
    )
    level_badge = info_kuis.get("kesulitan", "-")
    level_badge_tampil = level_opsi_en.get(level_badge, level_badge) if lang == "en" else level_badge

    with st.container(
        horizontal=True,
        horizontal_alignment="distribute",
        vertical_alignment="center",
    ):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.badge(_tr(f"Kuis #{kuis_id}", f"Quiz #{kuis_id}"), icon=":material/assignment:", color="primary")
            st.badge(f"{len(daftar_kuis)} " + _tr("soal", "questions"), color="blue")
            st.badge(level_badge_tampil, color="orange")
        if st.button(
            _tr("Buat soal baru", "New questions"),
            icon=":material/refresh:",
            type="tertiary",
            key="btn_buat_soal_baru",
            help=_tr("Buat variasi soal kuis baru dari AI", "Generate a fresh set of quiz questions"),
        ):
            st.session_state["_paksa_ulang_kuis"] = True
            st.rerun()

    with st.form(key=f"form_kuis_{kuis_id}", border=True):
        jawaban_terkumpul = {}
        opsi_huruf = ["A", "B", "C", "D"]

        for idx, soal in enumerate(daftar_kuis):
            with st.container(border=True):
                st.markdown(f"**{_tr('Soal', 'Question')} {idx + 1}. {soal['pertanyaan']}**")
                jawaban_tersimpan = st.session_state["kuis_jawaban_user"].get(idx)
                indeks_awal = (
                    opsi_huruf.index(jawaban_tersimpan) if jawaban_tersimpan in opsi_huruf else None
                )

                pilihan_user = st.radio(
                    label=_tr(f"Pilih jawaban soal {idx + 1}", f"Choose answer for question {idx + 1}"),
                    options=opsi_huruf,
                    index=indeks_awal,
                    format_func=lambda huruf, p=soal["pilihan"]: f"{huruf}. {p[huruf]}",
                    key=f"radio_kuis_{kuis_id}_{idx}",
                    label_visibility="collapsed",
                )
                jawaban_terkumpul[idx] = pilihan_user

        submit_kuis = st.form_submit_button(
            _tr("Periksa jawaban & hitung skor", "Check answers & score"),
            icon=":material/check_circle:",
            type="primary",
            width="content",
        )

    if submit_kuis:
        st.session_state["kuis_jawaban_user"] = jawaban_terkumpul
        st.session_state["kuis_sudah_dinilai"] = True
        kuis_cache = st.session_state.get("kuis_cache", {})
        target_entri = kuis_cache.get(kunci_k_aktif) or kuis_cache.get(
            f"{info_kuis.get('materi_hash') or _hash_teks(materi)}:"
            f"{info_kuis.get('jumlah') or len(daftar_kuis)}:{info_kuis.get('kesulitan') or level_aktif}"
        )
        if isinstance(target_entri, dict):
            target_entri["jawaban_user"] = deepcopy(jawaban_terkumpul)
            target_entri["sudah_dinilai"] = True
            st.session_state["kuis_cache"] = kuis_cache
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
                st.subheader(_tr("Hasil evaluasi kuis", "Quiz results"), icon=":material/analytics:")
                if st.button(
                    _tr("Kerjakan ulang kuis ini", "Retake this quiz"),
                    icon=":material/refresh:",
                    key="btn_ulang_kuis",
                ):
                    st.session_state["kuis_id"] += 1
                    st.session_state["kuis_jawaban_user"] = {}
                    st.session_state["kuis_sudah_dinilai"] = False
                    kuis_cache = st.session_state.get("kuis_cache", {})
                    target_entri = kuis_cache.get(kunci_k_aktif) or kuis_cache.get(
                        f"{info_kuis.get('materi_hash') or _hash_teks(materi)}:"
                        f"{info_kuis.get('jumlah') or len(daftar_kuis)}:{info_kuis.get('kesulitan') or level_aktif}"
                    )
                    if isinstance(target_entri, dict):
                        target_entri["jawaban_user"] = {}
                        target_entri["sudah_dinilai"] = False
                        st.session_state["kuis_cache"] = kuis_cache
                    simpan_sesi_aktif_ke_histori()
                    st.rerun()

            m1, m2, m3 = st.columns(3, gap="small")
            m1.metric(_tr("Skor akhir", "Final score"), f"{skor} / 100", border=True)
            m2.metric(_tr("Jawaban benar", "Correct answers"), f"{jumlah_benar} / {total_soal}", border=True)
            m3.metric(_tr("Tingkat kesulitan", "Difficulty"), level_badge_tampil, border=True)

            st.progress(skor / 100)
            if skor >= 80:
                st.success(
                    _tr("Pemahaman kamu terhadap materi sudah sangat baik.", "Great grasp of the material!"),
                    title=_tr("Hasil sangat baik", "Excellent"),
                    icon=":material/emoji_events:",
                )
            elif skor >= 60:
                st.info(
                    _tr(
                        "Tinjau lagi beberapa pembahasan di bawah agar makin siap menghadapi ujian.",
                        "Review a few explanations below to sharpen your readiness.",
                    ),
                    title=_tr("Cukup baik", "Good effort"),
                    icon=":material/thumb_up:",
                )
            else:
                st.warning(
                    _tr(
                        "Baca pembahasan tiap soal di bawah lalu coba ulang kuisnya.",
                        "Read each explanation below and give the quiz another try.",
                    ),
                    title=_tr("Perlu latihan lagi", "Needs more practice"),
                    icon=":material/school:",
                )

        st.subheader(_tr("Pembahasan soal", "Answer explanations"), icon=":material/menu_book:")
        for idx, soal in enumerate(daftar_kuis):
            pilihan_kamu = jawaban_user.get(idx)
            kunci_benar = soal["jawaban_benar"]
            benar = pilihan_kamu == kunci_benar

            with st.container(border=True):
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.markdown(f"**{_tr('Soal', 'Question')} {idx + 1}**")
                    if benar:
                        st.badge(_tr("Benar", "Correct"), icon=":material/check_circle:", color="green")
                    elif pilihan_kamu is None:
                        st.badge(_tr("Belum dijawab", "Unanswered"), icon=":material/help:", color="orange")
                    else:
                        st.badge(_tr("Kurang tepat", "Incorrect"), icon=":material/cancel:", color="red")

                st.markdown(soal["pertanyaan"])
                teks_kamu = (
                    f"{pilihan_kamu}. {soal['pilihan'][pilihan_kamu]}"
                    if pilihan_kamu in soal["pilihan"]
                    else _tr("Belum memilih jawaban", "No answer selected")
                )
                teks_benar = f"{kunci_benar}. {soal['pilihan'][kunci_benar]}"
                st.markdown(
                    f"- **{_tr('Jawaban kamu', 'Your answer')}:** {teks_kamu}\n"
                    f"- **{_tr('Jawaban benar', 'Correct answer')}:** {teks_benar}"
                )
                st.info(soal["pembahasan"], title=_tr("Pembahasan", "Explanation"), icon=":material/lightbulb:")


def render_tab_konsep(
    materi: str, api_key: str, provider_name: str, model_name: str
) -> None:
    """Merender Tab 3: Penjelas konsep sulit dengan pilihan gaya penjelasan dan riwayat sesi."""
    lang = _bahasa_aktif()
    gaya_konsep_en = {
        "Analogi pemula": "Beginner analogy",
        "Langkah demi langkah": "Step by step",
        "Contoh nyata": "Real examples",
    }
    gaya_konsep_dari_en = {v: k for k, v in gaya_konsep_en.items()}

    with st.container(border=True):
        st.subheader(_tr("Penjelas konsep sulit", "Concept explainer"), icon=":material/lightbulb:")
        st.caption(
            _tr(
                "Tanyakan istilah atau topik yang membingungkan dengan gaya penjelasan yang paling cocok untukmu.",
                "Ask about confusing terms or topics using the explanation style that clicks best for you.",
            )
        )

        topik_user = st.text_input(
            _tr("Istilah atau topik yang ingin dipahami", "Term or topic to clarify"),
            placeholder=_tr(
                "Contoh: Apa itu overfitting? atau Jelaskan hukum Newton kedua",
                "Example: What is overfitting? or Explain Newton's second law",
            ),
        )
        opsi_konsep = (
            [gaya_konsep_en[k] for k in gaya_konsep_en]
            if lang == "en"
            else list(gaya_konsep_en.keys())
        )
        gaya_penjelasan = st.segmented_control(
            _tr("Gaya penjelasan", "Explanation style"),
            options=opsi_konsep,
            default=opsi_konsep[0],
            selection_mode="single",
            required=True,
            key=f"gaya_konsep_ctrl_{lang}",
        )

        kolom_toggle, kolom_btn = st.columns([2.5, 1.15], vertical_alignment="center")
        with kolom_toggle:
            pakai_konteks = st.toggle(
                _tr(
                    "Gunakan sumber di panel kanan sebagai konteks utama",
                    "Use the source in the right panel as primary context",
                ),
                value=True,
                help=_tr(
                    "Jika aktif, AI memprioritaskan isi sumber belajar aktif di panel kanan.",
                    "When enabled, AI prioritizes your active study source in the right panel.",
                ),
            )
        with kolom_btn:
            klik_jelaskan = st.button(
                _tr("Jelaskan konsep", "Explain concept"),
                icon=":material/psychology:",
                type="primary",
                width="stretch",
                key="btn_jelaskan_konsep",
            )

    gaya_tampil = gaya_penjelasan or opsi_konsep[0]
    gaya_aktif = gaya_konsep_dari_en.get(gaya_tampil, gaya_tampil)
    req_ulang = st.session_state.pop("_ulang_konsep_req", None)

    if klik_jelaskan or isinstance(req_ulang, dict):
        if isinstance(req_ulang, dict):
            topik_bersih = str(req_ulang.get("topik", "")).strip()
            gaya_pakai = str(req_ulang.get("gaya", gaya_aktif))
            konteks_pakai = bool(req_ulang.get("pakai_konteks", pakai_konteks))
            paksa_ulang_konsep = True
        else:
            topik_bersih = topik_user.strip()
            gaya_pakai = gaya_aktif
            konteks_pakai = pakai_konteks
            paksa_ulang_konsep = False

        if not topik_bersih:
            st.warning(
                _tr(
                    "Tuliskan istilah atau topik yang ingin dijelaskan terlebih dahulu.",
                    "Please enter a term or topic to explain first.",
                ),
                title=_tr("Topik masih kosong", "Topic is empty"),
                icon=":material/warning:",
            )
        elif konteks_pakai and not materi:
            st.warning(
                _tr(
                    "Tambahkan sumber di panel kanan, atau matikan toggle konteks untuk bertanya secara umum.",
                    "Add a source in the right panel, or turn off the context toggle to ask generally.",
                ),
                title=_tr("Sumber konteks belum tersedia", "No context source"),
                icon=":material/warning:",
            )
        else:
            kunci_konsep = (
                f"{topik_bersih.lower()}|{gaya_pakai}|{int(konteks_pakai)}|{lang}|"
                f"{_hash_teks(materi) if konteks_pakai else 'umum'}"
            )
            riwayat_ada = st.session_state.get("riwayat_konsep", [])
            indeks_cache = (
                next((i for i, it in enumerate(riwayat_ada) if it.get("cache_key") == kunci_konsep), None)
                if not paksa_ulang_konsep
                else None
            )

            if indeks_cache is not None:
                item_pulih = riwayat_ada.pop(indeks_cache)
                item_pulih["waktu"] = datetime.now().strftime("%H:%M:%S")
                riwayat_ada.insert(0, item_pulih)
                st.session_state["riwayat_konsep"] = riwayat_ada
                simpan_sesi_aktif_ke_histori()
                st.toast(
                    _tr(
                        "Penjelasan dimuat dari riwayat tersimpan (tanpa generate ulang)!",
                        "Explanation loaded from saved history!",
                    ),
                    icon=":material/bolt:",
                )
            elif not api_key:
                st.warning(
                    _tr(
                        "Klik tombol **Pengaturan** di bagian bawah sidebar kiri untuk memasukkan API key.",
                        "Click **Settings** at the bottom of the left sidebar to enter your API key.",
                    ),
                    title=_tr("API key belum diisi", "API key missing"),
                    icon=":material/key:",
                )
            else:
                instruksi_gaya = {
                    "Analogi pemula": _tr(
                        "Gunakan perumpamaan sehari-hari yang sederhana dan mudah dibayangkan pemula, lalu kaitkan kembali ke definisi konsepnya.",
                        "Use a simple everyday analogy a beginner can picture, then connect it back to the core definition.",
                    ),
                    "Langkah demi langkah": _tr(
                        "Jelaskan secara runtut langkah 1, 2, 3 dari dasar hingga paham alurnya.",
                        "Walk through step 1, 2, 3 from the basics until the full flow clicks.",
                    ),
                    "Contoh nyata": _tr(
                        "Berikan 2 contoh konkret di dunia nyata/studi kasus agar konsep langsung terbayang penerapannya.",
                        "Give 2 concrete real-world examples or case studies showing how it works in practice.",
                    ),
                }

                if lang == "en":
                    if konteks_pakai:
                        blok_konteks = (
                            "Use the STUDY SOURCE below as your primary reference. "
                            "If something goes beyond the source, honestly distinguish what comes from the source vs. general background knowledge.\n\n"
                            f"STUDY SOURCE:\n\"\"\"\n{materi}\n\"\"\""
                        )
                    else:
                        blok_konteks = "Explain using clear, accurate, beginner-friendly general academic knowledge."

                    gaya_en_lbl = gaya_konsep_en.get(gaya_pakai, gaya_pakai)
                    prompt = f"""Student question / topic: "{topik_bersih}"
Requested explanation style: {gaya_en_lbl} ({instruksi_gaya.get(gaya_pakai, instruksi_gaya['Analogi pemula'])})
Language: Clear, structured English.

{blok_konteks}

Use this neat format:
1. **Quick Gist (1-2 sentences)**
2. **Explanation ({gaya_en_lbl})**
3. **Memory Hook (1 key takeaway to remember easily)**
"""
                else:
                    if konteks_pakai:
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
Gaya penjelasan diminta: {gaya_pakai} ({instruksi_gaya.get(gaya_pakai, instruksi_gaya["Analogi pemula"])})
Bahasa: Bahasa Indonesia yang jelas dan terstruktur.

{blok_konteks}

Format jawaban yang rapi:
1. **Inti Singkat (1-2 kalimat)**
2. **Penjelasan ({gaya_pakai})**
3. **Ringkasan Pengingat (1 poin kunci agar mudah dihafal)**
"""
                with st.spinner(_tr("Menyiapkan penjelasan konsep…", "Preparing explanation…")):
                    sukses, hasil = panggil_ai(
                        prompt=prompt,
                        api_key=api_key,
                        provider_name=provider_name,
                        model_name=model_name,
                        temperature=0.4,
                        json_mode=False,
                    )

                if sukses:
                    riwayat_baru = [
                        it for it in st.session_state.get("riwayat_konsep", []) if it.get("cache_key") != kunci_konsep
                    ]
                    riwayat_baru.insert(
                        0,
                        {
                            "topik": topik_bersih,
                            "gaya": gaya_pakai,
                            "pakai_konteks": konteks_pakai,
                            "jawaban": hasil,
                            "waktu": datetime.now().strftime("%H:%M:%S"),
                            "cache_key": kunci_konsep,
                        },
                    )
                    st.session_state["riwayat_konsep"] = riwayat_baru
                    simpan_sesi_aktif_ke_histori()
                    st.toast(_tr("Penjelasan konsep selesai dibuat!", "Explanation ready!"), icon=":material/check_circle:")
                else:
                    st.error(hasil, title=_tr("Gagal menjelaskan konsep", "Failed to explain concept"), icon=":material/error:")

    riwayat = st.session_state.get("riwayat_konsep", [])
    if riwayat:
        st.space("small")
        konfirmasi_hapus_konsep = bool(st.session_state.get("konfirmasi_hapus_konsep", False))
        with st.container(
            horizontal=True,
            horizontal_alignment="distribute",
            vertical_alignment="center",
        ):
            st.subheader(
                _tr(f"Riwayat tanya-jawab sesi ini ({len(riwayat)})", f"Session Q&A history ({len(riwayat)})"),
                icon=":material/forum:",
            )
            if konfirmasi_hapus_konsep:
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.caption(_tr("Hapus semua tanya-jawab?", "Delete all Q&A history?"))
                    if st.button(_tr("Ya, hapus", "Yes, delete"), type="primary", key="btn_ya_hapus_riwayat"):
                        st.session_state["konfirmasi_hapus_konsep"] = False
                        st.session_state["riwayat_konsep"] = []
                        simpan_sesi_aktif_ke_histori()
                        st.rerun()
                    if st.button(_tr("Batal", "Cancel"), type="tertiary", key="btn_batal_hapus_riwayat"):
                        st.session_state["konfirmasi_hapus_konsep"] = False
                        st.rerun()
            else:
                if st.button(
                    _tr("Hapus riwayat", "Clear history"),
                    icon=":material/delete:",
                    type="tertiary",
                    key="btn_hapus_riwayat",
                ):
                    st.session_state["konfirmasi_hapus_konsep"] = True
                    st.rerun()

        for indeks, item in enumerate(riwayat):
            label_konteks = (
                _tr("Konteks sumber", "Source context")
                if item["pakai_konteks"]
                else _tr("Pengetahuan umum", "General knowledge")
            )
            gaya_item_lbl = gaya_konsep_en.get(item["gaya"], item["gaya"]) if lang == "en" else item["gaya"]
            judul_kartu = f"{item['topik']} · {gaya_item_lbl} · {item['waktu']}"
            with st.expander(
                judul_kartu,
                expanded=(indeks == 0),
                icon=":material/chat_bubble_outline:",
            ):
                with st.container(
                    horizontal=True,
                    horizontal_alignment="distribute",
                    vertical_alignment="center",
                ):
                    with st.container(horizontal=True, vertical_alignment="center"):
                        st.badge(gaya_item_lbl, color="primary")
                        st.badge(label_konteks, color="green" if item["pakai_konteks"] else "gray")
                    if st.button(
                        _tr("Jelaskan ulang", "Explain again"),
                        icon=":material/refresh:",
                        type="tertiary",
                        key=f"btn_ulang_konsep_{indeks}",
                    ):
                        st.session_state["_ulang_konsep_req"] = {
                            "topik": item["topik"],
                            "gaya": item["gaya"],
                            "pakai_konteks": item["pakai_konteks"],
                        }
                        st.rerun()
                st.markdown(item["jawaban"])


# ==============================================================================
# FUNGSI UTAMA APLIKASI (3 PANEL)
# ==============================================================================
def main() -> None:
    """Titik masuk utama aplikasi StudyBuddy AI."""
    inisialisasi_session_state()
    is_dark = _apakah_tema_gelap()

    # Panel kiri (auto-hover): histori percakapan & pengaturan penyedia/model
    api_key, provider_terpilih, model_terpilih = render_sidebar(is_dark)

    # Area tengah (belajar) & panel kanan (daftar banyak sumber)
    kolom_utama, kolom_sumber = st.columns([2.55, 1], gap="large")

    with kolom_sumber:
        render_panel_sumber_kanan()

    materi_aktif, terpotong, panjang_asli, jumlah_sumber_aktif = gabungkan_materi_aktif()

    with kolom_utama:
        render_hero_header(is_dark, jumlah_sumber_aktif, len(materi_aktif))

        if jumlah_sumber_aktif == 0:
            with st.container(border=True, key="kartu_mulai_cepat"):
                with st.container(
                    horizontal=True,
                    horizontal_alignment="distribute",
                    vertical_alignment="center",
                ):
                    st.markdown(
                        _tr(
                            "**Mulai dari materi belajarmu.** Unggah PDF, tempel tautan web/YouTube, "
                            "atau masukkan catatan teks.",
                            "**Start with your study material.** Upload a PDF, paste a web/YouTube link, "
                            "or add text notes.",
                        )
                    )
                    if st.button(
                        _tr("Tambahkan sumber", "Add source"),
                        icon=":material/add:",
                        type="primary",
                        key="btn_tambah_sumber_utama",
                    ):
                        tampilkan_dialog_sumber()
        elif terpotong:
            st.warning(
                _tr(
                    f"Sumber aktif cukup panjang ({_format_angka_id(panjang_asli)} karakter). "
                    f"Demi kestabilan batas token gratis, sistem memotong aman hingga {_format_angka_id(len(materi_aktif))} karakter.",
                    f"Active source is quite long ({_format_angka_id(panjang_asli)} characters). "
                    f"To stay within free token limits, the app safely trims it to {_format_angka_id(len(materi_aktif))} characters.",
                ),
                title=_tr("Pemotongan teks aman aktif", "Safe text trimming active"),
                icon=":material/content_cut:",
            )

        tab1, tab2, tab3 = st.tabs(
            [
                f":material/description: {_tr('Ringkasan catatan', 'Study summary')}",
                f":material/quiz: {_tr('Kuis latihan', 'Practice quiz')}",
                f":material/lightbulb: {_tr('Penjelas konsep', 'Concept explainer')}",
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
