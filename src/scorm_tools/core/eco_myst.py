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

from .moodle import generate_moodle_settings
from .models import Course, Item, Organization, Resource, ScormVersion
from .myst_ecosistema import Cache
from .myst_vendor import MATHJAX, MERMAID, obtener
from .myst_render import CARPETA_DIAGRAMAS, ConversorMyst, EstadoPagina, slug
from .myst_sitio import PaginaMyst, SitioMyst, cargar_config_scorm, cargar_sitio, leer_frontmatter

APROBACION_POR_OMISION = 70
RECURSO_COMUN = "RES-MYST-COMUN"
ARCHIVOS_COMUNES = ("myst-scorm.js", "myst-scorm.css")
# Caché de idkfa y dibu dentro del sitio: `_build` es la salida de mystmd y nunca es una página.
CACHE_POR_OMISION = Path("_build") / "scorm-tools"
# Marca que deja from-myst en el destino: con ella, --force sabe que puede vaciarlo.
# Empieza con punto, así que build no la empaqueta.
MARCA_DESTINO = ".from-myst"


@dataclass
class ResultadoMyst:
    course: Course
    paginas: int
    actividades: int
    evaluables: int
    diagramas: int
    # Lo que conviene saber pero no es un problema del sitio (no cuenta para --estricto).
    notas: list[str]
    moodle: dict[str, Any]


def _ident(texto: str, usados: set[str], prefijo: str) -> str:
    base = slug(texto).upper() or "PAGINA"
    ident, n = f"{prefijo}-{base}", 1
    while ident in usados:
        n += 1
        ident = f"{prefijo}-{base}-{n}"
    usados.add(ident)
    return ident


def _pagina_html(sitio: SitioMyst, titulo: str, migas: list[str], cuerpo: str, estado: EstadoPagina,
                 aprobacion: int, offline: bool = False) -> str:
    raiz = ConversorMyst.relativa(estado, ".")
    prefijo = "" if raiz == "." else raiz + "/"
    datos = json.dumps({"aprobacion": aprobacion, "actividades": [a.a_json() for a in estado.actividades]},
                       ensure_ascii=False).replace("</", "<\\/")
    mathjax = ""
    if estado.matematica:
        mathjax = (
            '<script>window.MathJax = {tex: {inlineMath: [["\\\\(", "\\\\)"]], '
            'displayMath: [["\\\\[", "\\\\]"]]}};</script>\n'
            f'<script async src="{prefijo + MATHJAX.archivo if offline else MATHJAX.en_linea}"></script>\n'
        )
    mermaid = ""
    if estado.mermaid:
        fuente = prefijo + MERMAID.archivo if offline else MERMAID.en_linea
        mermaid = (f'<script src="{fuente}"></script>\n'
                   '<script>if (window.mermaid) mermaid.initialize({startOnLoad: true, securityLevel: "strict"});'
                   "</script>\n")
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
{mermaid}</body>
</html>
"""


ARCHIVO_MOODLE = "moodle_settings.json"
CONTENEDOR = "myst-curso.html"
SCRIPT_CONTENEDOR = "myst-curso.js"


def _indice_html(nodos: list[PaginaMyst], ruta_de: dict[Path, str]) -> str:
    """Lista anidada del índice para el contenedor; un grupo sin página es solo un título."""
    partes = ["<ul>"]
    for nodo in nodos:
        partes.append("<li>")
        ruta = ruta_de.get(nodo.archivo) if nodo.archivo else None
        if ruta:
            partes.append(f'<a href="{html.escape(ruta)}" target="contenido" data-ruta="{html.escape(ruta)}">'
                          f'{html.escape(nodo.titulo)}<span class="estado"></span></a>')
        else:
            partes.append(f'<span class="grupo">{html.escape(nodo.titulo)}</span>')
        if nodo.hijos:
            partes.append(_indice_html(nodo.hijos, ruta_de))
        partes.append("</li>")
    partes.append("</ul>")
    return "".join(partes)


def _contenedor_html(sitio: SitioMyst, paginas: list[dict[str, Any]], indice: str) -> str:
    datos = json.dumps({"titulo": sitio.titulo, "paginas": paginas}, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!DOCTYPE html>
<html lang="{html.escape(sitio.idioma)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(sitio.titulo)}</title>
<link rel="stylesheet" href="myst-scorm.css">
</head>
<body class="curso">
<header class="sitio"><button type="button" id="ver-indice" class="btn" aria-controls="indice" aria-expanded="false">Índice</button><p class="sitio-titulo">{html.escape(sitio.titulo)}</p></header>
<div class="curso-cuerpo">
<nav class="indice oculto" id="indice" aria-label="Índice del curso">{indice}</nav>
<main class="curso-pagina">
<iframe id="marco" name="contenido" title="Página del curso"></iframe>
<div class="curso-pasos"><button type="button" class="btn" id="anterior">← Anterior</button><button type="button" class="btn" id="siguiente">Siguiente →</button></div>
</main>
</div>
<script type="application/json" id="scorm-curso">{datos}</script>
<script src="{SCRIPT_CONTENEDOR}"></script>
</body>
</html>
"""


