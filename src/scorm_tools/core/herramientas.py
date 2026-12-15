"""Ubicación de los ejecutables del ecosistema que scorm-tools invoca (dibu, idkfa, voight)."""

from __future__ import annotations

import os
import shutil


def binario(nombre: str) -> str | None:
    """Ruta del ejecutable `nombre`; `SCORM_TOOLS_<NOMBRE>` la fija (vacía, lo desactiva)."""
    variable = f"SCORM_TOOLS_{nombre.upper()}"
    if variable in os.environ:
        return os.environ[variable] or None
    return shutil.which(nombre)
