"""Vista previa de un curso con un LMS simulado (`scorm-tools preview`).

Sirve el contenido del curso en un servidor local y, en `/__preview/`, una página que hace de
LMS: el índice de la organización, el SCO en un iframe, el estado de cada SCO (completitud,
aprobación, nota) y las llamadas al API. El LMS simulado vive en el navegador
(`preview_assets/preview.js`): este módulo lee el manifiesto y sirve los archivos.
"""

from __future__ import annotations

import json
import tempfile
import zipfile
from dataclasses import dataclass, field
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import quote

from lxml import etree

PREFIJO = "/__preview/"
_ASSETS = {"": ("preview.html", "text/html"), "preview.js": ("preview.js", "text/javascript"),
           "preview.css": ("preview.css", "text/css")}


class PreviewError(Exception):
    """El curso no se puede mostrar (no hay manifiesto, el zip está roto, …)."""


def _local(elemento: etree._Element) -> str:
    return etree.QName(elemento).localname if isinstance(elemento.tag, str) else ""


def _hijos(elemento: etree._Element, nombre: str) -> list[etree._Element]:
    return [h for h in elemento if _local(h) == nombre]


def _texto(elemento: etree._Element, nombre: str) -> str | None:
    for h in _hijos(elemento, nombre):
        return (h.text or "").strip()
    return None


def _mastery(item: etree._Element) -> float | None:
    """Nota para aprobar, de 0 a 100: masteryscore (1.2) o minNormalizedMeasure (2004)."""
    masteryscore = _texto(item, "masteryscore")
    if masteryscore:
        try:
            return float(masteryscore)
        except ValueError:
            return None
    for secuencia in _hijos(item, "sequencing"):
        for objetivos in _hijos(secuencia, "objectives"):
            for primario in _hijos(objetivos, "primaryObjective"):
                if primario.get("satisfiedByMeasure") != "true":
                    continue
                medida = _texto(primario, "minNormalizedMeasure")
                try:
                    return round(float(medida) * 100, 2) if medida else None
                except ValueError:
                    return None
    return None


def leer_manifiesto(xml: bytes) -> dict[str, Any]:
    """La organización por omisión, con el href de lanzamiento de cada item (xml:base incluido)."""
    try:
        raiz = etree.fromstring(xml)
    except etree.XMLSyntaxError as exc:
        raise PreviewError(f"imsmanifest.xml no es XML válido: {exc}") from exc
    esquema = " ".join(t.text or "" for t in raiz.iter() if _local(t) == "schemaversion")
    version = "1.2" if "1.2" in esquema else "2004"
    base_xml = "{http://www.w3.org/XML/1998/namespace}base"

    recursos: dict[str, str] = {}
    for grupo in _hijos(raiz, "resources"):
        base = grupo.get(base_xml, "")
        for recurso in _hijos(grupo, "resource"):
            if recurso.get("href"):
                recursos[recurso.get("identifier", "")] = base + recurso.get(base_xml, "") + recurso.get("href", "")

    organizaciones = [o for g in _hijos(raiz, "organizations") for o in _hijos(g, "organization")]
    if not organizaciones:
        raise PreviewError("el manifiesto no tiene ninguna <organization>")
    por_omision = next((g.get("default") for g in _hijos(raiz, "organizations")), None)
    organizacion = next((o for o in organizaciones if o.get("identifier") == por_omision), organizaciones[0])

    def items(nodo: etree._Element) -> list[dict[str, Any]]:
        salida = []
        for item in _hijos(nodo, "item"):
            href = recursos.get(item.get("identifierref", ""))
            if href and item.get("parameters"):
                href += item.get("parameters", "")
            salida.append({
                "id": item.get("identifier", ""),
                "titulo": _texto(item, "title") or item.get("identifier", ""),
                "href": href,
                "mastery": _mastery(item),
                "hijos": items(item),
            })
        return salida

    return {
        "titulo": _texto(organizacion, "title") or _texto(raiz, "title") or "Curso",
        "identificador": raiz.get("identifier", "curso"),
        "version": version,
        "items": items(organizacion),
    }


