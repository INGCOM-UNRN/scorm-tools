"""Integración con MyST: from-myst (un sitio MyST → un curso SCORM con un SCO por página)."""

from __future__ import annotations

import html
import json
import shutil
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

import yaml

from .models import Course, Item, Organization, Resource, ScormVersion
from .myst_render import CARPETA_DIAGRAMAS, ConversorMyst, EstadoPagina, slug
from .myst_sitio import PaginaMyst, SitioMyst, cargar_sitio, leer_frontmatter

RECURSO_COMUN = "RES-MYST-COMUN"
ARCHIVOS_COMUNES = ("myst-scorm.js", "myst-scorm.css")
MATHJAX = "https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-chtml.js"


@dataclass
class ResultadoMyst:
    course: Course
    paginas: int
    actividades: int
    evaluables: int
    diagramas: int


def _ident(texto: str, usados: set[str], prefijo: str) -> str:
    base = slug(texto).upper() or "PAGINA"
    ident, n = f"{prefijo}-{base}", 1
    while ident in usados:
        n += 1
        ident = f"{prefijo}-{base}-{n}"
    usados.add(ident)
    return ident


def _pagina_html(sitio: SitioMyst, titulo: str, migas: list[str], cuerpo: str, estado: EstadoPagina,
                 aprobacion: int) -> str:
    raiz = ConversorMyst.relativa(estado, ".")
    prefijo = "" if raiz == "." else raiz + "/"
    datos = json.dumps({"aprobacion": aprobacion, "actividades": [a.a_json() for a in estado.actividades]},
                       ensure_ascii=False).replace("</", "<\\/")
    mathjax = ""
    if estado.matematica:
        mathjax = (
            '<script>window.MathJax = {tex: {inlineMath: [["\\\\(", "\\\\)"]], '
            'displayMath: [["\\\\[", "\\\\]"]]}};</script>\n'
            f'<script async src="{MATHJAX}"></script>\n'
        )
    encabezado = ""
    if not estado.tiene_h1:
        subtitulo = leer_frontmatter(estado.archivo.read_text(encoding="utf-8", errors="replace")).get("subtitle")
        encabezado = f"<h1>{html.escape(titulo)}</h1>\n" + (
            f'<p class="subtitulo">{html.escape(str(subtitulo))}</p>\n' if subtitulo else "")
    camino = " › ".join(html.escape(m) for m in migas)
    return f"""<!DOCTYPE html>
<html lang="{html.escape(sitio.idioma)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(titulo)} · {html.escape(sitio.titulo)}</title>
<link rel="stylesheet" href="{prefijo}myst-scorm.css">
{mathjax}</head>
<body>
<header class="sitio"><p class="sitio-titulo">{html.escape(sitio.titulo)}</p>{f'<p class="migas">{camino}</p>' if camino else ''}</header>
<main id="contenido">
{encabezado}{cuerpo}</main>
<script type="application/json" id="scorm-pagina">{datos}</script>
<script src="{prefijo}myst-scorm.js"></script>
</body>
</html>
"""


def _item_a_dict(item: Item) -> dict[str, Any]:
    datos: dict[str, Any] = {"identifier": item.identifier, "title": item.title}
    if item.resource_identifier:
        datos["resource"] = item.resource_identifier
    if item.mastery_score is not None:
        datos["mastery_score"] = item.mastery_score
    if item.children:
        datos["children"] = [_item_a_dict(h) for h in item.children]
    return datos


def _course_a_dict(course: Course) -> dict[str, Any]:
    return {
        "identifier": course.identifier,
        "title": course.title,
        "version": course.version.value,
        "description": course.description,
        "organizations": [
            {"identifier": org.identifier, "title": org.title, "items": [_item_a_dict(i) for i in org.items]}
            for org in course.organizations
        ],
        "resources": [
            {"identifier": r.identifier, "href": r.href, "type": r.scorm_type, "files": r.files,
             **({"dependencies": r.dependencies} if r.dependencies else {})}
            for r in course.resources
        ],
    }


