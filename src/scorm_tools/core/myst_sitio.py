"""Lectura de un sitio MyST (`myst.yml`): título, idioma e índice de páginas.

El índice sigue a `project.toc` de mystmd (entradas `file`, `title`, `children`, `pattern` y
`url`). Sin `toc`, se recorren los `.md` del sitio como hace mystmd: `index.md` o `README.md`
primero y una carpeta por grupo.
"""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ARCHIVO_CONFIG = "myst.yml"
_IGNORADOS = {"_build", "node_modules", "__pycache__", "site-packages"}
_PORTADAS = ("index.md", "readme.md")
_FRONTMATTER = re.compile(r"\A---[ \t]*\n(.*?\n)---[ \t]*\n", re.S)
_TITULO_MD = re.compile(r"^#[ \t]+(.+?)[ \t]*#*[ \t]*$", re.M)


@dataclass
class PaginaMyst:
    """Un nodo del índice: una página (`archivo`) o un grupo sin página propia."""

    titulo: str
    archivo: Path | None = None
    hijos: list[PaginaMyst] = field(default_factory=list)

    def paginas(self) -> list[PaginaMyst]:
        """Este nodo (si tiene página) y todos sus descendientes con página, en orden."""
        salida = [self] if self.archivo else []
        for hijo in self.hijos:
            salida.extend(hijo.paginas())
        return salida


@dataclass
class SitioMyst:
    raiz: Path
    titulo: str
    idioma: str
    indice: list[PaginaMyst]

    def paginas(self) -> list[PaginaMyst]:
        salida: list[PaginaMyst] = []
        for nodo in self.indice:
            salida.extend(nodo.paginas())
        return salida


def leer_frontmatter(texto: str) -> dict[str, Any]:
    m = _FRONTMATTER.match(texto)
    if not m:
        return {}
    try:
        datos = yaml.safe_load(m.group(1))
    except yaml.YAMLError:
        return {}
    return datos if isinstance(datos, dict) else {}


def titulo_de_pagina(archivo: Path) -> str:
    """`title` del frontmatter, si no el primer `# encabezado`, si no el nombre del archivo."""
    try:
        texto = archivo.read_text(encoding="utf-8", errors="replace")
    except OSError:
        texto = ""
    titulo = leer_frontmatter(texto).get("title")
    if titulo:
        return str(titulo).strip()
    cuerpo = _FRONTMATTER.sub("", texto, count=1)
    # Los `#` dentro de un bloque de código no son encabezados.
    cuerpo = re.sub(r"^(```|~~~).*?^\1", "", cuerpo, flags=re.S | re.M)
    m = _TITULO_MD.search(cuerpo)
    if m:
        return m.group(1).strip()
    return archivo.stem.replace("_", " ").replace("-", " ").strip().capitalize() or archivo.name


def _excluido(rel: str, patrones: list[str]) -> bool:
    return any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(rel, p.rstrip("/") + "/*") for p in patrones)


def _entrada_toc(raiz: Path, entrada: Any, avisos: list[str], vistos: set[Path]) -> list[PaginaMyst]:
    if not isinstance(entrada, dict):
        avisos.append(f"entrada del índice que no es un mapa: {entrada!r}")
        return []
    hijos: list[PaginaMyst] = []
    for hijo in entrada.get("children") or []:
        hijos.extend(_entrada_toc(raiz, hijo, avisos, vistos))

    if "file" in entrada:
        archivo = (raiz / str(entrada["file"])).resolve()
        if not archivo.is_file():
            avisos.append(f"el índice nombra {entrada['file']}, que no existe: se omite")
            return hijos
        if archivo.suffix.lower() != ".md":
            avisos.append(f"{entrada['file']}: solo se convierten páginas Markdown; se omite")
            return hijos
        vistos.add(archivo)
        titulo = str(entrada.get("title") or titulo_de_pagina(archivo))
        return [PaginaMyst(titulo=titulo, archivo=archivo, hijos=hijos)]
    if "pattern" in entrada:
        encontradas = sorted(p.resolve() for p in raiz.glob(str(entrada["pattern"])) if p.suffix.lower() == ".md")
        paginas = [PaginaMyst(titulo=titulo_de_pagina(p), archivo=p) for p in encontradas if p not in vistos]
        vistos.update(encontradas)
        return paginas + hijos
    if "url" in entrada:
        avisos.append(f"el enlace externo del índice «{entrada.get('title') or entrada['url']}» no entra en el paquete")
        return hijos
    if "title" in entrada:
        if not hijos:
            avisos.append(f"el grupo «{entrada['title']}» del índice no tiene páginas: se omite")
            return []
        return [PaginaMyst(titulo=str(entrada["title"]), hijos=hijos)]
    avisos.append(f"entrada del índice sin file, pattern, url ni title: {entrada!r}")
    return hijos


