"""Render de páginas MyST a HTML para un paquete SCORM (`from-myst`).

Sobre markdown-it (el mismo motor de myst-parser) con los plugins de MyST: frontmatter,
directivas con ``` y con :::, roles, destinos `(etiqueta)=`, matemática con `$`, listas de
definiciones, tareas y notas al pie. Las directivas de uso común (admoniciones, figuras,
código, `include`, `tab-set`…) se traducen a HTML estático; las del ecosistema producen
actividades:

- ``{dibu}`` y los bloques ```` ```estructura ````/```` ```statics ````/```` ```dibu ````:
  diagramas SVG dibujados por dibu.
- ``{voight}`` (alias ``{cuestionario}``): cuestionario autoevaluable desde un banco GIFT o
  Moodle XML (archivo o cuerpo de la directiva).
- ``{idkfa}``: pregunta de tracing de C con variantes sorteadas por idkfa.
- ``{deckard}``: ejercicio del banco de deckard (enunciado, código inicial, pistas, solución).

Lo que la página no sabe mostrar se informa en los avisos, nunca se descarta en silencio.
"""

from __future__ import annotations

import hashlib
import html
import posixpath
import re
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import yaml
from markdown_it import MarkdownIt
from markdown_it.token import Token
from mdit_py_plugins.colon_fence import colon_fence_plugin
from mdit_py_plugins.deflist import deflist_plugin
from mdit_py_plugins.dollarmath import dollarmath_plugin
from mdit_py_plugins.footnote import footnote_plugin
from mdit_py_plugins.front_matter import front_matter_plugin
from mdit_py_plugins.myst_blocks import myst_block_plugin
from mdit_py_plugins.myst_role import myst_role_plugin
from mdit_py_plugins.tasklists import tasklists_plugin

from .myst_ecosistema import (
    LENGUAJES_DIBU,
    Cache,
    LoteDibu,
    bloques_dibu,
    cargar_ejercicio,
    leer_banco,
    preguntas_de_banco,
    preguntas_de_idkfa,
    ubicar_ejercicio,
    visibilidad_solucion,
)
from .herramientas import sugerir
from .myst_sitio import SitioMyst

CARPETA_DIAGRAMAS = "diagramas"
CARPETA_EXTERNOS = "_externos"

_ADMONICIONES = {
    "note": "Nota", "tip": "Consejo", "hint": "Pista", "important": "Importante",
    "warning": "Advertencia", "caution": "Precaución", "attention": "Atención",
    "danger": "Peligro", "error": "Error", "seealso": "Ver también", "admonition": "Nota",
}
_SIN_SALIDA = {"toc", "tableofcontents", "bibliography", "glossary-index", "index"}
_CONTENEDORES = {"card", "grid", "grid-item", "grid-item-card", "div", "container", "topic",
                 "rubric", "epigraph", "pull-quote", "blockquote", "highlights", "margin",
                 "sidebar", "aside", "tab-set", "tab-item", "tabbed", "exercise", "proof",
                 "theorem", "lemma", "definition", "example", "solution", "dropdown"}
_ECOSISTEMA = {"dibu", "voight", "cuestionario", "idkfa", "deckard"}
_OTRAS = {"code", "code-block", "sourcecode", "code-cell", "literalinclude", "include", "figure", "image",
          "math", "table", "list-table", "iframe", "embed", "mermaid"}
DIRECTIVAS = _ECOSISTEMA | _OTRAS | set(_ADMONICIONES) | _CONTENEDORES | _SIN_SALIDA
_ROLES_HTML = {"sub": "sub", "subscript": "sub", "sup": "sup", "superscript": "sup",
               "kbd": "kbd", "code": "code", "u": "u", "underline": "u", "strike": "s",
               "del": "del", "emphasis": "em", "strong": "strong", "samp": "samp", "file": "code"}
ROLES = {"ref", "numref", "eq", "term", "doc", "download", "math", "abbr"} | set(_ROLES_HTML)
# Opciones que entiende cada directiva del ecosistema: una que no está se avisa con sugerencia.
_OPCIONES_CUESTIONARIO = {"titulo", "title", "peso", "mezclar", "intentos", "mostrar-correctas", "aprobacion"}
OPCIONES_DIRECTIVA = {
    "dibu": {"caption", "label", "name", "alt", "width", "align", "class", "theme"},
    "voight": _OPCIONES_CUESTIONARIO,
    "cuestionario": _OPCIONES_CUESTIONARIO,
    "idkfa": _OPCIONES_CUESTIONARIO | {"variantes"},
    "deckard": {"titulo", "title", "solucion", "pistas"},
}
_MEZCLAR = {"no": "no", "false": "no", "opciones": "opciones", "true": "opciones", "si": "opciones",
            "sí": "opciones", "preguntas": "preguntas", "todo": "todo"}
_MOSTRAR = {"no": "no", "false": "no", "si": "si", "sí": "si", "true": "si", "al-agotar": "al-agotar"}
_ETIQUETA = re.compile(r"^\(([^()\s]+)\)=[ \t]*$", re.M)
_OPCION = re.compile(r"^:([\w\-]+):[ \t]*(.*)$")
_DIRECTIVA = re.compile(r"^\{([\w:.\-]+)\}[ \t]*(.*)$")
_REF_CON_TEXTO = re.compile(r"^(.*?)\s*<([^<>]+)>$", re.S)


