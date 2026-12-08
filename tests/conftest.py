"""Menyiapkan jalur import dan pengaturan Django untuk pytest."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "ml"))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "ml.dev_settings")

import django # noqa: E402

django.setup()