def ajustes_moodle(course: Course, scos: int, evaluables: int, umbrales_propios: bool,
                   aprobacion: int) -> dict[str, Any]:
    """Configuración recomendada de la actividad SCORM de Moodle para un curso de from-myst.

    Valores de mod/scorm: grademethod 0=objetos de aprendizaje (SCO completos), 2=promedio de
    los SCO con nota; hidetoc 0=índice al costado; nav 1=botones bajo el contenido; skipview
    2=entrar directo; completionstatusrequired 4=completado.
    """
    ajustes = generate_moodle_settings(course, grademethod=2 if evaluables else 0, maxattempt=0)
    actividad = ajustes["activity_settings"]
    actividad.update({
        "maxgrade": 100 if evaluables else scos,
        "whatgrade": 0,
        "forcenewattempt": 0,
        "lastattemptlock": 0,
        "skipview": 2,
        "hidetoc": 0 if scos > 1 else 3,
        "nav": 1 if scos > 1 else 0,
        "displayattemptstatus": 1,
        "completionstatusrequired": 4,
        "completionstatusallscos": 1,
    })
    recomendaciones = []
    if evaluables:
        recomendaciones.append(
            "Calificación: «Calificación promedio» promedia solo las páginas con cuestionarios; las demás "
            "cuentan para completar la actividad, no para la nota.")
        if not umbrales_propios:
            actividad["completionscorerequired"] = aprobacion
            recomendaciones.append(f"Finalización: además de completar todo, nota mínima de {aprobacion}.")
    else:
        recomendaciones.append(
            "Calificación: «Objetos de aprendizaje» cuenta las páginas completadas (no hay cuestionarios).")
    recomendaciones += [
        "Intentos ilimitados: el progreso y lo entregado quedan en el intento (cmi.suspend_data), así que "
        "no hace falta forzar intentos nuevos.",
        "Mostrar la estructura del curso al costado para navegar entre páginas." if scos > 1
        else "Un solo SCO: la navegación está dentro del paquete, ocultá la estructura del curso.",
    ]
    ajustes["recommendations"] = recomendaciones
    return ajustes


