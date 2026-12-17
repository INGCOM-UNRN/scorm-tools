"""Ubicación de los ejecutables del ecosistema que scorm-tools invoca (dibu, idkfa, voight)."""

from __future__ import annotations

import difflib
import os
import shutil
from collections.abc import Iterable


def binario(nombre: str) -> str | None:
    """Ruta del ejecutable `nombre`; `SCORM_TOOLS_<NOMBRE>` la fija (vacía, lo desactiva)."""
    variable = f"SCORM_TOOLS_{nombre.upper()}"
    if variable in os.environ:
        return os.environ[variable] or None
    return shutil.which(nombre)


def sugerir(nombre: str, candidatos: Iterable[str], formato: str = "{}") -> str:
    """« (¿quisiste decir X?)» con el candidato más parecido a `nombre`, o "" si ninguno se le parece."""
    parecidos = difflib.get_close_matches(nombre, sorted(set(candidatos)), n=1, cutoff=0.7)
    return f" (¿quisiste decir {formato.format(parecidos[0])}?)" if parecidos else ""
