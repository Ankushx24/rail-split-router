"""Day 5 tests for CORS_ORIGINS env parsing and deployment configuration safety."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import parse_cors_origins


def test_parse_cors_origins_defaults_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    assert parse_cors_origins() == ["http://localhost:5173", "http://127.0.0.1:5173"]


def test_parse_cors_origins_trims_trailing_slashes_and_rejects_wildcard() -> None:
    raw = " https://rail-demo.vercel.app/ , *, http://localhost:5173 , "
    assert parse_cors_origins(raw) == [
        "https://rail-demo.vercel.app",
        "http://localhost:5173",
    ]


def test_parse_cors_origins_empty_or_wildcard_only_falls_back_to_default() -> None:
    assert parse_cors_origins("   , * , ") == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
