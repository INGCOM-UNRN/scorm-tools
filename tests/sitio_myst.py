"""El sitio MyST de prueba que comparten los tests de from-myst y de preview."""

from __future__ import annotations

from pathlib import Path

PLANTILLA_IDKFA = """// ¿Qué imprime el programa?
#include <stdio.h>
#define __n__ 3
int main(void) {
    printf("%d", __n__ * 2);
    return 0;
}
// ¿Qué valor se imprime?

/*name
Doble de n
*/

/*var
n: range(2, 5)
*/

/*correcta
# __n__ * 2
*/

/*opciones
Error de compilación.
*/
"""


def escribir(raiz: Path, archivos: dict[str, str]) -> Path:
    for rel, texto in archivos.items():
        destino = raiz / rel
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(texto, encoding="utf-8")
    return raiz


def crear_sitio(tmp_path: Path) -> Path:
    """El sitio de prueba: índice con grupos, dibu, deckard, idkfa y voight."""
    raiz = tmp_path / "sitio"
    escribir(raiz, {
        "myst.yml": """version: 1
project:
  title: Programación I
  toc:
    - file: index.md
    - file: temas/arreglos.md
      children:
        - file: temas/practica.md
    - title: Evaluación
      children:
        - file: temas/quiz.md
""",
        "index.md": "---\ntitle: Bienvenida\nsubtitle: Arreglos en C\n---\n\nVer [los arreglos](temas/arreglos.md).\n\n"
                    ":::{note}\nUna **nota**.\n:::\n\n![Logo](img/logo.png)\n",
        "temas/arreglos.md": "(sec-arreglos)=\n# Arreglos\n\n```estructura\ntype: array\ntitle: Arreglo\nvalues: [1, 2]\n```\n\n"
                             ":::{dibu}\n:caption: La pila.\n:label: fig-pila\ntype: stack\nvalues: [3, 7]\n:::\n\n"
                             "Ver la {ref}`fig-pila` y {doc}`practica`.\n",
        "temas/practica.md": "# Práctica\n\nVolvé a [](#sec-arreglos).\n\n```{deckard} ../banco/contar-pares\n```\n\n"
                             "## Tracing\n\n:::{idkfa} ../plantillas/doble.c\n:::\n",
        "temas/quiz.md": "# Autoevaluación\n\n:::{voight} ../bancos/arreglos.gift\n:titulo: Arreglos\n:::\n\n"
                         "```{cuestionario}\n::VF::2 + 2 = 4 {T}\n```\n",
        "bancos/arreglos.gift": "::Indice::¿Primer índice? {=0 ~1 ~-1}\n\n::VF::Los arreglos conocen su tamaño. {F}\n\n"
                                "::Corta::¿Qué operador da el tamaño? {=sizeof}\n\n::Num::¿Bytes de int v[4]? {#16}\n",
        "plantillas/doble.c": PLANTILLA_IDKFA,
        "banco/contar-pares/ejercicio.yaml": "id: contar-pares\ntitulo: Contar pares\ntema: arreglos\nbloom: 3\nminutos: 15\n"
                                             "starter_code: int contar_pares(const int v[], int n);\n"
                                             "pistas: [Recorré el arreglo.]\nvisibilidad_solucion: desplegable\n",
        "banco/contar-pares/enunciado.md": "# Contar pares\n\nContá los pares.\n",
        "banco/contar-pares/solucion.c": "int contar_pares(const int v[], int n) { return 0; }\n",
    })
    (raiz / "img").mkdir()
    (raiz / "img" / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    return raiz