@dataclass
class Actividad:
    """Una actividad de la página que el runtime SCORM sigue (y, si es evaluable, califica)."""

    id: str
    tipo: str  # "cuestionario" | "ejercicio"
    titulo: str
    evaluable: bool
    peso: float = 1.0
    claves: list[dict[str, Any]] = field(default_factory=list)
    # mezclar, intentos, mostrar (las correctas) y aprobacion; solo las que se fijaron.
    ajustes: dict[str, Any] = field(default_factory=dict)

    def a_json(self) -> dict[str, Any]:
        return {"id": self.id, "tipo": self.tipo, "titulo": self.titulo,
                "evaluable": self.evaluable, "peso": self.peso, "claves": self.claves, **self.ajustes}


@dataclass
class EstadoPagina:
    archivo: Path
    salida: str  # ruta del HTML dentro del paquete
    base: Path  # carpeta contra la que se resuelven las rutas relativas
    actividades: list[Actividad] = field(default_factory=list)
    recursos: set[str] = field(default_factory=set)
    diagramas: list[tuple[str, str, str, str, int]] = field(default_factory=list)
    matematica: bool = False
    mermaid: bool = False
    # Línea de la página que se está renderizando (para los avisos). `origen` es cuánto sumarle a
    # la línea de un token: un cuerpo de directiva empieza más abajo; None la congela (el
    # Markdown de otro archivo, como el enunciado de un ejercicio, no es de esta página).
    linea: int = 0
    origen: int | None = 0
    desde_cuerpo: int | None = None
    nivel: int = 1
    desplazamiento: int = 0
    tiene_h1: bool = False
    ids: dict[str, int] = field(default_factory=dict)

    def id_unico(self, base: str) -> str:
        base = base or "seccion"
        n = self.ids.get(base, 0)
        self.ids[base] = n + 1
        return base if n == 0 else f"{base}-{n}"


