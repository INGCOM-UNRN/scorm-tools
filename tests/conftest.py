"""Fixtures compartidas de los tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from sitio_myst import crear_sitio


@pytest.fixture
def sin_herramientas(monkeypatch):
    """Sin dibu, idkfa ni voight: SCORM_TOOLS_<NOMBRE> vacía los desactiva."""
    for nombre in ("DIBU", "IDKFA", "VOIGHT"):
        monkeypatch.setenv(f"SCORM_TOOLS_{nombre}", "")


@pytest.fixture
def sitio(tmp_path) -> Path:
    return crear_sitio(tmp_path)
