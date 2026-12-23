"""Loads a fixed allow-list of settings from .env files into os.environ.

Never overrides a variable that is already set and never prints values.
(Gemini settings are loaded separately by ml_engine/explanation_engine.py.)
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import dotenv_values

_BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
ENV_FILES = (_BACKEND_DIR / ".env", _BACKEND_DIR.parent / ".env")

ALLOWED_KEYS = (
    "SUPABASE_URL",
    "SUPABASE_ANON_KEY",          # publishable key; the same one the frontend uses
    "SUPABASE_SERVICE_ROLE_KEY",  # secret key: server-side only
    "QR_YOLO_ONNX",
    "QR_YOLO_CONF",
    "QR_YOLO_PAD",
    "NPTEL_OFFICIAL_LOOKUP",
    "NPTEL_TAMPER_ONNX",
    "HSC_TAMPER_ONNX",
)


def load_env_settings(paths=ENV_FILES, keys=ALLOWED_KEYS) -> None:
    for path in paths:
        if not Path(path).is_file():
            continue
        try:
            values = dotenv_values(path, encoding="utf-8-sig")
        except Exception as e:
            print(f"Could not read {Path(path).name}: {type(e).__name__}")
            continue
        for key in keys:
            if values.get(key):
                os.environ.setdefault(key, values[key])