def slug(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", sin_tildes.lower()).strip("-")


def partir_opciones(contenido: str) -> tuple[dict[str, str], str]:
    """Opciones de una directiva (`:clave: valor` o un bloque YAML entre `---`) y su cuerpo."""
    lineas = contenido.split("\n")
    opciones: dict[str, str] = {}
    if lineas and lineas[0].strip() == "---":
        for i in range(1, len(lineas)):
            if lineas[i].strip() == "---":
                try:
                    datos = yaml.safe_load("\n".join(lineas[1:i])) or {}
                except yaml.YAMLError:
                    datos = {}
                if isinstance(datos, dict):
                    opciones = {str(k): "" if v is None else str(v) for k, v in datos.items()}
                return opciones, "\n".join(lineas[i + 1:])
    i = 0
    while i < len(lineas):
        m = _OPCION.match(lineas[i])
        if not m:
            break
        opciones[m.group(1)] = m.group(2).strip()
        i += 1
    return opciones, "\n".join(lineas[i:]).lstrip("\n")


def _verdadero(valor: str | None, defecto: bool) -> bool:
    if valor is None:
        return defecto
    return valor.strip().lower() not in ("false", "no", "0", "off")


class ConversorMyst:
    """Renderiza las páginas de un sitio MyST y junta lo que el paquete necesita."""

    def __init__(
        self,
        sitio: SitioMyst,
        avisos: list[str],
        bancos_deckard: list[Path] | None = None,
        tema_dibu: str | None = None,
        variantes_idkfa: int = 1,
        cache: Cache | None = None,
        resortear: bool = False,
    ) -> None:
        self.sitio = sitio
        self.avisos = avisos
        self.bancos_deckard = [b.resolve() for b in bancos_deckard or []]
        self.variantes_idkfa = max(1, variantes_idkfa)
        self.cache = cache or Cache(None)
        self.resortear = resortear
        self.lote_dibu = LoteDibu(tema_dibu, self.cache)
        self.archivos: dict[str, Path] = {}  # ruta en el paquete → archivo de origen
        self.salidas: dict[Path, str] = {}
        for pagina in sitio.paginas():
            assert pagina.archivo is not None
            self.salidas[pagina.archivo] = self._ruta_en_paquete(pagina.archivo, ".html")
        self.titulos = {p.archivo: p.titulo for p in sitio.paginas()}
        self.etiquetas: dict[str, tuple[str, str]] = {}
        self._indexar_etiquetas()
        self._roles_avisados: set[str] = set()
        self.md = self._crear_markdown()

    # -- rutas ---------------------------------------------------------------

    def _ruta_en_paquete(self, origen: Path, sufijo: str | None = None) -> str:
        origen = origen.resolve()
        try:
            rel = origen.relative_to(self.sitio.raiz).as_posix()
        except ValueError:
            carpeta = hashlib.sha1(str(origen.parent).encode("utf-8")).hexdigest()[:8]
            rel = f"{CARPETA_EXTERNOS}/{carpeta}/{origen.name}"
        if sufijo:
            rel = posixpath.splitext(rel)[0] + sufijo
        return rel

    def registrar_archivo(self, origen: Path) -> str:
        rel = self._ruta_en_paquete(origen)
        self.archivos[rel] = origen.resolve()
        return rel

    @staticmethod
    def relativa(estado: EstadoPagina, ruta: str) -> str:
        return posixpath.relpath(ruta, posixpath.dirname(estado.salida) or ".")

    def ruta_fuente(self, archivo: Path) -> str:
        """Cómo se nombra un archivo del sitio en los avisos (relativo a la raíz)."""
        return self._ruta_en_paquete(archivo)

    def _avisar(self, estado: EstadoPagina, mensaje: str) -> None:
        rel = self.ruta_fuente(estado.archivo)
        donde = f"{rel}:{estado.linea}" if estado.linea else rel
        self.avisos.append(f"{donde}: {mensaje}")

    # -- etiquetas para referencias cruzadas ---------------------------------

    def _indexar_etiquetas(self) -> None:
        for archivo, salida in self.salidas.items():
            texto = archivo.read_text(encoding="utf-8", errors="replace")
            for m in _ETIQUETA.finditer(texto):
                resto = texto[m.end():]
                encabezado = re.search(r"^#{1,6}[ \t]+(.+?)[ \t]*$", resto, re.M)
                self.etiquetas.setdefault(m.group(1), (salida, encabezado.group(1) if encabezado else m.group(1)))
            # Las opciones de una directiva van juntas: `:label:` toma el título de su `:caption:`.
            for bloque in re.finditer(r"(?:^:[\w\-]+:.*(?:\n|$))+", texto, re.M):
                opciones, _ = partir_opciones(bloque.group(0))
                etiqueta = (opciones.get("label") or opciones.get("name") or "").strip()
                if etiqueta:
                    titulo = (opciones.get("caption") or opciones.get("alt") or etiqueta).strip()
                    self.etiquetas.setdefault(etiqueta, (salida, titulo))

    def _enlace_etiqueta(self, estado: EstadoPagina, etiqueta: str) -> tuple[str, str] | None:
        destino = self.etiquetas.get(etiqueta)
        if not destino:
            return None
        salida, titulo = destino
        if salida == estado.salida:
            return f"#{etiqueta}", titulo
        return f"{self.relativa(estado, salida)}#{etiqueta}", titulo

    def _enlace_pagina(self, estado: EstadoPagina, ruta: str) -> tuple[str, str] | None:
        ruta, _, fragmento = ruta.partition("#")
        archivo = (estado.base / ruta).resolve()
        if archivo.suffix == "":
            archivo = archivo.with_suffix(".md")
        if archivo not in self.salidas:
            return None
        href = self.relativa(estado, self.salidas[archivo]) + (f"#{fragmento}" if fragmento else "")
        return href, self.titulos.get(archivo, archivo.stem)

    # -- markdown-it ---------------------------------------------------------

    def _crear_markdown(self) -> MarkdownIt:
        md = (
            MarkdownIt("commonmark", {"html": True, "typographer": False})
            .enable(["table", "strikethrough"])
            .use(front_matter_plugin)
            .use(colon_fence_plugin)
            .use(myst_block_plugin)
            .use(myst_role_plugin)
            .use(dollarmath_plugin, double_inline=True)
            .use(deflist_plugin)
            .use(tasklists_plugin)
            .use(footnote_plugin)
        )
        renderer: Any = md.renderer  # RendererHTML: el protocolo de markdown-it no declara `rules`
        originales = dict(renderer.rules)

        def render(tokens: list[Token], options: Any, env: dict[str, Any]) -> str:
            """RendererHTML.render, más la línea de cada bloque anotada en el estado."""
            estado: EstadoPagina | None = env.get("estado")
            salida = []
            for i, token in enumerate(tokens):
                if estado is not None and token.map and estado.origen is not None:
                    estado.linea = estado.origen + token.map[0] + 1
                if token.type == "inline":
                    if token.children:
                        salida.append(renderer.renderInline(token.children, options, env))
                elif token.type in renderer.rules:
                    salida.append(renderer.rules[token.type](tokens, i, options, env))
                else:
                    salida.append(renderer.renderToken(tokens, i, options, env))
            return "".join(salida)

        renderer.render = render

        def regla(nombre: str) -> Callable[[Callable[..., str]], Callable[..., str]]:
            def registrar(funcion: Callable[..., str]) -> Callable[..., str]:
                md.add_render_rule(nombre, lambda _r, t, i, o, env: funcion(t, i, o, env["estado"]))
                return funcion
            return registrar

        @regla("front_matter")
        def _(tokens: list[Token], idx: int, options: Any, estado: EstadoPagina) -> str:
            return ""

        @regla("myst_line_comment")
        def _(tokens: list[Token], idx: int, options: Any, estado: EstadoPagina) -> str:
            return ""

        @regla("myst_block_break")
        def _(tokens: list[Token], idx: int, options: Any, estado: EstadoPagina) -> str:
            return "<hr>\n"

        @regla("myst_target")
        def _(tokens: list[Token], idx: int, options: Any, estado: EstadoPagina) -> str:
            return f'<span id="{html.escape(tokens[idx].content)}"></span>\n'

        @regla("heading_open")
        def _(tokens: list[Token], idx: int, options: Any, estado: EstadoPagina) -> str:
            nivel = min(int(tokens[idx].tag[1]) + estado.desplazamiento, 6)
            estado.nivel = nivel
            texto = tokens[idx + 1].content if idx + 1 < len(tokens) else ""
            ident = estado.id_unico(slug(texto))
            return f'<h{nivel} id="{html.escape(ident)}">'

        @regla("heading_close")
        def _(tokens: list[Token], idx: int, options: Any, estado: EstadoPagina) -> str:
            return f"</h{estado.nivel}>\n"

        @regla("math_inline")
        def _(tokens: list[Token], idx: int, options: Any, estado: EstadoPagina) -> str:
            estado.matematica = True
            return f'<span class="math">\\({html.escape(tokens[idx].content)}\\)</span>'

        @regla("math_inline_double")
        def _(tokens: list[Token], idx: int, options: Any, estado: EstadoPagina) -> str:
            estado.matematica = True
            return f'<div class="math">\\[{html.escape(tokens[idx].content)}\\]</div>'

        @regla("math_block")
        def _(tokens: list[Token], idx: int, options: Any, estado: EstadoPagina) -> str:
            estado.matematica = True
            return f'<div class="math">\\[{html.escape(tokens[idx].content)}\\]</div>\n'

        @regla("math_block_label")
        def _(tokens: list[Token], idx: int, options: Any, estado: EstadoPagina) -> str:
            estado.matematica = True
            ident = html.escape(tokens[idx].info)
            return f'<div class="math" id="{ident}">\\[{html.escape(tokens[idx].content)}\\]</div>\n'

        @regla("image")
        def _(tokens: list[Token], idx: int, options: Any, estado: EstadoPagina) -> str:
            token = tokens[idx]
            src = str(token.attrGet("src") or "")
            token.attrSet("src", self._url_recurso(estado, src))
            return originales["image"](tokens, idx, options, {"estado": estado})

        @regla("link_open")
        def _(tokens: list[Token], idx: int, options: Any, estado: EstadoPagina) -> str:
            token = tokens[idx]
            href = str(token.attrGet("href") or "")
            texto_vacio = idx + 1 < len(tokens) and tokens[idx + 1].type == "link_close"
            titulo = ""
            if href.startswith("#"):
                destino = self._enlace_etiqueta(estado, href[1:])
                if destino:
                    href, titulo = destino
            elif not re.match(r"^[a-z][a-z0-9+.\-]*:", href, re.I) and href:
                ruta = href.split("#", 1)[0]
                if ruta.endswith(".md") or ("." not in posixpath.basename(ruta) and ruta):
                    destino = self._enlace_pagina(estado, href)
                    if destino:
                        href, titulo = destino
                    else:
                        self._avisar(estado, f"el enlace a «{href}» apunta a una página que no está en el índice")
                else:
                    href = self._url_recurso(estado, href)
            token.attrSet("href", href)
            abre = renderer.renderToken(tokens, idx, options, {"estado": estado})
            return abre + (html.escape(titulo or href) if texto_vacio else "")

        @regla("myst_role")
        def _(tokens: list[Token], idx: int, options: Any, estado: EstadoPagina) -> str:
            return self._rol(estado, tokens[idx].meta.get("name", ""), tokens[idx].content)

        @regla("fence")
        def _(tokens: list[Token], idx: int, options: Any, estado: EstadoPagina) -> str:
            return self._bloque(estado, tokens[idx].info.strip(), tokens[idx].content)

        @regla("colon_fence")
        def _(tokens: list[Token], idx: int, options: Any, estado: EstadoPagina) -> str:
            info = tokens[idx].info.strip()
            if not info.startswith("{"):
                interior = self._md(estado, tokens[idx].content, estado.linea)
                return f'<div class="{html.escape(info)}">\n{interior}</div>\n'
            return self._bloque(estado, info, tokens[idx].content)

        return md

    @contextmanager
    def _en_linea(self, estado: EstadoPagina, origen: int | None) -> Iterator[None]:
        """Renderiza con otro origen de líneas y deja la línea como estaba al terminar."""
        antes = (estado.origen, estado.linea)
        estado.origen = origen
        try:
            yield
        finally:
            estado.origen, estado.linea = antes

    def _md(self, estado: EstadoPagina, texto: str, desde: int | None = None) -> str:
        """Markdown anidado: `desde` es la línea de la página anterior a `texto` (None: otro archivo)."""
        with self._en_linea(estado, desde):
            return self.md.render(texto, {"estado": estado})

    def _md_linea(self, estado: EstadoPagina, texto: str) -> str:
        return self.md.renderInline(texto, {"estado": estado})

    def _url_recurso(self, estado: EstadoPagina, src: str) -> str:
        if not src or re.match(r"^([a-z][a-z0-9+.\-]*:|//|#)", src, re.I):
            return src
        ruta, sep, resto = src.partition("#")
        archivo = (estado.base / ruta).resolve()
        if not archivo.is_file():
            self._avisar(estado, f"el recurso «{src}» no existe: queda el enlace roto")
            return src
        rel = self.registrar_archivo(archivo)
        estado.recursos.add(rel)
        return self.relativa(estado, rel) + (sep + resto if sep else "")

    # -- roles ---------------------------------------------------------------

    def _rol(self, estado: EstadoPagina, nombre: str, contenido: str) -> str:
        texto, destino = contenido, contenido
        m = _REF_CON_TEXTO.match(contenido)
        if m:
            texto, destino = m.group(1).strip(), m.group(2).strip()
        if nombre in ("ref", "numref", "eq", "term"):
            enlace = self._enlace_etiqueta(estado, destino)
            if enlace:
                href, titulo = enlace
                return f'<a href="{html.escape(href)}">{html.escape(texto if m else titulo)}</a>'
            self._avisar(estado, f"la referencia {{{nombre}}}`{contenido}` no tiene destino en el sitio")
            return html.escape(texto)
        if nombre == "doc":
            enlace = self._enlace_pagina(estado, destino)
            if enlace:
                href, titulo = enlace
                return f'<a href="{html.escape(href)}">{html.escape(texto if m else titulo)}</a>'
            self._avisar(estado, f"{{doc}}`{contenido}` apunta a una página que no está en el índice")
            return html.escape(texto)
        if nombre == "download":
            return f'<a href="{html.escape(self._url_recurso(estado, destino))}" download>{html.escape(texto)}</a>'
        if nombre == "math":
            estado.matematica = True
            return f'<span class="math">\\({html.escape(contenido)}\\)</span>'
        if nombre == "abbr":
            m_abbr = re.match(r"^(.*?)\s*\((.*)\)$", contenido)
            if m_abbr:
                return f'<abbr title="{html.escape(m_abbr.group(2))}">{html.escape(m_abbr.group(1))}</abbr>'
            return f"<abbr>{html.escape(contenido)}</abbr>"
        if nombre in _ROLES_HTML:
            tag = _ROLES_HTML[nombre]
            return f"<{tag}>{html.escape(contenido)}</{tag}>"
        if nombre not in self._roles_avisados:
            self._roles_avisados.add(nombre)
            pista = sugerir(nombre, ROLES, "{{{}}}")
            self._avisar(estado, f"el rol {{{nombre}}} no tiene equivalente en SCORM{pista}: se muestra su texto")
        return f'<span class="rol-{html.escape(nombre)}">{html.escape(texto)}</span>'

    # -- directivas ----------------------------------------------------------

    def _bloque(self, estado: EstadoPagina, info: str, contenido: str) -> str:
        m = _DIRECTIVA.match(info)
        if not m:
            lenguaje = info.split()[0] if info else ""
            if lenguaje.lower() in LENGUAJES_DIBU:
                return self._dibu(estado, contenido, {}, "")
            return self._codigo(contenido, lenguaje)
        nombre, argumento = m.group(1).lower(), m.group(2).strip()
        opciones, cuerpo = partir_opciones(contenido)
        # El cuerpo empieza después de la línea de apertura y de las opciones.
        consumidas = contenido[: len(contenido) - len(cuerpo)].count("\n")
        estado.desde_cuerpo = estado.linea + consumidas if estado.origen is not None else None
        try:
            return self._directiva(estado, nombre, argumento, opciones, cuerpo)
        except (OSError, ValueError, yaml.YAMLError) as exc:
            self._avisar(estado, f"{{{nombre}}} {argumento}: {exc}")
            return (f'<div class="directiva-fallida" role="note"><p><strong>No se pudo incluir '
                    f'{{{html.escape(nombre)}}}</strong>: {html.escape(str(exc))}</p></div>\n')

    @staticmethod
    def _codigo(contenido: str, lenguaje: str = "", titulo: str = "") -> str:
        clase = f' class="language-{html.escape(lenguaje)}"' if lenguaje else ""
        cabecera = f'<figcaption>{html.escape(titulo)}</figcaption>' if titulo else ""
        bloque = f"<pre><code{clase}>{html.escape(contenido.rstrip(chr(10)))}</code></pre>"
        return f'<figure class="codigo">{cabecera}{bloque}</figure>\n' if titulo else bloque + "\n"

    def _atributos_id(self, estado: EstadoPagina, opciones: dict[str, str]) -> str:
        etiqueta = opciones.get("label") or opciones.get("name")
        return f' id="{html.escape(estado.id_unico(etiqueta))}"' if etiqueta else ""

    def _directiva(self, estado: EstadoPagina, nombre: str, argumento: str,
                   opciones: dict[str, str], cuerpo: str) -> str:
        desde = estado.desde_cuerpo
        for opcion in opciones.keys() - OPCIONES_DIRECTIVA.get(nombre, set(opciones)):
            pista = sugerir(opcion, OPCIONES_DIRECTIVA[nombre], ":{}:")
            self._avisar(estado, f"{{{nombre}}} no tiene la opción :{opcion}:{pista}; se ignora")
        if nombre == "dibu":
            if argumento:
                ruta = (estado.base / argumento).resolve()
                return self._dibu(estado, ruta.read_text(encoding="utf-8"), opciones, argumento)
            return self._dibu(estado, cuerpo, opciones, "")
        if nombre in ("voight", "cuestionario"):
            return self._voight(estado, argumento, opciones, cuerpo)
        if nombre == "idkfa":
            return self._idkfa(estado, argumento, opciones)
        if nombre == "deckard":
            return self._deckard(estado, argumento, opciones)

        ident = self._atributos_id(estado, opciones)
        if nombre in _ADMONICIONES:
            titulo = argumento or _ADMONICIONES[nombre]
            clases = f"admonition {nombre} {opciones.get('class', '')}".strip()
            interior = self._md(estado, cuerpo, desde)
            if "dropdown" in opciones.get("class", "").split():
                return (f'<details class="{html.escape(clases)}"{ident}><summary>{self._md_linea(estado, titulo)}'
                        f"</summary>\n{interior}</details>\n")
            return (f'<aside class="{html.escape(clases)}" role="note"{ident}>'
                    f'<p class="admonition-title">{self._md_linea(estado, titulo)}</p>\n{interior}</aside>\n')
        if nombre in ("code", "code-block", "sourcecode", "code-cell"):
            return self._codigo(cuerpo, argumento.split()[0] if argumento else "", opciones.get("caption", ""))
        if nombre == "literalinclude":
            ruta = (estado.base / argumento).resolve()
            lenguaje = opciones.get("language") or opciones.get("lang") or ruta.suffix.lstrip(".")
            return self._codigo(ruta.read_text(encoding="utf-8", errors="replace"), lenguaje, opciones.get("caption", ""))
        if nombre == "include":
            ruta = (estado.base / argumento).resolve()
            anterior = estado.base
            estado.base = ruta.parent
            try:
                return self._md(estado, ruta.read_text(encoding="utf-8", errors="replace"))
            finally:
                estado.base = anterior
        if nombre in ("figure", "image"):
            return self._figura(estado, nombre, argumento, opciones, cuerpo, ident)
        if nombre == "math":
            estado.matematica = True
            return f'<div class="math"{ident}>\\[{html.escape(cuerpo.strip())}\\]</div>\n'
        if nombre in ("table", "list-table"):
            titulo = f"<p class=\"tabla-titulo\"><strong>{self._md_linea(estado, argumento)}</strong></p>" if argumento else ""
            if nombre == "list-table":
                with self._en_linea(estado, desde):
                    tabla = self._tabla_de_lista(estado, cuerpo, opciones)
                return f'<div class="tabla"{ident}>{titulo}{tabla}</div>\n'
            return f'<div class="tabla"{ident}>{titulo}{self._md(estado, cuerpo, desde)}</div>\n'
        if nombre in ("iframe", "embed") and argumento.startswith(("http://", "https://")):
            titulo = opciones.get("title") or opciones.get("alt") or argumento
            return (f'<iframe src="{html.escape(argumento)}" title="{html.escape(titulo)}" '
                    f'loading="lazy" class="embebido"{ident}></iframe>\n')
        if nombre == "mermaid":
            # mermaid.js lo dibuja en el navegador; el código queda a mano para quien no ve el
            # dibujo y como respaldo si la librería no carga.
            estado.mermaid = True
            codigo = html.escape(cuerpo.strip("\n"))
            pie = opciones.get("caption") or argumento
            return (f'<figure class="mermaid-figura"{ident}><pre class="mermaid">{codigo}</pre>'
                    + (f"<figcaption>{self._md_linea(estado, pie)}</figcaption>" if pie else "")
                    + '<details class="mermaid-fuente"><summary>Código del diagrama</summary>'
                    f'<pre><code class="language-mermaid">{codigo}</code></pre></details></figure>\n')
        if nombre in _SIN_SALIDA:
            return ""
        if nombre in _CONTENEDORES:
            titulo = argumento or opciones.get("title", "")
            interior = self._md(estado, cuerpo, desde)
            if nombre in ("solution", "dropdown"):
                resumen = titulo or ("Solución" if nombre == "solution" else "Ver más")
                return (f'<details class="{nombre}"{ident}><summary>{self._md_linea(estado, resumen)}'
                        f"</summary>\n{interior}</details>\n")
            if nombre in ("epigraph", "pull-quote", "blockquote", "highlights"):
                return f'<blockquote class="{nombre}"{ident}>\n{interior}</blockquote>\n'
            cabecera = f'<p class="contenedor-titulo"><strong>{self._md_linea(estado, titulo)}</strong></p>\n' if titulo else ""
            etiqueta = "aside" if nombre in ("margin", "sidebar", "aside") else "div"
            return f'<{etiqueta} class="{nombre}"{ident}>\n{cabecera}{interior}</{etiqueta}>\n'

        pista = sugerir(nombre, DIRECTIVAS, "{{{}}}")
        self._avisar(estado, f"la directiva {{{nombre}}} no tiene equivalente en SCORM{pista}: se muestra su contenido")
        return f'<div class="directiva-{html.escape(nombre)}"{ident}>\n{self._md(estado, cuerpo, desde)}</div>\n'

    def _figura(self, estado: EstadoPagina, nombre: str, argumento: str, opciones: dict[str, str],
                cuerpo: str, ident: str) -> str:
        src = self._url_recurso(estado, argumento)
        alt = opciones.get("alt")
        if alt is None:
            alt = re.sub(r"[*_`]", "", cuerpo.strip().split("\n")[0]) if cuerpo.strip() else ""
            if not alt:
                self._avisar(estado, f"la imagen «{argumento}» no tiene :alt: (texto alternativo)")
        estilo = f' style="width: {html.escape(opciones["width"])}"' if opciones.get("width") else ""
        img = f'<img src="{html.escape(src)}" alt="{html.escape(alt)}"{estilo}>'
        if nombre == "image":
            return (img.replace("<img", f"<img{ident}", 1) if ident else img) + "\n"
        epigrafe = f"<figcaption>{self._md(estado, cuerpo, estado.desde_cuerpo)}</figcaption>" if cuerpo.strip() else ""
        return f'<figure class="figura"{ident}>{img}{epigrafe}</figure>\n'

    def _tabla_de_lista(self, estado: EstadoPagina, cuerpo: str, opciones: dict[str, str]) -> str:
        tokens = self.md.parse(cuerpo, {"estado": estado})
        filas: list[list[str]] = []
        profundidad = 0
        inicio = 0
        for i, t in enumerate(tokens):
            if t.type == "bullet_list_open":
                profundidad += 1
            elif t.type == "bullet_list_close":
                profundidad -= 1
            elif t.type == "list_item_open" and profundidad == 1:
                filas.append([])
            elif t.type == "list_item_open" and profundidad == 2:
                inicio = i + 1
            elif t.type == "list_item_close" and profundidad == 2:
                celda = self.md.renderer.render(tokens[inicio:i], self.md.options, {"estado": estado})
                filas[-1].append(celda.strip())
        if not filas:
            return self._md(estado, cuerpo, estado.origen)
        encabezados = int(opciones.get("header-rows", "0") or 0)
        partes = ["<table>"]
        for n, fila in enumerate(filas):
            celda = "th" if n < encabezados else "td"
            partes.append("<tr>" + "".join(f"<{celda}>{c}</{celda}>" for c in fila) + "</tr>")
        partes.append("</table>")
        return "".join(partes)

    # -- dibu ----------------------------------------------------------------

    def _dibu(self, estado: EstadoPagina, fuente: str, opciones: dict[str, str], origen: str) -> str:
        bloques = bloques_dibu(fuente)
        estilo = f' style="width: {html.escape(opciones["width"])}"' if opciones.get("width") else ""
        imagenes = []
        for n, bloque in enumerate(bloques):
            if opciones.get("theme"):
                bloque = {**bloque, "theme": opciones["theme"]}
            clave = self.lote_dibu.pedir(bloque)
            alt = (opciones.get("alt") or bloque.get("title") or opciones.get("caption")
                   or f"Diagrama {bloque.get('type')}")
            ruta = f"{CARPETA_DIAGRAMAS}/dibu-{clave}.svg"
            ok = f'<img class="dibu" src="{html.escape(self.relativa(estado, ruta))}" alt="{html.escape(str(alt))}"{estilo}>'
            fallo = (f'<pre class="dibu-sin-dibujar" aria-label="Diagrama sin dibujar"><code>'
                     f"{html.escape(yaml.safe_dump(bloque, allow_unicode=True, sort_keys=False))}</code></pre>")
            marca = f"<!--dibu:{clave}:{len(estado.diagramas)}:{n}-->"
            estado.diagramas.append((marca, clave, ok, fallo, estado.linea))
            imagenes.append(marca)
        ident = self._atributos_id(estado, opciones)
        clase = " ".join(["dibu", opciones.get("class", ""), f"align-{opciones['align']}" if opciones.get("align") else ""]).split()
        epigrafe = f"<figcaption>{self._md_linea(estado, opciones['caption'])}</figcaption>" if opciones.get("caption") else ""
        return f'<figure class="{" ".join(clase)}"{ident}>{"".join(imagenes)}{epigrafe}</figure>\n'

    # -- cuestionarios (voight, idkfa) --------------------------------------

    def _voight(self, estado: EstadoPagina, argumento: str, opciones: dict[str, str], cuerpo: str) -> str:
        if argumento:
            ruta = (estado.base / argumento).resolve()
            if not ruta.is_file():
                raise FileNotFoundError(f"no existe el banco {argumento}")
            gift, origen = leer_banco(ruta), ruta.name
        elif cuerpo.strip():
            gift, origen = cuerpo, "banco en línea"
        else:
            raise ValueError("la directiva necesita un banco (archivo .gift/.xml) o preguntas GIFT en el cuerpo")
        avisos: list[str] = []
        preguntas = preguntas_de_banco(gift, avisos, origen)
        for aviso in avisos:
            self._avisar(estado, aviso)
        if not preguntas:
            raise ValueError(f"{origen} no tiene preguntas que el cuestionario sepa corregir")
        titulo = opciones.get("titulo") or opciones.get("title") or "Cuestionario"
        return self._cuestionario(estado, titulo, preguntas, opciones)

    def _idkfa(self, estado: EstadoPagina, argumento: str, opciones: dict[str, str]) -> str:
        if not argumento:
            raise ValueError("la directiva necesita la plantilla .c de idkfa como argumento")
        ruta = (estado.base / argumento).resolve()
        if not ruta.is_file():
            raise FileNotFoundError(f"no existe la plantilla {argumento}")
        variantes = int(opciones.get("variantes") or self.variantes_idkfa)
        avisos: list[str] = []
        preguntas = preguntas_de_idkfa(ruta, variantes, avisos, self.cache, self.resortear)
        for aviso in avisos:
            self._avisar(estado, aviso)
        titulo = opciones.get("titulo") or opciones.get("title") or "Seguimiento de código"
        return self._cuestionario(estado, titulo, preguntas, opciones, clase="idkfa")

    def _cuestionario(self, estado: EstadoPagina, titulo: str, preguntas: list[dict[str, Any]],
                      opciones: dict[str, str], clase: str = "voight") -> str:
        act_id = f"act-{len(estado.actividades) + 1}"
        nivel = min(estado.nivel + 1, 6)
        claves: list[dict[str, Any]] = []
        partes = [
            f'<section class="actividad cuestionario {clase}" id="{act_id}" data-actividad="{act_id}" '
            f'aria-labelledby="{act_id}-titulo">',
            f'<h{nivel} id="{act_id}-titulo">{self._md_linea(estado, titulo)}</h{nivel}>',
            '<form class="cuestionario-form" novalidate>',
        ]
        for i, q in enumerate(preguntas):
            qid = f"{act_id}-p{i + 1}"
            partes.append(f'<div class="pregunta" role="group" aria-labelledby="{qid}-e" data-pregunta="{i}">')
            partes.append(f'<div class="enunciado" id="{qid}-e"><span class="numero">{i + 1}.</span>'
                          f"{self._md(estado, q.get('prompt', ''))}</div>")
            clave: dict[str, Any] = {}
            if q["type"] == "true_false":
                for valor, texto in (("true", "Verdadero"), ("false", "Falso")):
                    partes.append(f'<label class="opcion"><input type="radio" name="{qid}" value="{valor}"> {texto}</label>')
                clave = {"tipo": "vf", "correcta": bool(q.get("correct"))}
            elif q["type"] == "multiple_choice":
                for j, opcion in enumerate(q.get("options", [])):
                    partes.append(f'<label class="opcion"><input type="radio" name="{qid}" value="{j}"> '
                                  f"<span>{self._md_linea(estado, opcion.get('text', ''))}</span></label>")
                clave = {"tipo": "opcion",
                         "correctas": [j for j, o in enumerate(q.get("options", [])) if o.get("correct")],
                         "retro": {str(j): self._md_linea(estado, o["feedback"])
                                   for j, o in enumerate(q.get("options", [])) if o.get("feedback")}}
                if q.get("sin_clave"):
                    clave["sin_clave"] = True
            elif q["type"] in ("short_answer", "numeric"):
                modo = ' inputmode="decimal"' if q["type"] == "numeric" else ""
                partes.append(f'<input type="text" name="{qid}" autocomplete="off"{modo} '
                              f'aria-label="Respuesta de la pregunta {i + 1}">')
                clave = ({"tipo": "corta", "respuestas": q.get("answers", [])} if q["type"] == "short_answer"
                         else {"tipo": "numerica", "respuestas": q.get("answers", [])})
            if q.get("feedback"):
                clave["general"] = self._md_linea(estado, q["feedback"])
            claves.append(clave)
            partes.append('<p class="retro" aria-live="polite"></p></div>')
        partes.append('<button type="submit" class="btn">Entregar</button>'
                      '<p class="resultado" aria-live="polite"></p></form></section>\n')
        evaluable = any(not c.get("sin_clave") for c in claves)
        peso = float(opciones.get("peso") or 1)
        ajustes = self._ajustes_cuestionario(estado, opciones)
        estado.actividades.append(Actividad(act_id, "cuestionario", titulo, evaluable, peso, claves, ajustes))
        return "\n".join(partes)

    def _ajustes_cuestionario(self, estado: EstadoPagina, opciones: dict[str, str]) -> dict[str, Any]:
        """Opciones de corrección del cuestionario; un valor que no se entiende se avisa y se ignora."""
        ajustes: dict[str, Any] = {}

        def avisar(opcion: str, esperado: str) -> None:
            self._avisar(estado, f":{opcion}: {opciones[opcion]!r} no es válido ({esperado}); se ignora")

        if "mezclar" in opciones:
            valor = _MEZCLAR.get(opciones["mezclar"].strip().lower() or "true")
            if valor is None:
                avisar("mezclar", "no, opciones, preguntas o todo")
            elif valor != "no":
                ajustes["mezclar"] = valor
        if "mostrar-correctas" in opciones:
            valor = _MOSTRAR.get(opciones["mostrar-correctas"].strip().lower() or "true")
            if valor is None:
                avisar("mostrar-correctas", "no, si o al-agotar")
            elif valor != "no":
                ajustes["mostrar"] = valor
        for opcion, minimo, maximo in (("intentos", 0, None), ("aprobacion", 0, 100)):
            if opcion not in opciones:
                continue
            try:
                numero = int(opciones[opcion])
                if numero < minimo or (maximo is not None and numero > maximo):
                    raise ValueError
            except ValueError:
                avisar(opcion, f"un entero de {minimo} a {maximo}" if maximo is not None else "un entero; 0 es sin límite")
                continue
            if opcion == "intentos" and numero == 0:
                continue
            ajustes[opcion] = numero
        if ajustes.get("mostrar") == "al-agotar" and "intentos" not in ajustes:
            self._avisar(estado, ":mostrar-correctas: al-agotar necesita :intentos:; las correctas no se muestran")
        return ajustes

    # -- deckard -------------------------------------------------------------

    def _deckard(self, estado: EstadoPagina, argumento: str, opciones: dict[str, str]) -> str:
        if not argumento:
            raise ValueError("la directiva necesita la carpeta, el ejercicio.yaml o el id del ejercicio")
        yml = ubicar_ejercicio(argumento, estado.base, self.bancos_deckard)
        ej = cargar_ejercicio(yml)
        if ej.get("publicar") is False:
            self._avisar(estado, f"el ejercicio {ej['id']} tiene `publicar: false` y se incluye igual")
        act_id = f"act-{len(estado.actividades) + 1}"
        nivel = min(estado.nivel + 1, 6)
        sub = min(nivel + 1, 6)
        titulo = str(opciones.get("titulo") or ej.get("titulo") or ej["id"])
        lenguaje = str(ej.get("lenguaje") or "c")
        meta = [f"Tema: {ej['tema']}" if ej.get("tema") else "",
                f"Bloom: {ej['bloom']}" if ej.get("bloom") else "",
                f"Tiempo estimado: {ej['minutos']} min" if ej.get("minutos") else ""]
        partes = [
            f'<section class="actividad ejercicio deckard" id="{act_id}" data-actividad="{act_id}" '
            f'aria-labelledby="{act_id}-titulo">',
            f'<h{nivel} id="{act_id}-titulo">{self._md_linea(estado, titulo)}</h{nivel}>',
        ]
        if any(meta):
            partes.append(f'<p class="meta">{html.escape(" · ".join(m for m in meta if m))}</p>')

        anterior = (estado.base, estado.desplazamiento, estado.nivel)
        estado.base, estado.desplazamiento = ej["carpeta"], nivel
        try:
            if ej["enunciado_md"].strip():
                partes.append(f'<div class="enunciado">{self._md(estado, ej["enunciado_md"])}</div>')
            else:
                self._avisar(estado, f"el ejercicio {ej['id']} no tiene enunciado")
        finally:
            estado.base, estado.desplazamiento, estado.nivel = anterior

        if str(ej.get("starter_code") or "").strip():
            partes.append(f"<h{sub}>Código inicial</h{sub}>")
            partes.append(self._codigo(str(ej["starter_code"]), lenguaje))
        if _verdadero(opciones.get("pistas"), True):
            for n, pista in enumerate(p for p in ej["pistas"] if p.strip()):
                partes.append(f'<details class="pista"><summary>Pista {n + 1}</summary>'
                              f"{self._md(estado, pista)}</details>")
        visibilidad = visibilidad_solucion(ej, opciones.get("solucion"))
        if ej["solucion_c"].strip() and visibilidad == "publica":
            partes.append(f"<h{sub}>Solución</h{sub}>")
            partes.append(self._codigo(ej["solucion_c"], lenguaje))
        elif ej["solucion_c"].strip() and visibilidad == "desplegable":
            partes.append(f'<details class="solucion"><summary>Ver la solución</summary>'
                          f"{self._codigo(ej['solucion_c'], lenguaje)}</details>")
        partes.append('<button type="button" class="btn marcar">Marcar como realizado</button>'
                      '<p class="resultado" aria-live="polite"></p></section>\n')
        estado.actividades.append(Actividad(act_id, "ejercicio", titulo, evaluable=False))
        return "\n".join(partes)

    # -- página --------------------------------------------------------------

    def renderizar(self, archivo: Path) -> tuple[str, EstadoPagina]:
        """HTML del cuerpo de una página (con marcas de dibu pendientes) y su estado."""
        estado = EstadoPagina(archivo=archivo, salida=self.salidas[archivo], base=archivo.parent)
        texto = archivo.read_text(encoding="utf-8", errors="replace")
        env = {"estado": estado}
        tokens = self.md.parse(texto, env)
        estado.tiene_h1 = any(t.type == "heading_open" and t.tag == "h1" for t in tokens)
        cuerpo = self.md.renderer.render(tokens, self.md.options, env)
        return cuerpo, estado