def _indice_por_carpetas(raiz: Path, carpeta: Path, excluir: list[str]) -> list[PaginaMyst]:
    archivos: list[Path] = []
    carpetas: list[Path] = []
    for p in sorted(carpeta.iterdir(), key=lambda x: x.name.lower()):
        if p.name.startswith((".", "_")) or p.name in _IGNORADOS:
            continue
        rel = p.relative_to(raiz).as_posix()
        if _excluido(rel, excluir):
            continue
        if p.is_dir():
            carpetas.append(p)
        elif p.suffix.lower() == ".md":
            archivos.append(p)
    archivos.sort(key=lambda p: (p.name.lower() not in _PORTADAS, p.name.lower()))
    nodos = [PaginaMyst(titulo=titulo_de_pagina(p), archivo=p.resolve()) for p in archivos]
    for sub in carpetas:
        hijos = _indice_por_carpetas(raiz, sub, excluir)
        if not hijos:
            continue
        if hijos[0].archivo and hijos[0].archivo.name.lower() in _PORTADAS:
            portada = hijos[0]
            portada.hijos.extend(hijos[1:])
            nodos.append(portada)
        else:
            nodos.append(PaginaMyst(titulo=sub.name.replace("_", " ").replace("-", " ").capitalize(), hijos=hijos))
    return nodos


def cargar_sitio(raiz: Path, avisos: list[str]) -> SitioMyst:
    """Lee `myst.yml` (si existe) y arma el índice de páginas del sitio."""
    raiz = raiz.resolve()
    if not raiz.is_dir():
        raise FileNotFoundError(f"No existe el directorio del sitio MyST: {raiz}")
    config: dict[str, Any] = {}
    archivo_config = raiz / ARCHIVO_CONFIG
    if archivo_config.is_file():
        try:
            config = yaml.safe_load(archivo_config.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise ValueError(f"{ARCHIVO_CONFIG} no es YAML válido: {exc}") from exc
        if not isinstance(config, dict):
            raise ValueError(f"{ARCHIVO_CONFIG} tiene que ser un mapa (version, project, site)")
    else:
        avisos.append(f"{raiz} no tiene {ARCHIVO_CONFIG}: se toman todos los .md del directorio")

    proyecto = config.get("project") or {}
    if not isinstance(proyecto, dict):
        proyecto = {}
    excluir = proyecto.get("exclude") or []
    if isinstance(excluir, str):
        excluir = [excluir]

    toc = proyecto.get("toc")
    if toc:
        vistos: set[Path] = set()
        indice: list[PaginaMyst] = []
        for entrada in toc:
            indice.extend(_entrada_toc(raiz, entrada, avisos, vistos))
    else:
        indice = _indice_por_carpetas(raiz, raiz, [str(e) for e in excluir])

    paginas = [n for nodo in indice for n in nodo.paginas()]
    if not paginas:
        raise ValueError(f"El sitio MyST de {raiz} no tiene páginas Markdown para convertir.")

    titulo = str(proyecto.get("title") or (config.get("site") or {}).get("title") or paginas[0].titulo)
    idioma = str(proyecto.get("language") or "es")
    return SitioMyst(raiz=raiz, titulo=titulo, idioma=idioma, indice=indice)