@dataclass
class CursoPreview:
    """Lo que se sirve: la carpeta con el contenido y la organización ya leída."""

    contenido: Path
    curso: dict[str, Any]
    _temporal: tempfile.TemporaryDirectory[str] | None = field(default=None, repr=False)

    def cerrar(self) -> None:
        if self._temporal is not None:
            self._temporal.cleanup()


def preparar(ruta: Path) -> CursoPreview:
    """Un .zip (se extrae a una carpeta temporal), una carpeta con imsmanifest.xml o con scorm.yaml."""
    if ruta.is_file() and ruta.suffix.lower() == ".zip":
        temporal = tempfile.TemporaryDirectory(prefix="scorm-preview-")
        try:
            with zipfile.ZipFile(ruta) as zf:
                zf.extractall(temporal.name)
        except zipfile.BadZipFile as exc:
            temporal.cleanup()
            raise PreviewError(f"{ruta} no es un .zip válido") from exc
        destino = Path(temporal.name)
        manifiesto = destino / "imsmanifest.xml"
        if not manifiesto.is_file():
            temporal.cleanup()
            raise PreviewError(f"{ruta} no tiene imsmanifest.xml en la raíz")
        return CursoPreview(destino, leer_manifiesto(manifiesto.read_bytes()), temporal)
    if ruta.is_file():
        ruta = ruta.parent
    manifiesto = ruta / "imsmanifest.xml"
    if manifiesto.is_file():
        return CursoPreview(ruta, leer_manifiesto(manifiesto.read_bytes()))
    if (ruta / "scorm.yaml").is_file():
        # Un curso sin armar: el manifiesto que generaría `build`, sin escribirlo.
        from .descriptor import load_course
        from .manifest import render_manifest

        return CursoPreview(ruta, leer_manifiesto(render_manifest(load_course(ruta / "scorm.yaml")).encode("utf-8")))
    raise PreviewError(f"{ruta} no tiene imsmanifest.xml ni scorm.yaml")


class _Manejador(SimpleHTTPRequestHandler):
    """El contenido del curso en la raíz; la página del LMS simulado en /__preview/."""

    curso: dict[str, Any] = {}

    def end_headers(self) -> None:
        # Sin caché: al volver a generar el curso, recargar muestra lo nuevo.
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - firma de la clase base
        pass

    def do_GET(self) -> None:  # noqa: N802 - nombre de la clase base
        ruta = self.path.split("?", 1)[0]
        if ruta == "/":
            self.send_response(HTTPStatus.FOUND)
            self.send_header("Location", PREFIJO)
            self.end_headers()
            return
        if ruta == PREFIJO + "curso.json":
            self._enviar(json.dumps(self.curso, ensure_ascii=False).encode("utf-8"), "application/json")
            return
        if ruta.startswith(PREFIJO) and ruta[len(PREFIJO):] in _ASSETS:
            nombre, tipo = _ASSETS[ruta[len(PREFIJO):]]
            activo = resources.files("scorm_tools.preview_assets").joinpath(nombre)
            self._enviar(activo.read_bytes(), tipo)
            return
        super().do_GET()

    def _enviar(self, cuerpo: bytes, tipo: str) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{tipo}; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)


def crear_servidor(curso: CursoPreview, puerto: int = 8000, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    """El servidor, sin arrancar. Con el puerto ocupado prueba los siguientes (0: uno libre)."""
    manejador = type("Manejador", (_Manejador,), {"curso": curso.curso})
    fabrica = partial(manejador, directory=str(curso.contenido))
    ultimo: OSError | None = None
    for intento in [puerto] if puerto == 0 else range(puerto, puerto + 20):
        try:
            return ThreadingHTTPServer((host, intento), fabrica)
        except OSError as exc:
            ultimo = exc
    raise PreviewError(f"no hay un puerto libre desde el {puerto}: {ultimo}")


def url_de(servidor: ThreadingHTTPServer) -> str:
    host, puerto = servidor.server_address[:2]
    return f"http://{host if isinstance(host, str) else host.decode()}:{puerto}{quote(PREFIJO)}"


__all__ = ["CursoPreview", "PreviewError", "crear_servidor", "leer_manifiesto", "preparar", "url_de"]
