#!/usr/bin/env python3
"""Peluncur pengujian: python3 field_test.py, konfigurasi di field_test/settings.json."""

import os
from pathlib import Path
import runpy
import sys


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    venv = root / "venv"
    python = venv / "bin" / "python"
    # Gunakan dependensi proyek yang sudah tersedia, termasuk saat dipanggil python3 sistem.
    if python.is_file() and Path(sys.prefix).resolve() != venv.resolve():
        os.execv(str(python), [str(python), str(Path(__file__).resolve()), *sys.argv[1:]])
    sys.path.insert(0, str(root / "field_test"))
    runpy.run_path(str(root / "field_test" / "field_test.py"), run_name="__main__")
