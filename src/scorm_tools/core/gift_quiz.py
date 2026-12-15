"""Lectura de bancos GIFT para el cuestionario SCORM autoevaluable (`from-gift`).

Interpreta los tipos que el cuestionario sabe corregir: opción múltiple, verdadero/falso,
respuesta corta y numérica. Todo lo demás (emparejamiento, ensayo, respuestas incrustadas,
descripciones) se informa en `omitidas` con su motivo: antes se descartaba en silencio y un
banco de cuatro preguntas terminaba con dos, sin ningún aviso.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .herramientas import binario

_DEL_ESCAPE = re.compile(r"\\([{}=~#:%\\])")


@dataclass
class ResultadoGift:
    preguntas: List[Dict[str, Any]] = field(default_factory=list)
    omitidas: List[Dict[str, str]] = field(default_factory=list)


def _quitar_escapes(texto: str) -> str:
    return _DEL_ESCAPE.sub(r"\1", texto).strip()


def _bloques(gift_text: str) -> List[str]:
    """Separa el banco en preguntas: una línea vacía corta el bloque solo si las llaves cierran."""
    bloques: List[str] = []
    actual: List[str] = []
    profundidad = 0
    for linea in gift_text.splitlines():
        if linea.strip().startswith("//"):
            continue
        if not linea.strip() and profundidad <= 0:
            if actual:
                bloques.append("\n".join(actual).strip())
                actual = []
            continue
        actual.append(linea)
        profundidad += _delta_llaves(linea)
    if actual:
        bloques.append("\n".join(actual).strip())
    return [b for b in bloques if b]


def _delta_llaves(texto: str) -> int:
    delta, escapado = 0, False
    for ch in texto:
        if escapado:
            escapado = False
        elif ch == "\\":
            escapado = True
        elif ch == "{":
            delta += 1
        elif ch == "}":
            delta -= 1
    return delta


def _grupos_de_llaves(texto: str) -> List[Tuple[int, int]]:
    """Posiciones (abre, cierra) de los grupos `{...}` de primer nivel, ignorando los escapados."""
    grupos: List[Tuple[int, int]] = []
    profundidad, inicio, escapado = 0, -1, False
    for i, ch in enumerate(texto):
        if escapado:
            escapado = False
        elif ch == "\\":
            escapado = True
        elif ch == "{":
            if profundidad == 0:
                inicio = i
            profundidad += 1
        elif ch == "}" and profundidad > 0:
            profundidad -= 1
            if profundidad == 0:
                grupos.append((inicio, i))
    return grupos


def _partir_sin_escapar(texto: str, separadores: str) -> List[Tuple[str, str]]:
    """Trocea por marcadores no escapados; devuelve [(marcador, contenido)] (el primero, sin marcador, va con '')."""
    partes: List[Tuple[str, str]] = []
    marcador, buffer, escapado = "", [], False
    for ch in texto:
        if escapado:
            buffer.append(ch)
            escapado = False
        elif ch == "\\":
            buffer.append(ch)
            escapado = True
        elif ch in separadores:
            partes.append((marcador, "".join(buffer)))
            marcador, buffer = ch, []
        else:
            buffer.append(ch)
    partes.append((marcador, "".join(buffer)))
    return partes


def _separar_retroalimentacion(texto: str) -> Tuple[str, str]:
    """`respuesta # comentario` -> (respuesta, comentario), respetando `\\#`."""
    partes = _partir_sin_escapar(texto, "#")
    cuerpo = partes[0][1]
    comentario = " ".join(c for _, c in partes[1:])
    return _quitar_escapes(cuerpo), _quitar_escapes(comentario)


def _numero(texto: str) -> Optional[float]:
    try:
        return float(texto.strip().replace(",", "."))
    except ValueError:
        return None


def _interpretar_numerica(cuerpo: str) -> Optional[List[Dict[str, float]]]:
    """`#4`, `#4:0.5`, `#1..3` o varias alternativas `#=1.5:0.1 =2`."""
    respuestas: List[Dict[str, float]] = []
    for _, item in _partir_sin_escapar(cuerpo.lstrip("#").strip() or "", "="):
        item = _separar_retroalimentacion(item)[0]
        if not item:
            continue
        if ".." in item:
            minimo, _, maximo = item.partition("..")
            a, b = _numero(minimo), _numero(maximo)
            if a is None or b is None:
                return None
            respuestas.append({"min": min(a, b), "max": max(a, b)})
            continue
        valor, _, tolerancia = item.partition(":")
        v = _numero(valor)
        t = _numero(tolerancia) if tolerancia else 0.0
        if v is None or t is None:
            return None
        respuestas.append({"value": v, "tolerance": abs(t)})
    return respuestas or None


_VERDADERO_FALSO = re.compile(r"^(T|F|TRUE|FALSE)\s*(?:#\s*(?P<uno>[^#].*?))?\s*(?:####\s*(?P<general>.*))?$", re.I | re.S)


def _interpretar_respuestas(prompt: str, titulo: str, cuerpo: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """Devuelve (pregunta, motivo_de_omision)."""
    crudo = cuerpo.strip()
    if not crudo:
        return None, "pregunta de ensayo (sin respuesta que corregir)"
    if "->" in crudo:
        return None, "emparejamiento (no soportado por el cuestionario)"

    m = _VERDADERO_FALSO.match(crudo)
    if m:
        pregunta = {
            "title": titulo or "Verdadero o Falso",
            "prompt": prompt,
            "type": "true_false",
            "correct": m.group(1).upper() in ("T", "TRUE"),
        }
        comentario = m.group("uno") or m.group("general")
        if comentario:
            pregunta["feedback"] = _quitar_escapes(comentario)
        return pregunta, ""

    if crudo.startswith("#"):
        respuestas = _interpretar_numerica(crudo)
        if respuestas is None:
            return None, "respuesta numérica que no se pudo interpretar"
        return {"title": titulo or "Numérica", "prompt": prompt, "type": "numeric", "answers": respuestas}, ""

    opciones = []
    for marcador, texto in _partir_sin_escapar(crudo, "=~"):
        if not marcador:
            continue
        texto = re.sub(r"^\s*%-?\d+(?:\.\d+)?%", "", texto)  # el crédito parcial no se modela
        respuesta, comentario = _separar_retroalimentacion(texto)
        if not respuesta:
            continue
        opcion = {"text": respuesta, "correct": marcador == "="}
        if comentario:
            opcion["feedback"] = comentario
        opciones.append(opcion)
    if not opciones:
        return None, "respuestas que no se pudieron interpretar"
    if all(o["correct"] for o in opciones):
        return {
            "title": titulo or "Respuesta corta",
            "prompt": prompt,
            "type": "short_answer",
            "answers": [o["text"] for o in opciones],
        }, ""
    return {"title": titulo or "Opción Múltiple", "prompt": prompt, "type": "multiple_choice", "options": opciones}, ""


def _texto_voight(campo: Any) -> str:
    if isinstance(campo, dict):
        return str(campo.get("text") or "").strip()
    return str(campo or "").strip()


def _parsear_con_voight(gift_text: str) -> Optional[ResultadoGift]:
    """Delega el parseo GIFT al dueño (`voight convert gift-to-json -`) si está disponible."""
    voight_bin = binario("voight")
    if not voight_bin:
        return None
    try:
        proc = subprocess.run(
            [voight_bin, "convert", "gift-to-json", "-"],
            input=gift_text,
            text=True,
            capture_output=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or not data.get("success"):
        return None

    bloques_crudos = [b for b in _bloques(gift_text) if not b.lstrip().upper().startswith("$CATEGORY")]
    resultado = ResultadoGift()
    idx_bloque = 0
    for q in data.get("questions", []):
        if not isinstance(q, dict):
            continue
        tipo = q.get("type", "")
        if tipo == "Category":
            continue
        bloque_raw = bloques_crudos[idx_bloque] if idx_bloque < len(bloques_crudos) else ""
        idx_bloque += 1
        titulo = str(q.get("title") or "").strip()
        prompt = _texto_voight(q.get("stem"))
        etiqueta = titulo or prompt[:40].replace("\n", " ")

        if q.get("hasEmbeddedAnswers"):
            grupos = _grupos_de_llaves(bloque_raw) if bloque_raw else []
            prefijo = f"{len(grupos)} respuestas incrustadas" if len(grupos) > 1 else "respuestas incrustadas"
            resultado.omitidas.append({
                "titulo": etiqueta,
                "motivo": f"{prefijo} en el enunciado (cloze), no soportadas por el cuestionario",
            })
            continue
        if tipo == "Description":
            resultado.omitidas.append({"titulo": etiqueta, "motivo": "sin bloque de respuestas { }: es una descripción"})
            continue
        if tipo == "Essay":
            resultado.omitidas.append({"titulo": etiqueta, "motivo": "pregunta de ensayo (sin respuesta que corregir)"})
            continue
        if tipo == "Matching":
            resultado.omitidas.append({"titulo": etiqueta, "motivo": "emparejamiento (no soportado por el cuestionario)"})
            continue

        if tipo == "TF":
            is_true = bool(q.get("isTrue"))
            pregunta: Dict[str, Any] = {
                "title": titulo or "Verdadero o Falso",
                "prompt": prompt,
                "type": "true_false",
                "correct": is_true,
            }
            fb = _texto_voight(q.get("trueFeedback") if is_true else q.get("falseFeedback")) or _texto_voight(q.get("globalFeedback"))
            if fb:
                pregunta["feedback"] = fb
            resultado.preguntas.append(pregunta)
        elif tipo == "MC":
            opciones = []
            for c in q.get("choices", []):
                txt = _texto_voight(c.get("text"))
                if not txt:
                    continue
                op: Dict[str, Any] = {"text": txt, "correct": bool(c.get("is_correct"))}
                fb = _texto_voight(c.get("feedback"))
                if fb:
                    op["feedback"] = fb
                opciones.append(op)
            if not opciones:
                resultado.omitidas.append({"titulo": etiqueta, "motivo": "respuestas que no se pudieron interpretar"})
            else:
                resultado.preguntas.append({
                    "title": titulo or "Opción Múltiple",
                    "prompt": prompt,
                    "type": "multiple_choice",
                    "options": opciones,
                })
        elif tipo == "Short":
            answers = [_texto_voight(c.get("text")) for c in q.get("choices", []) if _texto_voight(c.get("text"))]
            if not answers:
                resultado.omitidas.append({"titulo": etiqueta, "motivo": "respuestas que no se pudieron interpretar"})
            else:
                resultado.preguntas.append({
                    "title": titulo or "Respuesta corta",
                    "prompt": prompt,
                    "type": "short_answer",
                    "answers": answers,
                })
        elif tipo == "Numerical":
            respuestas: List[Dict[str, float]] = []
            invalida = False
            for c in q.get("choices", []):
                raw = _texto_voight(c.get("text"))
                parsed = _interpretar_numerica("#" + raw) if raw else None
                if not parsed:
                    invalida = True
                    break
                respuestas.extend(parsed)
            if not q.get("choices") and bloque_raw:
                grupos = _grupos_de_llaves(bloque_raw)
                if len(grupos) == 1:
                    abre, cierra = grupos[0]
                    parsed = _interpretar_numerica(bloque_raw[abre + 1:cierra].strip())
                    if parsed:
                        respuestas = parsed
                        invalida = False
            if invalida or not respuestas:
                resultado.omitidas.append({"titulo": etiqueta, "motivo": "respuesta numérica que no se pudo interpretar"})
            else:
                resultado.preguntas.append({
                    "title": titulo or "Numérica",
                    "prompt": prompt,
                    "type": "numeric",
                    "answers": respuestas,
                })
        else:
            resultado.omitidas.append({"titulo": etiqueta, "motivo": f"tipo de pregunta no soportado ({tipo})"})
    return resultado


def parsear_gift(gift_text: str) -> ResultadoGift:
    delegado = _parsear_con_voight(gift_text)
    if delegado is not None:
        return delegado
    resultado = ResultadoGift()
    for bloque in _bloques(gift_text):
        if bloque.lstrip().upper().startswith("$CATEGORY"):
            continue  # directiva del banco, no una pregunta

        titulo = ""
        m_titulo = re.match(r"^::(.*?)::(.*)$", bloque, re.S)
        resto = bloque
        if m_titulo:
            titulo = _quitar_escapes(m_titulo.group(1))
            resto = m_titulo.group(2).strip()
        etiqueta = titulo or resto[:40].replace("\n", " ")

        grupos = _grupos_de_llaves(resto)
        if not grupos:
            resultado.omitidas.append({"titulo": etiqueta, "motivo": "sin bloque de respuestas { }: es una descripción"})
            continue
        if len(grupos) > 1:
            resultado.omitidas.append({
                "titulo": etiqueta,
                "motivo": f"{len(grupos)} respuestas incrustadas en el enunciado (cloze), no soportadas por el cuestionario",
            })
            continue

        abre, cierra = grupos[0]
        prompt = _quitar_escapes((resto[:abre] + " " + resto[cierra + 1:]).strip())
        pregunta, motivo = _interpretar_respuestas(prompt, titulo, resto[abre + 1:cierra])
        if pregunta is None:
            resultado.omitidas.append({"titulo": etiqueta, "motivo": motivo})
        else:
            resultado.preguntas.append(pregunta)
    return resultado
