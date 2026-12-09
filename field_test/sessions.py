"""Temukan sesi dari pengaturan tersimpan; penamaan singkat tidak bergantung cwd."""

import time
from pathlib import Path

from common import read_json

ROOT = Path(__file__).resolve().parent


def data_directory():
    settings = read_json(ROOT / "settings.json")
    path = Path(settings.get("outdir", "data")).expanduser()
    return (path if path.is_absolute() else ROOT / path).resolve()


def session_directories(root=None):
    root = Path(root) if root is not None else data_directory()
    if not root.is_dir():
        return []
    return sorted((p for p in root.iterdir() if p.is_dir() and (p / "metadata.json").is_file()),
                  key=lambda p: p.name, reverse=True)


def is_active(directory):
    """Snapshot segar pada boot yang sama; folder tanpa summary saja belum cukup."""
    directory = Path(directory)
    if (directory / "summary.json").exists():
        return False
    try:
        from record import boot_id
        meta = read_json(directory / "metadata.json")
        if meta.get("boot_id") != boot_id():
            return False
        elapsed = time.monotonic() - float(meta["start_monotonic"])
        snapshot = directory / "live.json"
        observed = float(read_json(snapshot)["elapsed_s"]) if snapshot.exists() else 0.0
        return 0 <= elapsed - observed <= 10
    except (OSError, ValueError, KeyError, TypeError):
        return False


def resolve_session(value=None, root=None):
    root = Path(root) if root is not None else data_directory()
    if value is None or str(value) == "active":
        active = [p for p in session_directories(root) if is_active(p)]
        if not active:
            raise ValueError("Tidak ada sesi aktif. Jalankan recorder di terminal pertama. "
                             "Lihat sesi tersimpan: python3 field_test.py sessions")
        if len(active) > 1:
            raise ValueError("Ada beberapa sesi aktif; pilih ID sesi: " + ", ".join(p.name for p in active))
        return active[0].resolve()
    if str(value) == "latest":
        entries = session_directories(root)
        if not entries:
            raise ValueError("Belum ada sesi tersimpan")
        return entries[0].resolve()
    path = Path(value).expanduser()
    # Path eksplisit lama tetap didukung; ID tunggal ditafsirkan relatif folder data.
    if (path / "metadata.json").is_file():
        return path.resolve()
    if len(path.parts) == 1 and (root / path / "metadata.json").is_file():
        return (root / path).resolve()
    raise ValueError(f"Sesi tidak ditemukan: {value}. Gunakan ID sesi atau path folder sesi.")


def run(args):
    entries = session_directories()[:args.limit]
    if not entries:
        print("Belum ada sesi tersimpan.")
        return 0
    print("ID SESI                     STATUS             MULAI")
    for directory in entries:
        meta = read_json(directory / "metadata.json")
        status = "SELESAI" if (directory / "summary.json").exists() else (
            "AKTIF" if is_active(directory) else "TIDAK AKTIF")
        print(f"{directory.name:<27} {status:<18} {meta.get('started_at', '-')}")
    print("Mark: python3 field_test.py mark ID_SESI")
    print("Sesi terbaru: latest | Sesi sedang direkam: active (default mark)")
    return 0
