"""Lo que `from-myst` les pide a las herramientas del ecosistema.

Cada formato lo resuelve su dueño, invocado por línea de comandos (desde un `uv tool`
aislado no se los puede importar):

- **dibu** dibuja los diagramas: todos los bloques del sitio van en un solo `dibu batch`.
- **voight** lee los bancos de preguntas: `convert xml-to-gift` para Moodle XML y
  `convert gift-to-json` (vía `gift_quiz.parsear_gift`) para GIFT.
- **idkfa** sortea y verifica las variantes de una plantilla de tracing (`idkfa -t … --json`);
  su Moodle XML pasa por voight como cualquier otro banco.
- **deckard**: su `ejercicio.yaml` es un formato de archivo; se lee igual que `deckard`
  (`cargar_ejercicio`): `enunciado.md` y `solucion.c` al lado del YAML tienen prioridad.

Si falta una herramienta, cada función lo dice en `avisos` y hace lo posible sin ella.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import yaml

from .eco_idkfa import parse_idkfa_template
from .gift_quiz import parsear_gift
from .herramientas import binario, sugerir

LENGUAJES_DIBU = ("estructura", "statics", "dibu")


# ---------------------------------------------------------------------------
# caché entre conversiones
# ---------------------------------------------------------------------------

class Cache:
    """Resultados de idkfa y dibu guardados entre conversiones (`raiz` None: sin caché).

    - idkfa: el GIFT de las variantes, por plantilla y cantidad. Además de ahorrar el sorteo
      (compilar y correr cada variante), mantiene las mismas preguntas al republicar el curso:
      un sorteo nuevo cambiaría la respuesta correcta de lo que los alumnos ya entregaron.
    - dibu: cada SVG, por bloque y theme, en una carpeta por versión de dibu.
    """

    def __init__(self, raiz: Path | None) -> None:
        self.raiz = raiz
        self.usadas: dict[str, int] = {"idkfa": 0, "dibu": 0}

    def _ruta(self, tipo: str, clave: str) -> Path | None:
        return self.raiz / tipo / clave if self.raiz else None

    def leer(self, tipo: str, clave: str) -> str | None:
        ruta = self._ruta(tipo, clave)
        if ruta is None or not ruta.is_file():
            return None
        self.usadas[tipo.split("/")[0]] += 1
        return ruta.read_text(encoding="utf-8")

    def guardar(self, tipo: str, clave: str, texto: str) -> None:
        ruta = self._ruta(tipo, clave)
        if ruta is None:
            return
        try:
            ruta.parent.mkdir(parents=True, exist_ok=True)
            ruta.write_text(texto, encoding="utf-8")
        except OSError:
            pass  # una caché que no se puede escribir no impide convertir


def _hash(*partes: str | bytes) -> str:
    h = hashlib.sha1()
    for parte in partes:
        h.update(parte if isinstance(parte, bytes) else parte.encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()[:16]


# ---------------------------------------------------------------------------
# dibu
# ---------------------------------------------------------------------------

class LoteDibu:
    """Junta los bloques de dibu de todo el sitio y los dibuja con un solo `dibu batch`."""

    def __init__(self, tema: str | None = None, cache: Cache | None = None) -> None:
        self.tema = tema
        self.cache = cache or Cache(None)
        self._pedidos: dict[str, dict[str, Any]] = {}

    def pedir(self, bloque: dict[str, Any]) -> str:
        """Registra un bloque y devuelve su clave (el SHA-1 del theme y su JSON canónico)."""
        canonico = json.dumps(bloque, sort_keys=True, ensure_ascii=False)
        clave = _hash(self.tema or "", canonico)[:12]
        self._pedidos.setdefault(clave, bloque)
        return clave

    def __len__(self) -> int:
        return len(self._pedidos)

    def dibujar(self) -> dict[str, str | Exception]:
        """Clave → SVG, o la excepción que explica por qué no se pudo dibujar."""
        if not self._pedidos:
            return {}
        dibu = binario("dibu")
        if not dibu:
            falta = FileNotFoundError("dibu no está instalado (cargo install o SCORM_TOOLS_DIBU)")
            return {clave: falta for clave in self._pedidos}
        resultado: dict[str, str | Exception] = {}
        carpeta = f"dibu/{_version_dibu(dibu)}"
        for clave in self._pedidos:
            svg = self.cache.leer(carpeta, f"{clave}.svg")
            if svg is not None:
                resultado[clave] = svg
        claves = [c for c in self._pedidos if c not in resultado]
        if not claves:
            return resultado
        entrada = "".join(
            json.dumps({"id": clave, "block": self._pedidos[clave]}, ensure_ascii=False) + "\n"
            for clave in claves
        )
        comando = [dibu, "batch"] + (["--theme", self.tema] if self.tema else [])
        try:
            proc = subprocess.run(comando, input=entrada, text=True, capture_output=True,
                                  timeout=300, check=False)
        except (OSError, subprocess.SubprocessError) as exc:
            return {**resultado, **{clave: exc for clave in claves}}
        if proc.returncode != 0 and not proc.stdout.strip():
            error = RuntimeError(proc.stderr.strip() or f"dibu batch terminó con código {proc.returncode}")
            return {**resultado, **{clave: error for clave in claves}}

        for posicion, linea in enumerate(l for l in proc.stdout.splitlines() if l.strip()):
            try:
                resp = json.loads(linea)
            except json.JSONDecodeError:
                continue
            # Una línea que dibu no pudo leer vuelve sin id: se ubica por su posición.
            clave = resp.get("id") or (claves[posicion] if posicion < len(claves) else "")
            if not clave:
                continue
            if resp.get("svg"):
                resultado[clave] = resp["svg"]
                self.cache.guardar(carpeta, f"{clave}.svg", resp["svg"])
            else:
                resultado[clave] = ValueError(resp.get("error") or "dibu no devolvió el diagrama")
        for clave in claves:
            resultado.setdefault(clave, RuntimeError("dibu no respondió por este bloque"))
        return resultado


def _version_dibu(dibu: str) -> str:
    """`dibu --version` hecho nombre de carpeta: otra versión puede dibujar distinto."""
    try:
        proc = subprocess.run([dibu, "--version"], text=True, capture_output=True, timeout=30, check=False,
                              stdin=subprocess.DEVNULL)
        version = proc.stdout.strip().split()[-1] if proc.stdout.strip() else "desconocida"
    except (OSError, subprocess.SubprocessError):
        version = "desconocida"
    return re.sub(r"[^A-Za-z0-9.\-]+", "-", version)


def bloques_dibu(fuente: str) -> list[dict[str, Any]]:
    """Interpreta el YAML (o JSON) de un bloque de dibu; una lista son varios diagramas apilados."""
    datos = yaml.safe_load(fuente)
    bloques = datos if isinstance(datos, list) else [datos]
    if not bloques or not all(isinstance(b, dict) and b.get("type") for b in bloques):
        raise ValueError("un bloque de dibu es un mapa YAML con `type` (o una lista de ellos)")
    return bloques


# ---------------------------------------------------------------------------
# voight: bancos de preguntas
# ---------------------------------------------------------------------------

_A_ASCII = {chr(c): chr(c - 0xFEE0) for c in range(0xFF01, 0xFF5F)}
_A_ASCII.update({"⩵": "==", ";": ";", "·": " ", " ": " ", " ": " "})
_CODIGO = re.compile(r"(?P<fence>```[^\n`]*\n.*?```)|(?P<linea>(?<!`)`[^`\n]+`(?!`))", re.S)


def restaurar_codigo(texto: str) -> str:
    """Deshace la protección del código de los bancos de voight (fullwidth, `·` y `↵`).

    Es la transformación inversa de `voight.core.codigo` (contrato en
    `voight/docs/caracteres_especiales.md`), aplicada solo dentro de las secciones de código:
    el banco la necesita para GIFT y Moodle, la página HTML no.
    """
    def restaurar(m: re.Match) -> str:
        lineas = m.group(0).split("\n")
        salida = []
        for i, linea in enumerate(lineas):
            if i < len(lineas) - 1 and linea.endswith("↵"):
                linea = linea[:-1]
            elif linea == "↵":
                linea = ""
            salida.append("".join(_A_ASCII.get(c, c) for c in linea))
        return "\n".join(salida)

    return _CODIGO.sub(restaurar, texto)


def _gift_desde_xml(ruta: Path) -> str:
    voight = binario("voight")
    if not voight:
        raise FileNotFoundError(
            f"{ruta.name} es Moodle XML y convertirlo es tarea de voight, que no está instalado"
        )
    proc = subprocess.run([voight, "convert", "xml-to-gift", str(ruta)], text=True,
                          capture_output=True, timeout=120, check=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        raise ValueError(f"voight no pudo convertir {ruta.name}: {proc.stderr.strip() or 'salida vacía'}")
    return proc.stdout


def preguntas_de_banco(gift: str, avisos: list[str], origen: str) -> list[dict[str, Any]]:
    """Preguntas corregibles de un banco GIFT (las omitidas se informan en `avisos`)."""
    leidas = parsear_gift(gift)
    avisos.extend(f"{origen}: se omitió «{o['titulo']}»: {o['motivo']}" for o in leidas.omitidas)
    preguntas = []
    for q in leidas.preguntas:
        q = dict(q)
        q["prompt"] = restaurar_codigo(re.sub(r"^\[(markdown|html|plain|moodle)\]", "", q.get("prompt", "")))
        if "options" in q:
            q["options"] = [{**o, "text": restaurar_codigo(o.get("text", ""))} for o in q["options"]]
        preguntas.append(q)
    return preguntas


def leer_banco(ruta: Path) -> str:
    """Texto GIFT de un banco: un `.gift`/`.txt` tal cual, un `.xml` convertido por voight."""
    if ruta.suffix.lower() == ".xml":
        return _gift_desde_xml(ruta)
    return ruta.read_text(encoding="utf-8", errors="replace")


# ---------------------------------------------------------------------------
# idkfa: plantillas de tracing
# ---------------------------------------------------------------------------

def preguntas_de_idkfa(plantilla: Path, variantes: int, avisos: list[str],
                       cache: Cache | None = None, resortear: bool = False) -> list[dict[str, Any]]:
    """Variantes sorteadas y verificadas por idkfa; sin idkfa, la plantilla leída tal cual.

    Las variantes de un sorteo anterior se toman de `cache` (salvo con `resortear`). Una pregunta
    sin clave (`correcta` por expresión que solo idkfa sabe resolver) lleva `sin_clave`: la
    actividad registra la respuesta pero no emite veredicto.
    """
    cache = cache or Cache(None)
    clave = f"{_hash(plantilla.read_bytes(), str(variantes))}.gift"
    if not resortear:
        guardado = cache.leer("idkfa", clave)
        if guardado is not None:
            preguntas = preguntas_de_banco(guardado, avisos, plantilla.name)
            if preguntas:
                return preguntas
    idkfa, voight = binario("idkfa"), binario("voight")
    if idkfa and voight:
        with tempfile.TemporaryDirectory(prefix="scorm-idkfa-") as tmp:
            salida = Path(tmp) / "variantes.xml"
            try:
                proc = subprocess.run(
                    [idkfa, "-t", str(plantilla), "-n", str(variantes), "--json", "-o", str(salida)],
                    text=True, capture_output=True, timeout=300, check=False, cwd=tmp,
                )
                informe = json.loads(proc.stdout) if proc.stdout.strip() else {}
            except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
                informe, proc = {"errores": [str(exc)]}, None
            if proc is not None and proc.returncode == 0 and informe.get("ok") and salida.is_file():
                gift = _gift_desde_xml(salida)
                preguntas = preguntas_de_banco(gift, avisos, plantilla.name)
                if preguntas:
                    cache.guardar("idkfa", clave, gift)
                    return preguntas
            detalle = "; ".join(str(e.get("razon", e)) if isinstance(e, dict) else str(e)
                                for e in informe.get("errores") or []) or (
                proc.stderr.strip()[-300:] if proc is not None else "")
            avisos.append(f"{plantilla.name}: idkfa no generó variantes ({detalle or 'sin detalle'}); "
                          "se usa la plantilla sin sortear")
    else:
        falta = " ni ".join(n for n, b in (("idkfa", idkfa), ("voight", voight)) if not b)
        avisos.append(f"{plantilla.name}: sin {falta} instalado se usa la plantilla sin sortear "
                      "(los valores quedan como en el archivo)")

    fuente = plantilla.read_text(encoding="utf-8", errors="replace")
    datos = parse_idkfa_template(fuente)
    # Los bloques /*var*/, /*correcta*/, /*distractors*/… son metadatos de idkfa, no código.
    codigo = re.sub(r"/\*[a-z_]+[ \t]*\n.*?\*/", "", datos["code"], flags=re.S)
    codigo = re.sub(r"\n(?:[ \t]*\n){2,}", "\n\n", codigo)
    # La consigna son los comentarios `// ` (los `//#` son notas para el docente).
    consignas = [m.group(1).strip() for m in re.finditer(r"^//(?!#)\s*(.+)$", fuente, re.M)
                 if not set(m.group(1).strip()) <= set("-=")]
    enunciado = "\n\n".join(consignas) or datos["prompt"]
    prompt = f"{enunciado}\n\n```c\n{codigo.strip()}\n```"
    opciones = [{"text": o, "correct": False} for o in datos["options"]]
    pregunta: dict[str, Any] = {"title": datos["name"], "prompt": prompt, "type": "multiple_choice"}
    if datos["correcta"]:
        posicion = sum(ord(c) for c in datos["name"]) % (len(opciones) + 1)
        opciones.insert(posicion, {"text": datos["correcta"], "correct": True})
    else:
        pregunta["sin_clave"] = True
        avisos.append(f"{plantilla.name}: la respuesta correcta la calcula idkfa al sortear; "
                      "la actividad registra la elección sin calificarla")
    pregunta["options"] = opciones
    return [pregunta]


# ---------------------------------------------------------------------------
# deckard: ejercicios del banco
# ---------------------------------------------------------------------------

_VISIBILIDADES = ("oculta", "protegida", "desplegable", "publica")


def ubicar_ejercicio(referencia: str, base: Path, bancos: list[Path]) -> Path:
    """`ejercicio.yaml` de una referencia: una ruta (a la carpeta o al YAML) o un id del banco."""
    candidata = (base / referencia).resolve()
    if candidata.is_dir():
        candidata = candidata / "ejercicio.yaml"
    if candidata.is_file():
        return candidata
    ids: list[str] = []
    for banco in bancos:
        for yml in sorted(banco.rglob("ejercicio.yaml")):
            if yml.parent.name == referencia:
                return yml
            try:
                datos = yaml.safe_load(yml.read_text(encoding="utf-8")) or {}
            except (OSError, yaml.YAMLError):
                continue
            ident = str(datos.get("id") or yml.parent.name) if isinstance(datos, dict) else yml.parent.name
            if ident == referencia:
                return yml
            ids.append(ident)
    donde = f" ni en los bancos {', '.join(str(b) for b in bancos)}" if bancos else " (indicá el banco con --banco-deckard)"
    raise FileNotFoundError(
        f"no se encontró el ejercicio deckard «{referencia}» junto a la página{donde}{sugerir(referencia, ids, '«{}»')}"
    )


def cargar_ejercicio(yml: Path) -> dict[str, Any]:
    """Los campos que la página muestra, leídos como `deckard.core.bank.cargar_ejercicio`."""
    datos = yaml.safe_load(yml.read_text(encoding="utf-8")) or {}
    if not isinstance(datos, dict):
        raise ValueError(f"{yml} tiene que ser un mapa de campos (id:, titulo:, …)")
    carpeta = yml.parent
    enunciado = carpeta / "enunciado.md"
    datos["enunciado_md"] = (enunciado.read_text(encoding="utf-8") if enunciado.is_file()
                             else str(datos.get("enunciado_md") or datos.get("enunciado") or ""))
    solucion = carpeta / "solucion.c"
    datos["solucion_c"] = (solucion.read_text(encoding="utf-8") if solucion.is_file()
                           else str(datos.get("solucion_c") or ""))
    pistas = datos.get("pistas") or []
    datos["pistas"] = [str(p.get("texto") or p.get("pista") or "") if isinstance(p, dict) else str(p)
                       for p in (pistas if isinstance(pistas, list) else [pistas])]
    datos["id"] = str(datos.get("id") or carpeta.name)
    datos["carpeta"] = carpeta
    return datos


def visibilidad_solucion(ejercicio: dict[str, Any], pedida: str | None) -> str:
    """La más restrictiva entre la del ejercicio y la de la directiva.

    `protegida` cuenta como `oculta`: un paquete SCORM se descarga entero, no hay forma de
    proteger una parte.
    """
    propia = str(ejercicio.get("visibilidad_solucion") or "desplegable")
    niveles = [propia] + ([pedida] if pedida else [])
    indices = [_VISIBILIDADES.index(n) if n in _VISIBILIDADES else 0 for n in niveles]
    elegida = _VISIBILIDADES[min(indices)]
    return "oculta" if elegida == "protegida" else elegida