def _un_sco(sitio: SitioMyst, target_dir: Path, version: ScormVersion,
            renderizadas: list[tuple[PaginaMyst, list[str], str, EstadoPagina]], recursos: list[Resource],
            notas: list[str], aprobacion: int, actividades: int, evaluables: int, diagramas: int) -> ResultadoMyst:
    """Arma el curso como un único SCO: el contenedor y, como archivos suyos, todas las páginas."""
    ruta_de = {e.archivo: e.salida for *_, e in renderizadas}
    paginas = [{"ruta": e.salida, "titulo": nodo.titulo, "evaluable": any(a.evaluable for a in e.actividades)}
               for nodo, _, _, e in renderizadas]
    (target_dir / CONTENEDOR).write_text(_contenedor_html(sitio, paginas, _indice_html(sitio.indice, ruta_de)),
                                         encoding="utf-8")
    activos = resources.files("scorm_tools.myst_assets")
    (target_dir / SCRIPT_CONTENEDOR).write_text(activos.joinpath(SCRIPT_CONTENEDOR).read_text(encoding="utf-8"),
                                                encoding="utf-8")
    archivos = [CONTENEDOR, SCRIPT_CONTENEDOR]
    for *_, e in renderizadas:
        archivos += [e.salida] + sorted(e.recursos - set(archivos))
    # Las páginas dejan de ser SCO propios: quedan como archivos del curso.
    recursos = [r for r in recursos if r.identifier == RECURSO_COMUN]
    recursos.append(Resource(identifier="RES-CURSO", href=CONTENEDOR, files=list(dict.fromkeys(archivos)),
                             scorm_type="sco", dependencies=[RECURSO_COMUN]))
    if version == ScormVersion.SCORM_12:
        notas.append("con --un-sco y SCORM 1.2, cmi.suspend_data guarda hasta 4096 caracteres: en un curso "
                     "con muchas actividades, conviene SCORM 2004")
    cid = slug(sitio.titulo).upper() or "MYST"
    item = Item(identifier="ITEM-CURSO", title=sitio.titulo, resource_identifier="RES-CURSO")
    course = Course(
        identifier=f"COURSE-{cid}", title=sitio.titulo, version=version,
        organizations=[Organization(identifier=f"ORG-{cid}", title=sitio.titulo, items=[item])],
        resources=recursos,
        description=f"Curso SCORM generado a partir del sitio MyST '{sitio.titulo}' (un solo SCO).",
    )
    (target_dir / "scorm.yaml").write_text(
        yaml.dump(_course_a_dict(course), sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    # La nota del SCO ya es el promedio de las páginas: en Moodle, «calificación más alta» de un solo SCO.
    moodle = ajustes_moodle(course, scos=1, evaluables=evaluables, umbrales_propios=False, aprobacion=aprobacion)
    (target_dir / ARCHIVO_MOODLE).write_text(json.dumps(moodle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return ResultadoMyst(course=course, paginas=len(renderizadas), actividades=actividades,
                         evaluables=evaluables, diagramas=diagramas, notas=notas, moodle=moodle)


def preparar_destino(target_dir: Path, sitio_dir: Path, forzar: bool) -> str | None:
    """Deja el destino listo para escribir; devuelve un aviso si quedan archivos de antes.

    Un destino que generó from-myst (tiene la marca) se vacía con `forzar`: si no, los archivos de
    una conversión anterior que ya no corresponden terminarían en el .zip. Uno ajeno nunca se
    vacía: se escribe encima y se avisa.
    """
    destino, sitio = target_dir.resolve(), sitio_dir.resolve()
    if destino == sitio or destino in sitio.parents:
        raise ValueError(f"el destino {target_dir} no puede ser el sitio ni una carpeta que lo contenga")
    if not destino.is_dir() or not any(destino.iterdir()):
        return None
    if not forzar:
        raise FileExistsError(f"{target_dir} ya tiene archivos; usá --force para reemplazarlos")
    if not (destino / MARCA_DESTINO).is_file():
        return (f"{target_dir} no lo generó from-myst: se escribe encima sin borrar nada, y lo que "
                "sobre de antes entra en el .zip")
    for hijo in destino.iterdir():
        if hijo.is_dir() and not hijo.is_symlink():
            shutil.rmtree(hijo)
        else:
            hijo.unlink()
    return None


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
    version: ScormVersion | None = None,
    titulo: str | None = None,
    aprobacion: int | None = None,
    bancos_deckard: list[Path] | None = None,
    tema_dibu: str | None = None,
    variantes_idkfa: int | None = None,
    avisos: list[str] | None = None,
    forzar: bool = False,
    cache_dir: Path | None = None,
    usar_cache: bool = True,
    resortear: bool = False,
    un_sco: bool | None = None,
    offline: bool | None = None,
) -> ResultadoMyst:
    """Convierte un sitio MyST en un curso SCORM: un SCO por página del índice de `myst.yml`.

    Las páginas con actividades evaluables (`{voight}`, `{idkfa}`) informan la nota y el
    aprobado según `aprobacion`; las de ejercicios (`{deckard}`), la completitud; las demás
    quedan completas al abrirlas. Los diagramas `{dibu}` se dibujan como SVG dentro del paquete.
    Un destino con archivos requiere `forzar` (ver `preparar_destino`). Las variantes de idkfa y
    los SVG de dibu se guardan en `cache_dir` (por omisión `<sitio>/_build/scorm-tools`) y se
    reusan en la próxima conversión; `resortear` vuelve a sortear las de idkfa. Con `un_sco`, el
    sitio entero es un único SCO: `myst-curso.html` muestra el índice y suma lo que informa cada
    página. Con `offline`, MathJax y mermaid van dentro del paquete (ver `myst_vendor`).

    Lo que no se pasa (None) se toma de `myst-scorm.yml` y, si tampoco está ahí, del valor por
    omisión. Los bancos de deckard de ambos lados se suman.
    """
    if avisos is None:
        avisos = []
    sitio = cargar_sitio(sitio_dir, avisos)
    config = cargar_config_scorm(sitio.raiz, avisos)
    version = version or ScormVersion(config.version or ScormVersion.SCORM_2004_4ED.value)
    aprobacion = aprobacion if aprobacion is not None else (
        config.aprobacion if config.aprobacion is not None else APROBACION_POR_OMISION)
    if not 0 <= aprobacion <= 100:
        raise ValueError("la nota de aprobación va de 0 a 100")
    variantes_idkfa = variantes_idkfa or config.variantes_idkfa or 1
    tema_dibu = tema_dibu or config.tema_dibu
    un_sco = un_sco if un_sco is not None else bool(config.un_sco)
    offline = offline if offline is not None else bool(config.offline)
    bancos_deckard = list(bancos_deckard or []) + config.bancos_deckard
    if titulo or config.titulo:
        sitio.titulo = titulo or config.titulo or sitio.titulo
    cache = Cache((cache_dir or config.cache or sitio.raiz / CACHE_POR_OMISION) if usar_cache else None)
    conversor = ConversorMyst(sitio, avisos, bancos_deckard, tema_dibu, variantes_idkfa, cache, resortear)

    renderizadas: list[tuple[PaginaMyst, list[str], str, EstadoPagina]] = []

    def recorrer(nodos: list[PaginaMyst], migas: list[str]) -> None:
        for nodo in nodos:
            if nodo.archivo:
                cuerpo, estado = conversor.renderizar(nodo.archivo)
                renderizadas.append((nodo, migas, cuerpo, estado))
            recorrer(nodo.hijos, migas + [nodo.titulo])

    recorrer(sitio.indice, [])

    aviso_destino = preparar_destino(target_dir, sitio.raiz, forzar)
    if aviso_destino:
        avisos.append(aviso_destino)
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / MARCA_DESTINO).write_text(
        f"Curso generado por scorm-tools from-myst desde {sitio.raiz}.\n"
        "Con --force se vacía esta carpeta antes de volver a generarlo.\n", encoding="utf-8")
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
        for marca, clave, ok, fallo, linea in estado.diagramas:
            resultado = svgs.get(clave)
            if isinstance(resultado, str):
                cuerpo = cuerpo.replace(marca, ok)
                estado.recursos.add(f"{CARPETA_DIAGRAMAS}/dibu-{clave}.svg")
            else:
                cuerpo = cuerpo.replace(marca, fallo)
                sin_dibu += 1
                if clave not in avisados and not isinstance(resultado, FileNotFoundError):
                    avisados.add(clave)
                    origen = conversor.ruta_fuente(estado.archivo)
                    avisos.append(f"{origen}:{linea}: un diagrama de dibu no se dibujó ({resultado}); "
                                  "queda su YAML a la vista")
        destino = target_dir / estado.salida
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(_pagina_html(sitio, nodo.titulo, migas, cuerpo, estado, aprobacion, offline),
                           encoding="utf-8")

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
    notas: list[str] = []
    if config.archivo:
        notas.append(f"opciones tomadas de {config.archivo} (las de la línea de comandos tienen prioridad)")
    if not sitio.tiene_config:
        notas.append(f"{sitio.raiz} no tiene myst.yml: se tomaron todos los .md del directorio")
    if cache.usadas["idkfa"]:
        notas.append(f"{cache.usadas['idkfa']} plantilla(s) de idkfa con las variantes del sorteo anterior "
                     f"(caché en {cache.raiz}); --resortear sortea de nuevo")
    if cache.usadas["dibu"]:
        notas.append(f"{cache.usadas['dibu']} diagrama(s) de dibu desde la caché ({cache.raiz})")
    librerias = [lib for lib, usada in ((MATHJAX, any(e.matematica for *_, e in renderizadas)),
                                        (MERMAID, any(e.mermaid for *_, e in renderizadas))) if usada]
    if offline:
        peso = 0
        for lib in librerias:
            datos = obtener(lib, notas)
            (target_dir / lib.archivo).parent.mkdir(parents=True, exist_ok=True)
            (target_dir / lib.archivo).write_bytes(datos)
            recursos[0].files.append(lib.archivo)
            peso += len(datos)
        if librerias:
            notas.append(f"{' y '.join(f'{lib.nombre} {lib.version}' for lib in librerias)} van dentro del "
                         f"paquete ({peso / 1e6:.1f} MB) para funcionar sin conexión")
    else:
        if MATHJAX in librerias:
            notas.append("las fórmulas se muestran con MathJax desde cdn.jsdelivr.net: sin conexión se ven en "
                         "LaTeX (--offline las incluye en el paquete)")
        if MERMAID in librerias:
            notas.append("los diagramas mermaid se dibujan con mermaid.js desde cdn.jsdelivr.net: sin conexión "
                         "se ve su código (--offline lo incluye en el paquete)")

    for rel, fuente in conversor.archivos.items():
        copia = target_dir / rel
        copia.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(fuente, copia)
    activos = resources.files("scorm_tools.myst_assets")
    for nombre in ARCHIVOS_COMUNES:
        (target_dir / nombre).write_text(activos.joinpath(nombre).read_text(encoding="utf-8"), encoding="utf-8")

    if un_sco:
        return _un_sco(sitio, target_dir, version, renderizadas, recursos, notas, aprobacion,
                       total_actividades, total_evaluables, dibujados)

    # Con un umbral propio en alguna actividad, aprueba el SCO (success_status), no el LMS por la
    # medida: en SCORM 2004 el objetivo con satisfiedByMeasure pisaría lo que informa la página.
    evaluable_de = {
        e.archivo: any(a.evaluable for a in e.actividades)
        and not any("aprobacion" in a.ajustes for a in e.actividades)
        for *_, e in renderizadas
    }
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
    moodle = ajustes_moodle(
        course, scos=len(renderizadas), evaluables=total_evaluables,
        umbrales_propios=any("aprobacion" in a.ajustes for *_, e in renderizadas for a in e.actividades),
        aprobacion=aprobacion,
    )
    (target_dir / ARCHIVO_MOODLE).write_text(json.dumps(moodle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return ResultadoMyst(course=course, paginas=len(renderizadas), actividades=total_actividades,
                         evaluables=total_evaluables, diagramas=dibujados, notas=notas, moodle=moodle)
