"""Librerías de terceros que una página de from-myst puede necesitar: MathJax y mermaid.

En línea se cargan desde la CDN. Con `--offline` van dentro del paquete: se bajan una vez a la
caché del usuario (`$XDG_CACHE_HOME/scorm-tools/vendor`, por omisión `~/.cache/...`), con la
versión fija y verificadas por SHA-256. `SCORM_TOOLS_MATHJAX` y `SCORM_TOOLS_MERMAID` apuntan a
un archivo local en su lugar, para una máquina sin red.
"""

from __future__ import annotations

import hashlib
import os
import urllib.request
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Libreria:
    nombre: str
    version: str
    url: str  # la que se descarga para el paquete (y se usa en línea, salvo `cdn`)
    sha256: str
    archivo: str  # ruta dentro del paquete
    cdn: str = ""  # en línea, si conviene otra variante

    @property
    def en_linea(self) -> str:
        return self.cdn or self.url

    @property
    def variable(self) -> str:
        return f"SCORM_TOOLS_{self.nombre.upper()}"


# tex-svg lleva las fuentes dentro (tex-chtml las pide a la CDN): es la que funciona sin red.
MATHJAX = Libreria(
    "mathjax", "3.2.2", "https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-svg.js",
    "d4295dc33744836935c1399feece5159577b34c5c8ffb9f1c6324cd82e03a882",
    "vendor/mathjax-3.2.2/tex-svg.js",
    cdn="https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-chtml.js",
)
# La versión UMD: un módulo ES no se puede cargar desde file:// ni desde algunos LMS.
MERMAID = Libreria(
    "mermaid", "11.4.1", "https://cdn.jsdelivr.net/npm/mermaid@11.4.1/dist/mermaid.min.js",
    "a43bc1afd446f9c4cc66ac5dd45d02e8d65e26fc5344ec0ef787f88d6ddb6f9e",
    "vendor/mermaid-11.4.1/mermaid.min.js",
)


def carpeta_cache() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "scorm-tools" / "vendor"


def _descargar(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as respuesta:  # noqa: S310 - URL fija de la CDN
        datos: bytes = respuesta.read()
        return datos


def obtener(lib: Libreria, notas: list[str]) -> bytes:
    """El archivo de la librería: el local de SCORM_TOOLS_<NOMBRE>, el de la caché o uno descargado.

    Un archivo local con otra versión se usa igual, con una nota; lo descargado tiene que
    coincidir con el SHA-256 fijado. Sin red ni archivo local, ValueError explica qué hacer.
    """
    local = os.environ.get(lib.variable)
    if local:
        datos = Path(local).read_bytes()
        if hashlib.sha256(datos).hexdigest() != lib.sha256:
            notas.append(f"{lib.nombre}: se incluye {local} ({lib.variable}), que no es la versión "
                         f"verificada {lib.version}")
        return datos
    copia = carpeta_cache() / f"{lib.nombre}-{lib.version}.js"
    if copia.is_file():
        datos = copia.read_bytes()
        if hashlib.sha256(datos).hexdigest() == lib.sha256:
            return datos
    try:
        datos = _descargar(lib.url)
    except OSError as exc:
        raise ValueError(
            f"--offline necesita {lib.nombre} {lib.version} y no se pudo descargar ({exc}); "
            f"bajá {lib.url} y pasalo con {lib.variable}=<archivo>"
        ) from exc
    if hashlib.sha256(datos).hexdigest() != lib.sha256:
        raise ValueError(f"{lib.url} no coincide con el SHA-256 esperado: no se incluye")
    try:
        copia.parent.mkdir(parents=True, exist_ok=True)
        copia.write_bytes(datos)
    except OSError:
        pass  # sin caché se vuelve a bajar la próxima vez
    return datos