def myst_to_scorm(
    sitio_dir: Path,
    target_dir: Path,
    version: ScormVersion = ScormVersion.SCORM_2004_4ED,
    titulo: str | None = None,
    aprobacion: int = 70,
    bancos_deckard: list[Path] | None = None,
    tema_dibu: str | None = None,
    variantes_idkfa: int = 1,
    avisos: list[str] | None = None,
) -> ResultadoMyst:
    """Convierte un sitio MyST en un curso SCORM: un SCO por página del índice de `myst.yml`.

    Las páginas con actividades evaluables (`{voight}`, `{idkfa}`) informan la nota y el
    aprobado según `aprobacion`; las de ejercicios (`{deckard}`), la completitud; las demás
    quedan completas al abrirlas. Los diagramas `{dibu}` se dibujan como SVG dentro del paquete.
    """
    if avisos is None:
        avisos = []
    if not 0 <= aprobacion <= 100:
        raise ValueError("la nota de aprobación va de 0 a 100")
    sitio = cargar_sitio(sitio_dir, avisos)
    if titulo:
        sitio.titulo = titulo
    conversor = ConversorMyst(sitio, avisos, bancos_deckard, tema_dibu, variantes_idkfa)

    renderizadas: list[tuple[PaginaMyst, list[str], str, EstadoPagina]] = []

    def recorrer(nodos: list[PaginaMyst], migas: list[str]) -> None:
        for nodo in nodos:
            if nodo.archivo:
                cuerpo, estado = conversor.renderizar(nodo.archivo)
                renderizadas.append((nodo, migas, cuerpo, estado))
            recorrer(nodo.hijos, migas + [nodo.titulo])

    recorrer(sitio.indice, [])

    target_dir.mkdir(parents=True, exist_ok=True)
    svgs = conversor.lote_dibu.dibujar()
    dibujados = 0
    for clave, svg in svgs.items():
        if isinstance(svg, str):
            destino = target_dir / CARPETA_DIAGRAMAS / f"dibu-{clave}.svg"
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(svg, encoding="utf-8")
            dibujados += 1

    usados: set[str] = set()
    recursos: list[Resource] = [
        Resource(identifier=RECURSO_COMUN, href=ARCHIVOS_COMUNES[0], files=list(ARCHIVOS_COMUNES), scorm_type="asset")
    ]
    recurso_de: dict[Path, str] = {}
    total_actividades = total_evaluables = sin_dibu = 0
    for nodo, migas, cuerpo, estado in renderizadas:
        avisados: set[str] = set()
        for marca, clave, ok, fallo in estado.diagramas:
            resultado = svgs.get(clave)
            if isinstance(resultado, str):
                cuerpo = cuerpo.replace(marca, ok)
                estado.recursos.add(f"{CARPETA_DIAGRAMAS}/dibu-{clave}.svg")
            else:
                cuerpo = cuerpo.replace(marca, fallo)
                sin_dibu += 1
                if clave not in avisados and not isinstance(resultado, FileNotFoundError):
                    avisados.add(clave)
                    origen = estado.archivo.relative_to(sitio.raiz).as_posix()
                    avisos.append(f"{origen}: un diagrama de dibu no se dibujó ({resultado}); "
                                  "queda su YAML a la vista")
        destino = target_dir / estado.salida
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(_pagina_html(sitio, nodo.titulo, migas, cuerpo, estado, aprobacion), encoding="utf-8")

        assert nodo.archivo is not None
        res_id = _ident(estado.salida.rsplit(".", 1)[0], usados, "RES")
        recurso_de[nodo.archivo] = res_id
        recursos.append(Resource(identifier=res_id, href=estado.salida,
                                 files=[estado.salida] + sorted(estado.recursos),
                                 scorm_type="sco", dependencies=[RECURSO_COMUN]))
        total_actividades += len(estado.actividades)
        total_evaluables += sum(1 for a in estado.actividades if a.evaluable)

    faltante = next((r for r in svgs.values() if isinstance(r, FileNotFoundError)), None)
    if faltante is not None and sin_dibu:
        avisos.append(f"{faltante}: {sin_dibu} diagrama(s) quedan como YAML a la vista")
    if any(e.matematica for *_, e in renderizadas):
        avisos.append("las fórmulas se muestran con MathJax desde cdn.jsdelivr.net: sin conexión se ven en LaTeX")

    for rel, fuente in conversor.archivos.items():
        copia = target_dir / rel
        copia.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(fuente, copia)
    activos = resources.files("scorm_tools.myst_assets")
    for nombre in ARCHIVOS_COMUNES:
        (target_dir / nombre).write_text(activos.joinpath(nombre).read_text(encoding="utf-8"), encoding="utf-8")

    evaluable_de = {e.archivo: any(a.evaluable for a in e.actividades) for *_, e in renderizadas}
    items_usados: set[str] = set()

    def item_de_pagina(nodo: PaginaMyst) -> Item:
        assert nodo.archivo is not None
        res_id = recurso_de[nodo.archivo]
        return Item(identifier=_ident(res_id.removeprefix("RES-"), items_usados, "ITEM"), title=nodo.titulo,
                    resource_identifier=res_id,
                    mastery_score=aprobacion if evaluable_de.get(nodo.archivo) else None)

    def items(nodos: list[PaginaMyst]) -> list[Item]:
        salida = []
        for nodo in nodos:
            hijos = items(nodo.hijos)
            if nodo.archivo and not hijos:
                salida.append(item_de_pagina(nodo))
            elif hijos:
                # En SCORM un item con hijos no se lanza: la página va como primer hijo.
                propios = [item_de_pagina(nodo)] if nodo.archivo else []
                salida.append(Item(identifier=_ident(nodo.titulo, items_usados, "GRUPO"), title=nodo.titulo,
                                   children=propios + hijos))
        return salida

    cid = slug(sitio.titulo).upper() or "MYST"
    course = Course(
        identifier=f"COURSE-{cid}",
        title=sitio.titulo,
        version=version,
        organizations=[Organization(identifier=f"ORG-{cid}", title=sitio.titulo, items=items(sitio.indice))],
        resources=recursos,
        description=f"Curso SCORM generado a partir del sitio MyST '{sitio.titulo}'.",
    )
    (target_dir / "scorm.yaml").write_text(
        yaml.dump(_course_a_dict(course), sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    return ResultadoMyst(course=course, paginas=len(renderizadas), actividades=total_actividades,
                         evaluables=total_evaluables, diagramas=dibujados)
