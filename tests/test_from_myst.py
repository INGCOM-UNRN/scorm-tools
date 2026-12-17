"""from-myst: un sitio MyST con diagramas dibu, ejercicios deckard, tracing idkfa y cuestionarios voight.

Las herramientas del ecosistema se fijan con SCORM_TOOLS_<NOMBRE>: vacías (no instaladas) o un
dibu simulado que habla el protocolo de `dibu batch`. La prueba con idkfa, voight y dibu de
verdad corre solo si están en el PATH.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from scorm_tools.cli import app
from scorm_tools.core.myst_ecosistema import restaurar_codigo, visibilidad_solucion
from scorm_tools.core.myst_render import partir_opciones
from scorm_tools.core.validator import validate_package

from sitio_myst import escribir as _escribir

# Sin dibu, idkfa ni voight salvo que el test los simule (fixture de conftest.py).
pytestmark = pytest.mark.usefixtures("sin_herramientas")

runner = CliRunner()

DIBU_SIMULADO = """#!{python}
import json, sys
if "--version" in sys.argv:
    print("dibu 9.9.9")
    sys.exit(0)
with open(sys.argv[0] + ".llamadas", "a") as f:
    f.write(" ".join(sys.argv[1:]) + "\\n")
for linea in sys.stdin:
    pedido = json.loads(linea)
    bloque = pedido["block"]
    if bloque.get("type") == "roto":
        print(json.dumps({{"id": pedido["id"], "error": "tipo de bloque no soportado"}}))
    else:
        svg = '<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="x"><text>' + bloque["type"] + "</text></svg>"
        print(json.dumps({{"id": pedido["id"], "svg": svg}}))
"""


# idkfa y voight simulados: cada sorteo da una pregunta distinta (cuenta en sorteos.txt), para
# ver si la conversión volvió a sortear o reusó la caché.
IDKFA_SIMULADO = """#!{python}
import json, sys
from pathlib import Path
salida = Path(sys.argv[sys.argv.index("-o") + 1])
cuenta = Path(sys.argv[0]).with_name("sorteos.txt")
n = int(cuenta.read_text()) + 1 if cuenta.exists() else 1
cuenta.write_text(str(n))
salida.write_text("<quiz>sorteo %d</quiz>" % n)
print(json.dumps({{"ok": True, "errores": []}}))
"""

VOIGHT_SIMULADO = """#!{python}
import re, sys
if sys.argv[1:3] != ["convert", "xml-to-gift"]:
    sys.exit(1)  # gift-to-json: que parsee el respaldo propio
n = re.search(r"sorteo (\\d+)", open(sys.argv[3]).read()).group(1)
print("::Sorteo " + n + "::¿Cuánto vale n? {{=" + n + " ~0}}")
"""


@pytest.fixture
def idkfa_simulado(tmp_path, monkeypatch) -> Path:
    for nombre, fuente in (("idkfa", IDKFA_SIMULADO), ("voight", VOIGHT_SIMULADO)):
        script = tmp_path / f"{nombre}-simulado"
        script.write_text(fuente.format(python=sys.executable), encoding="utf-8")
        script.chmod(0o755)
        monkeypatch.setenv(f"SCORM_TOOLS_{nombre.upper()}", str(script))
    return tmp_path / "sorteos.txt"


@pytest.fixture
def dibu_simulado(tmp_path, monkeypatch) -> Path:
    script = tmp_path / "dibu-simulado"
    script.write_text(DIBU_SIMULADO.format(python=sys.executable), encoding="utf-8")
    script.chmod(0o755)
    monkeypatch.setenv("SCORM_TOOLS_DIBU", str(script))
    return script


def _convertir(sitio: Path, destino: Path, *extra: str) -> dict:
    res = runner.invoke(app, ["from-myst", str(sitio), str(destino), "--json", *extra])
    assert res.exit_code == 0, res.output
    datos = json.loads(res.output)
    assert datos["comando"] == "from-myst" and datos["schema_version"] == "1.0.0"
    return datos


def _config_pagina(pagina: Path) -> dict:
    m = re.search(r'<script type="application/json" id="scorm-pagina">(.*?)</script>', pagina.read_text(encoding="utf-8"), re.S)
    assert m
    return json.loads(m.group(1))


def test_el_sitio_queda_un_paquete_valido_y_accesible(sitio, tmp_path, dibu_simulado):
    destino = tmp_path / "curso"
    datos = _convertir(sitio, destino, "--build")
    assert (datos["paginas"], datos["actividades"], datos["diagramas"]) == (4, 4, 2)

    informe = validate_package(Path(datos["zip"]), a11y=True)
    assert informe.ok, informe.errors

    curso = yaml.safe_load((destino / "scorm.yaml").read_text(encoding="utf-8"))
    items = curso["organizations"][0]["items"]
    assert [i["title"] for i in items] == ["Bienvenida", "Arreglos", "Evaluación"]
    # Una página con hijos no se lanza: queda como primer hijo de su grupo.
    assert "resource" not in items[1] and items[1]["children"][0]["resource"] == "RES-TEMAS-ARREGLOS"
    # El umbral de aprobación va solo en las páginas con algo que calificar.
    assert "mastery_score" not in items[0]
    assert items[2]["children"][0]["mastery_score"] == 70

    with zipfile.ZipFile(datos["zip"]) as zf:
        nombres = set(zf.namelist())
    assert {"myst-scorm.js", "myst-scorm.css", "img/logo.png", "temas/quiz.html"} <= nombres


def test_build_valida_el_paquete_y_a11y_lo_revisa(sitio, tmp_path, dibu_simulado):
    datos = _convertir(sitio, tmp_path / "curso", "--build", "--a11y")
    assert datos["validacion"]["ok"] is True
    # El sitio de prueba tiene un alt genérico («Logo»): es un aviso, no un error.
    assert [h["regla"] for h in datos["validacion"]["accesibilidad"]] == ["alt-generico"]
    datos = _convertir(sitio, tmp_path / "otro", "--build", "--no-validate")
    assert datos["validacion"] is None


def test_un_salto_de_encabezado_falla_la_conversion_con_a11y(tmp_path):
    raiz = _escribir(tmp_path / "s", {"index.md": "# Inicio\n\n### Salto\n"})
    res = runner.invoke(app, ["from-myst", str(raiz), str(tmp_path / "curso"), "--build", "--a11y", "--json"])
    assert res.exit_code == 1
    assert any(h["regla"] == "encabezado-salto" for h in json.loads(res.output)["validacion"]["accesibilidad"])


def test_a11y_sin_build_es_un_error_de_uso(sitio, tmp_path):
    res = runner.invoke(app, ["from-myst", str(sitio), str(tmp_path / "curso"), "--a11y"])
    assert res.exit_code == 2


def test_el_manifiesto_lista_los_archivos_antes_que_las_dependencias(sitio, tmp_path):
    destino = tmp_path / "curso"
    _convertir(sitio, destino, "--build", "--scorm-version", "1.2")
    # with_suffix habría dejado «curso.zip» igual, pero con «curso-1.2» perdía el «.2».
    with zipfile.ZipFile(tmp_path / "curso.zip") as zf:
        manifiesto = zf.read("imsmanifest.xml").decode("utf-8")
    bloque = manifiesto[manifiesto.index('identifier="RES-INDEX"'):]
    bloque = bloque[: bloque.index("</resource>")]
    assert bloque.index("<file") < bloque.index("<dependency")


def test_el_zip_conserva_el_nombre_del_directorio(sitio, tmp_path):
    datos = _convertir(sitio, tmp_path / "curso-1.2", "--build")
    assert datos["zip"].endswith("curso-1.2.zip")


def test_dibu_dibuja_con_un_solo_lote_y_las_paginas_listan_sus_svg(sitio, tmp_path, dibu_simulado):
    destino = tmp_path / "curso"
    _convertir(sitio, destino)
    html = (destino / "temas" / "arreglos.html").read_text(encoding="utf-8")
    svgs = re.findall(r'src="\.\./(diagramas/dibu-[0-9a-f]{12}\.svg)"', html)
    assert len(svgs) == 2 and all((destino / s).is_file() for s in svgs)
    assert 'alt="Arreglo"' in html and "<figcaption>La pila.</figcaption>" in html
    curso = yaml.safe_load((destino / "scorm.yaml").read_text(encoding="utf-8"))
    recurso = next(r for r in curso["resources"] if r["href"] == "temas/arreglos.html")
    assert set(svgs) <= set(recurso["files"])


def test_un_bloque_que_dibu_rechaza_queda_como_yaml_con_aviso(tmp_path, dibu_simulado):
    raiz = _escribir(tmp_path / "s", {"index.md": "# Inicio\n\n```dibu\ntype: roto\n```\n"})
    datos = _convertir(raiz, tmp_path / "curso")
    assert datos["diagramas"] == 0
    assert any("tipo de bloque no soportado" in a for a in datos["avisos"])
    assert 'class="dibu-sin-dibujar"' in (tmp_path / "curso" / "index.html").read_text(encoding="utf-8")


def test_sin_dibu_los_diagramas_quedan_como_yaml(sitio, tmp_path):
    datos = _convertir(sitio, tmp_path / "curso")
    assert datos["diagramas"] == 0
    assert any("dibu no está instalado" in a and "2 diagrama(s)" in a for a in datos["avisos"])


def test_cuestionario_voight_lleva_las_claves_para_corregir(sitio, tmp_path):
    destino = tmp_path / "curso"
    _convertir(sitio, destino)
    config = _config_pagina(destino / "temas" / "quiz.html")
    assert config["aprobacion"] == 70
    banco, en_linea = config["actividades"]
    assert banco["titulo"] == "Arreglos" and banco["evaluable"]
    assert [c["tipo"] for c in banco["claves"]] == ["opcion", "vf", "corta", "numerica"]
    assert banco["claves"][0]["correctas"] == [0]
    assert banco["claves"][1]["correcta"] is False
    assert banco["claves"][2]["respuestas"] == ["sizeof"]
    assert banco["claves"][3]["respuestas"][0]["value"] == 16
    assert en_linea["claves"] == [{"tipo": "vf", "correcta": True}]


def test_deckard_muestra_el_ejercicio_y_solo_registra_completitud(sitio, tmp_path):
    destino = tmp_path / "curso"
    _convertir(sitio, destino)
    html = (destino / "temas" / "practica.html").read_text(encoding="utf-8")
    assert "Tema: arreglos · Bloom: 3 · Tiempo estimado: 15 min" in html
    # El `#` del enunciado queda debajo del título de la actividad (h2 → h3).
    assert '<h3 id="contar-pares">Contar pares</h3>' in html
    assert "<summary>Pista 1</summary>" in html and "<summary>Ver la solución</summary>" in html
    ejercicio = _config_pagina(destino / "temas" / "practica.html")["actividades"][0]
    assert ejercicio["tipo"] == "ejercicio" and ejercicio["evaluable"] is False


def test_deckard_por_id_en_el_banco_y_solucion_oculta(sitio, tmp_path):
    (sitio / "temas" / "practica.md").write_text(
        "# Práctica\n\n:::{deckard} contar-pares\n:solucion: oculta\n:::\n", encoding="utf-8")
    destino = tmp_path / "curso"
    _convertir(sitio, destino, "--banco-deckard", str(sitio / "banco"))
    html = (destino / "temas" / "practica.html").read_text(encoding="utf-8")
    assert "Contar pares" in html and "contar_pares(const int v[], int n) { return 0; }" not in html


def test_la_directiva_no_puede_publicar_una_solucion_mas_de_lo_que_permite_el_ejercicio():
    assert visibilidad_solucion({"visibilidad_solucion": "desplegable"}, "publica") == "desplegable"
    assert visibilidad_solucion({"visibilidad_solucion": "publica"}, "oculta") == "oculta"
    assert visibilidad_solucion({"visibilidad_solucion": "protegida"}, None) == "oculta"
    assert visibilidad_solucion({}, None) == "desplegable"


def test_idkfa_sin_herramientas_registra_sin_calificar(sitio, tmp_path):
    destino = tmp_path / "curso"
    datos = _convertir(sitio, destino)
    assert any("se usa la plantilla sin sortear" in a for a in datos["avisos"])
    tracing = _config_pagina(destino / "temas" / "practica.html")["actividades"][1]
    assert tracing["evaluable"] is False and tracing["claves"][0]["sin_clave"] is True
    html = (destino / "temas" / "practica.html").read_text(encoding="utf-8")
    # Los bloques de metadatos de idkfa no se muestran como código.
    assert "/*var" not in html and "/*correcta" not in html


@pytest.mark.skipif(not all(shutil.which(h) for h in ("idkfa", "voight", "gcc")),
                    reason="requiere idkfa, voight y gcc instalados")
def test_idkfa_y_voight_reales_sortean_una_variante_evaluable(sitio, tmp_path, monkeypatch):
    for nombre in ("IDKFA", "VOIGHT"):
        monkeypatch.delenv(f"SCORM_TOOLS_{nombre}")
    destino = tmp_path / "curso"
    _convertir(sitio, destino)
    tracing = _config_pagina(destino / "temas" / "practica.html")["actividades"][1]
    assert tracing["evaluable"] is True and len(tracing["claves"][0]["correctas"]) == 1
    html = (destino / "temas" / "practica.html").read_text(encoding="utf-8")
    assert "#include &lt;stdio.h&gt;" in html and "＃" not in html


def test_referencias_cruzadas_entre_paginas(sitio, tmp_path):
    destino = tmp_path / "curso"
    _convertir(sitio, destino)
    practica = (destino / "temas" / "practica.html").read_text(encoding="utf-8")
    assert '<a href="arreglos.html#sec-arreglos">Arreglos</a>' in practica
    arreglos = (destino / "temas" / "arreglos.html").read_text(encoding="utf-8")
    assert '<a href="#fig-pila">La pila.</a>' in arreglos and '<a href="practica.html">Práctica</a>' in arreglos
    inicio = (destino / "index.html").read_text(encoding="utf-8")
    assert '<a href="temas/arreglos.html">los arreglos</a>' in inicio
    assert '<h1>Bienvenida</h1>\n<p class="subtitulo">Arreglos en C</p>' in inicio
    assert 'href="../myst-scorm.css"' in arreglos and 'href="myst-scorm.css"' in inicio


def test_sin_myst_yml_toma_los_md_por_carpeta(tmp_path):
    raiz = _escribir(tmp_path / "s", {"README.md": "# Inicio\n", "b.md": "# B\n", "a.md": "# A\n",
                                      "unidad/index.md": "# Unidad\n", "unidad/tema.md": "# Tema\n",
                                      "_build/x.md": "# No\n"})
    datos = _convertir(raiz, tmp_path / "curso")
    assert datos["paginas"] == 5
    curso = yaml.safe_load((tmp_path / "curso" / "scorm.yaml").read_text(encoding="utf-8"))
    assert [i["title"] for i in curso["organizations"][0]["items"]] == ["Inicio", "A", "B", "Unidad"]


def test_directiva_desconocida_y_banco_inexistente_se_avisan(tmp_path):
    raiz = _escribir(tmp_path / "s", {"index.md": "# Inicio\n\n```{rara}\nhola\n```\n\n```{voight} no.gift\n```\n"})
    datos = _convertir(raiz, tmp_path / "curso")
    assert any("{rara}" in a for a in datos["avisos"])
    assert any("no existe el banco no.gift" in a for a in datos["avisos"])


def test_un_nombre_mal_escrito_trae_sugerencia(sitio, tmp_path):
    (sitio / "temas" / "quiz.md").write_text(
        "# Q\n\n```{voigth} ../bancos/arreglos.gift\n```\n\nVer {reff}`sec-arreglos`.\n\n"
        "```{deckard} contar-impares\n```\n", encoding="utf-8")
    datos = _convertir(sitio, tmp_path / "curso", "--banco-deckard", str(sitio / "banco"))
    avisos = "\n".join(datos["avisos"])
    assert "{voigth} no tiene equivalente en SCORM (¿quisiste decir {voight}?)" in avisos
    assert "(¿quisiste decir {ref}?)" in avisos
    assert "«contar-impares»" in avisos and "(¿quisiste decir «contar-pares»?)" in avisos


def test_un_nombre_sin_parecido_no_inventa_sugerencias(tmp_path):
    raiz = _escribir(tmp_path / "s", {"index.md": "# I\n\n```{zzzz}\nx\n```\n"})
    aviso = next(a for a in _convertir(raiz, tmp_path / "c")["avisos"] if "{zzzz}" in a)
    assert "quisiste decir" not in aviso


def test_los_avisos_dicen_la_linea_de_la_pagina(tmp_path, dibu_simulado):
    raiz = _escribir(tmp_path / "s", {"index.md": (
        "# Inicio\n"                    # 1
        "\n"                            # 2
        "Texto con {reff}`x`.\n"        # 3
        "\n"                            # 4
        ":::{note}\n"                   # 5
        ":class: algo\n"                # 6
        "\n"                            # 7
        "Mirá ![](no-existe.png).\n"    # 8
        ":::\n"                         # 9
        "\n"                            # 10
        "```dibu\n"                     # 11
        "type: roto\n"                  # 12
        "```\n"                         # 13
        "\n"                            # 14
        "```{voight} falta.gift\n"      # 15
        "```\n"                         # 16
    )})
    avisos = _convertir(raiz, tmp_path / "c")["avisos"]
    assert any(a.startswith("index.md:3: el rol {reff}") for a in avisos)
    assert any(a.startswith("index.md:8: el recurso «no-existe.png»") for a in avisos)
    assert any(a.startswith("index.md:11: un diagrama de dibu no se dibujó") for a in avisos)
    assert any(a.startswith("index.md:15: {voight} falta.gift") for a in avisos)


def test_estricto_falla_con_avisos_pero_no_con_notas(tmp_path):
    limpio = _escribir(tmp_path / "limpio", {"index.md": "# Inicio\n\nFórmula $x^2$.\n"})
    datos = _convertir(limpio, tmp_path / "c1", "--estricto")
    assert datos["avisos"] == [] and any("MathJax" in n for n in datos["notas"])

    sucio = _escribir(tmp_path / "sucio", {"index.md": "# Inicio\n\n```{rara}\nx\n```\n"})
    res = runner.invoke(app, ["from-myst", str(sucio), str(tmp_path / "c2"), "--estricto"])
    assert res.exit_code == 1 and "--estricto" in res.output
    assert (tmp_path / "c2" / "index.html").is_file()  # el curso se genera igual


def _pregunta_idkfa(destino: Path) -> str:
    html = (destino / "temas" / "practica.html").read_text(encoding="utf-8")
    return re.search(r"¿Cuánto vale n\?.*?value=\"0\"> <span>(\d+)</span>", html, re.S).group(1)


def test_idkfa_reusa_las_variantes_de_la_cache(sitio, tmp_path, idkfa_simulado):
    _convertir(sitio, tmp_path / "c1")
    assert idkfa_simulado.read_text() == "1" and _pregunta_idkfa(tmp_path / "c1") == "1"
    assert list((sitio / "_build" / "scorm-tools" / "idkfa").glob("*.gift"))

    datos = _convertir(sitio, tmp_path / "c2")
    assert idkfa_simulado.read_text() == "1" and _pregunta_idkfa(tmp_path / "c2") == "1"
    assert any("variantes del sorteo anterior" in n for n in datos["notas"])

    _convertir(sitio, tmp_path / "c3", "--resortear")
    assert idkfa_simulado.read_text() == "2" and _pregunta_idkfa(tmp_path / "c3") == "2"
    _convertir(sitio, tmp_path / "c4")
    assert _pregunta_idkfa(tmp_path / "c4") == "2"  # el nuevo sorteo reemplazó al anterior


def test_idkfa_cambia_de_variantes_si_cambia_la_plantilla(sitio, tmp_path, idkfa_simulado):
    _convertir(sitio, tmp_path / "c1")
    plantilla = sitio / "plantillas" / "doble.c"
    plantilla.write_text(plantilla.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    _convertir(sitio, tmp_path / "c2")
    assert idkfa_simulado.read_text() == "2"


def test_sin_cache_no_lee_ni_guarda(sitio, tmp_path, idkfa_simulado):
    _convertir(sitio, tmp_path / "c1", "--sin-cache")
    _convertir(sitio, tmp_path / "c2", "--sin-cache")
    assert idkfa_simulado.read_text() == "2"
    assert not (sitio / "_build").exists()


def test_dibu_reusa_los_svg_y_separa_por_theme(sitio, tmp_path, dibu_simulado):
    cache = tmp_path / "cache"
    llamadas = Path(str(dibu_simulado) + ".llamadas")
    _convertir(sitio, tmp_path / "c1", "--cache", str(cache))
    assert len(llamadas.read_text().splitlines()) == 1
    assert len(list((cache / "dibu" / "9.9.9").glob("*.svg"))) == 2

    datos = _convertir(sitio, tmp_path / "c2", "--cache", str(cache))
    assert len(llamadas.read_text().splitlines()) == 1  # no volvió a llamar a dibu
    assert datos["diagramas"] == 2 and any("2 diagrama(s) de dibu desde la caché" in n for n in datos["notas"])

    _convertir(sitio, tmp_path / "c3", "--cache", str(cache), "--tema-dibu", "dark")
    assert llamadas.read_text().splitlines()[-1] == "batch --theme dark"


def test_myst_scorm_yml_fija_las_opciones_y_la_cli_manda(sitio, tmp_path, dibu_simulado):
    otro_banco = tmp_path / "otro-banco" / "contar-pares"
    otro_banco.mkdir(parents=True)
    shutil.copytree(sitio / "banco" / "contar-pares", otro_banco, dirs_exist_ok=True)
    (sitio / "temas" / "practica.md").write_text("# P\n\n```{deckard} contar-pares\n```\n", encoding="utf-8")
    (sitio / "myst-scorm.yml").write_text(
        "version: '1.2'\ntitulo: Curso desde el archivo\naprobacion: 85\n"
        "banco_deckard: ../otro-banco\ncache: ../mi-cache\n", encoding="utf-8")
    destino = tmp_path / "curso"
    datos = _convertir(sitio, destino)
    assert datos["titulo"] == "Curso desde el archivo"
    assert any("myst-scorm.yml" in n for n in datos["notas"])
    curso = yaml.safe_load((destino / "scorm.yaml").read_text(encoding="utf-8"))
    assert curso["version"] == "1.2"
    assert _config_pagina(destino / "temas" / "quiz.html")["aprobacion"] == 85
    assert "Contar pares" in (destino / "temas" / "practica.html").read_text(encoding="utf-8")
    assert len(list((tmp_path / "mi-cache" / "dibu").rglob("*.svg"))) == 2  # `cache` relativa al sitio

    datos = _convertir(sitio, tmp_path / "c2", "--aprobacion", "60", "--scorm-version", "2004-4ed", "-t", "CLI")
    assert datos["titulo"] == "CLI"
    assert _config_pagina(tmp_path / "c2" / "temas" / "quiz.html")["aprobacion"] == 60
    assert yaml.safe_load((tmp_path / "c2" / "scorm.yaml").read_text(encoding="utf-8"))["version"] == "2004-4ed"


def test_myst_scorm_yml_avisa_opciones_desconocidas_y_rechaza_valores_invalidos(sitio, tmp_path):
    (sitio / "myst-scorm.yml").write_text("aprobasion: 80\n", encoding="utf-8")
    datos = _convertir(sitio, tmp_path / "c1")
    assert any("`aprobasion` no existe (¿quisiste decir `aprobacion`?)" in a for a in datos["avisos"])

    (sitio / "myst-scorm.yml").write_text("aprobacion: 120\n", encoding="utf-8")
    res = runner.invoke(app, ["from-myst", str(sitio), str(tmp_path / "c2")], env={"COLUMNS": "300"})
    assert res.exit_code == 1 and "`aprobacion` tiene que ser un entero de 0 a 100" in res.output


def test_destino_con_archivos_pide_force(sitio, tmp_path):
    destino = tmp_path / "curso"
    destino.mkdir()
    (destino / "algo.txt").write_text("x", encoding="utf-8")
    res = runner.invoke(app, ["from-myst", str(sitio), str(destino)])
    assert res.exit_code == 1 and "--force" in res.output


def test_force_vacia_un_destino_que_genero_from_myst(sitio, tmp_path):
    destino = tmp_path / "curso"
    _convertir(sitio, destino)
    (destino / "temas" / "vieja.html").write_text("de una conversión anterior", encoding="utf-8")
    datos = _convertir(sitio, destino, "--force", "--build")
    assert not (destino / "temas" / "vieja.html").exists()
    assert not any("no lo generó from-myst" in a for a in datos["avisos"])
    with zipfile.ZipFile(datos["zip"]) as zf:
        assert ".from-myst" not in zf.namelist() and "temas/vieja.html" not in zf.namelist()


def test_force_no_borra_un_destino_ajeno(sitio, tmp_path):
    destino = tmp_path / "curso"
    destino.mkdir()
    (destino / "mio.txt").write_text("no tocar", encoding="utf-8")
    datos = _convertir(sitio, destino, "--force")
    assert (destino / "mio.txt").read_text(encoding="utf-8") == "no tocar"
    assert any("no lo generó from-myst" in a for a in datos["avisos"])


def test_el_destino_no_puede_contener_al_sitio(sitio):
    res = runner.invoke(app, ["from-myst", str(sitio), str(sitio.parent), "--force"], env={"COLUMNS": "300"})
    assert res.exit_code == 1 and "no puede ser el sitio" in res.output
    assert (sitio / "myst.yml").is_file()


def test_un_sitio_que_no_existe_es_un_error_de_uso(tmp_path):
    res = runner.invoke(app, ["from-myst", str(tmp_path / "no_existe"), str(tmp_path / "c")], env={"COLUMNS": "200"})
    assert res.exit_code == 2 and "no_existe" in res.output


def test_restaurar_codigo_deshace_la_proteccion_de_voight_solo_en_el_codigo():
    texto = "Usá ＃ afuera.\n```c\n＃include ＜stdio.h＞↵\n↵\nint main() ｛↵\n····return 0;↵\n｝\n```\nY `a ⩵ b`."
    assert restaurar_codigo(texto) == (
        "Usá ＃ afuera.\n```c\n#include <stdio.h>\n\nint main() {\n    return 0;\n}\n```\nY `a == b`."
    )


def test_partir_opciones_de_una_directiva():
    assert partir_opciones(":caption: Hola\n:width: 50%\ntype: stack\n") == (
        {"caption": "Hola", "width": "50%"}, "type: stack\n")
    assert partir_opciones("---\nalt: x\n---\ncuerpo") == ({"alt": "x"}, "cuerpo")


# ---------------------------------------------------------------------------
# Opciones de los cuestionarios
# ---------------------------------------------------------------------------

def test_opciones_del_cuestionario_llegan_al_runtime(sitio, tmp_path):
    (sitio / "temas" / "quiz.md").write_text(
        "# Q\n\n:::{voight} ../bancos/arreglos.gift\n:mezclar: todo\n:intentos: 2\n"
        ":mostrar-correctas: al-agotar\n:aprobacion: 90\n:::\n", encoding="utf-8")
    destino = tmp_path / "curso"
    datos = _convertir(sitio, destino)
    act = _config_pagina(destino / "temas" / "quiz.html")["actividades"][0]
    assert (act["mezclar"], act["intentos"], act["mostrar"], act["aprobacion"]) == ("todo", 2, "al-agotar", 90)
    assert not [a for a in datos["avisos"] if "quiz.md" in a]
    # Con umbral propio aprueba la página, no el LMS por la medida: sin mastery_score.
    curso = yaml.safe_load((destino / "scorm.yaml").read_text(encoding="utf-8"))
    assert "mastery_score" not in curso["organizations"][0]["items"][2]["children"][0]


def test_opciones_invalidas_o_desconocidas_se_avisan(sitio, tmp_path):
    (sitio / "temas" / "quiz.md").write_text(
        "# Q\n\n:::{voight} ../bancos/arreglos.gift\n:mezclar: a-veces\n:intentos: -1\n"
        ":mostrar-correctas: al-agotar\n:intento: 3\n:::\n", encoding="utf-8")
    destino = tmp_path / "curso"
    avisos = "\n".join(_convertir(sitio, destino)["avisos"])
    assert ":mezclar: 'a-veces' no es válido" in avisos
    assert ":intentos: '-1' no es válido" in avisos
    assert "al-agotar necesita :intentos:" in avisos
    assert "no tiene la opción :intento: (¿quisiste decir :intentos:?)" in avisos
    act = _config_pagina(destino / "temas" / "quiz.html")["actividades"][0]
    assert not {"mezclar", "intentos"} & act.keys()


CHROME = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")

API_SIMULADA = """<script>
window.DATA = {};
window.API_1484_11 = {Initialize: function () { return "true"; },
  GetValue: function (k) { return window.DATA[k] || ""; },
  SetValue: function (k, v) { window.DATA[k] = String(v); return "true"; },
  Commit: function () { return "true"; }, Terminate: function () { return "true"; }};
</script>
"""


def _en_chrome(pagina: Path, guion: str) -> dict:
    """Carga la página con un LMS simulado, corre `guion` y devuelve lo que deja en window.SALIDA."""
    html = pagina.read_text(encoding="utf-8")
    html = html.replace("<link rel=", API_SIMULADA + "<link rel=", 1)
    html = html.replace("</body>", "<script>window.SALIDA = {};\n" + guion +
                        "\ndocument.body.insertAdjacentHTML('beforeend', '<pre id=\"SALIDA\">' + "
                        "JSON.stringify(window.SALIDA).replace(/</g, '&lt;') + '</pre>');</script></body>")
    prueba = pagina.with_name("prueba-" + pagina.name)
    prueba.write_text(html, encoding="utf-8")
    return _salida_chrome(prueba)


def _salida_chrome(pagina: Path) -> dict:
    """Abre la página en Chrome sin ventana y devuelve el JSON que dejó en <pre id="SALIDA">."""
    import subprocess
    dom = subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--allow-file-access-from-files",
                          "--virtual-time-budget=20000", "--dump-dom", pagina.as_uri()],
                         capture_output=True, text=True, timeout=90).stdout
    # La última: la primera es el texto del propio guion.
    encontradas = re.findall(r'<pre id="SALIDA">(.*?)</pre>', dom, re.S)
    assert encontradas, dom[-2000:]
    import html as html_mod
    return json.loads(html_mod.unescape(encontradas[-1]))


@pytest.mark.skipif(not CHROME, reason="requiere Chrome o Chromium")
def test_intentos_mostrar_correctas_y_umbral_en_el_navegador(sitio, tmp_path):
    (sitio / "temas" / "quiz.md").write_text(
        "# Q\n\n:::{voight} ../bancos/arreglos.gift\n:mezclar: todo\n:intentos: 2\n"
        ":mostrar-correctas: al-agotar\n:aprobacion: 90\n:::\n", encoding="utf-8")
    destino = tmp_path / "curso"
    _convertir(sitio, destino)
    salida = _en_chrome(destino / "temas" / "quiz.html", r"""
      function caja(i) { return document.querySelector('.pregunta[data-pregunta="' + i + '"]'); }
      function responder(ok) {
        caja(0).querySelector('input[value="' + (ok ? 0 : 1) + '"]').checked = true;
        caja(1).querySelector('input[value="false"]').checked = true;
        caja(2).querySelector('input').value = 'sizeof';
        caja(3).querySelector('input').value = '16';
        document.querySelector('#act-1 form').requestSubmit();
      }
      SALIDA.numeros = Array.prototype.map.call(document.querySelectorAll('.numero'), function (n) { return n.textContent; });
      responder(false);
      SALIDA.retro1 = caja(0).querySelector('.retro').textContent;
      SALIDA.estado1 = DATA['cmi.success_status'];
      responder(false);
      SALIDA.retro2 = caja(0).querySelector('.retro').textContent;
      SALIDA.resultado = document.querySelector('#act-1 .resultado').textContent;
      SALIDA.cerrado = document.querySelector('#act-1 button').disabled;
      SALIDA.estado2 = DATA['cmi.success_status'];
      SALIDA.nota = DATA['cmi.score.raw'];
      responder(true);
      SALIDA.intentos = JSON.parse(DATA['cmi.suspend_data']).a['act-1'].intentos;
    """)
    assert salida["numeros"] == ["1.", "2.", "3.", "4."]  # renumeradas después de mezclar
    assert "Respuesta correcta" not in salida["retro1"]  # quedaba un intento
    assert "Respuesta correcta: 0." in salida["retro2"]
    assert "No quedan intentos" in salida["resultado"] and salida["cerrado"] is True
    # 75 no llega al umbral propio de 90 (con la aprobación de la página, 70, aprobaba).
    assert salida["nota"] == "75" and salida["estado2"] == "failed"
    assert salida["intentos"] == 2  # el tercer envío no cuenta


def test_from_myst_deja_los_ajustes_de_moodle_fuera_del_zip(sitio, tmp_path):
    destino = tmp_path / "curso"
    datos = _convertir(sitio, destino, "--build")
    ajustes = json.loads(Path(datos["moodle"]).read_text(encoding="utf-8"))["activity_settings"]
    # Hay cuestionarios: promedio de las páginas con nota, sobre 100, con nota mínima para finalizar.
    assert (ajustes["grademethod"], ajustes["maxgrade"], ajustes["completionscorerequired"]) == (2, 100, 70)
    assert (ajustes["hidetoc"], ajustes["nav"], ajustes["maxattempt"]) == (0, 1, 0)
    with zipfile.ZipFile(datos["zip"]) as zf:
        assert "moodle_settings.json" not in zf.namelist()


def test_sin_cuestionarios_moodle_cuenta_las_paginas_completas(tmp_path):
    raiz = _escribir(tmp_path / "s", {"a.md": "# A\n", "b.md": "# B\n"})
    datos = _convertir(raiz, tmp_path / "c")
    ajustes = json.loads(Path(datos["moodle"]).read_text(encoding="utf-8"))["activity_settings"]
    assert (ajustes["grademethod"], ajustes["maxgrade"]) == (0, 2)
    assert "completionscorerequired" not in ajustes


def test_un_sco_arma_un_solo_sco_con_todas_las_paginas(sitio, tmp_path):
    destino = tmp_path / "curso"
    datos = _convertir(sitio, destino, "--un-sco", "--build")
    assert datos["validacion"]["ok"]
    curso = yaml.safe_load((destino / "scorm.yaml").read_text(encoding="utf-8"))
    (item,) = curso["organizations"][0]["items"]
    assert "mastery_score" not in item
    scos = [r for r in curso["resources"] if r.get("type") == "sco"]
    assert [r["href"] for r in scos] == ["myst-curso.html"]
    assert {"index.html", "temas/quiz.html", "myst-curso.js"} <= set(scos[0]["files"])
    contenedor = (destino / "myst-curso.html").read_text(encoding="utf-8")
    assert 'data-ruta="temas/quiz.html"' in contenedor and '<span class="grupo">Evaluación</span>' in contenedor
    # Las páginas no cambian: se pueden abrir solas.
    assert _config_pagina(destino / "temas" / "quiz.html")["actividades"]
    ajustes = json.loads(Path(datos["moodle"]).read_text(encoding="utf-8"))["activity_settings"]
    assert (ajustes["hidetoc"], ajustes["nav"]) == (3, 0)


def test_un_sco_desde_myst_scorm_yml_y_aviso_en_scorm_12(sitio, tmp_path):
    (sitio / "myst-scorm.yml").write_text("un_sco: true\nversion: '1.2'\n", encoding="utf-8")
    datos = _convertir(sitio, tmp_path / "c1")
    assert (tmp_path / "c1" / "myst-curso.html").is_file()
    assert any("4096" in n for n in datos["notas"])
    _convertir(sitio, tmp_path / "c2", "--un-sco-por-pagina")
    assert not (tmp_path / "c2" / "myst-curso.html").exists()


@pytest.mark.skipif(not CHROME, reason="requiere Chrome o Chromium")
def test_un_sco_suma_las_paginas_y_retoma_en_el_navegador(sitio, tmp_path):
    (sitio / "temas" / "quiz.md").write_text("# Q\n\n:::{voight} ../bancos/arreglos.gift\n:::\n", encoding="utf-8")
    destino = tmp_path / "curso"
    _convertir(sitio, destino, "--un-sco")
    (destino / "lms.html").write_text(API_SIMULADA + r"""
<iframe id="lms" src="myst-curso.html"></iframe>
<script>
var SALIDA = {};
function curso() { return document.getElementById("lms").contentWindow; }
function pagina() { return curso().document.getElementById("marco").contentWindow; }
function fin() {
  document.body.insertAdjacentHTML("beforeend", '<pre id="SALIDA">' +
    JSON.stringify(SALIDA).replace(/</g, "&lt;") + "</pre>");
}
function esperar(cond, luego) {
  var n = 0;
  (function paso() {
    var ok = false;
    try { ok = cond(); } catch (e) { ok = false; }
    if (ok) return luego();
    if (++n > 400) { SALIDA.error = "se agotó la espera de " + String(cond).slice(14, 90) +
      " (location=" + DATA["cmi.location"] + ", marco=" + (function () { try { return pagina().location.href; } catch (e) { return e; } })() + ")"; return fin(); }
    setTimeout(paso, 25);
  })();
}
esperar(function () { return DATA["cmi.location"] === "index.html" && DATA["cmi.progress_measure"]; }, function () {
  SALIDA.progreso = DATA["cmi.progress_measure"];
  SALIDA.anteriorInicio = curso().document.getElementById("anterior").disabled;
  curso().document.querySelector('a[data-ruta="temas/quiz.html"]').click();
  esperar(function () {
    return DATA["cmi.location"] === "temas/quiz.html" && pagina().document.querySelector("#act-1 form");
  }, function () {
    var d = pagina().document;
    function caja(i) { return d.querySelector('.pregunta[data-pregunta="' + i + '"]'); }
    caja(0).querySelector('input[value="0"]').checked = true;
    caja(1).querySelector('input[value="false"]').checked = true;
    caja(2).querySelector("input").value = "sizeof";
    caja(3).querySelector("input").value = "16";
    d.querySelector("#act-1 form").requestSubmit();
    SALIDA.nota = DATA["cmi.score.raw"];
    SALIDA.exito = DATA["cmi.success_status"];
    SALIDA.completo = DATA["cmi.completion_status"];
    SALIDA.progresoQuiz = DATA["cmi.progress_measure"];
    SALIDA.siguienteAlFinal = curso().document.getElementById("siguiente").disabled;
    curso().document.getElementById("anterior").click();
    esperar(function () { return DATA["cmi.location"] === "temas/practica.html"; }, function () {
      // Se vuelve a abrir el curso: retoma en la última página y recuerda lo entregado.
      document.getElementById("lms").src = "myst-curso.html?otra-vez";
      esperar(function () {
        return curso().location.search && pagina().location.href.indexOf("practica.html") > 0 &&
               curso().document.querySelector('a[data-ruta="temas/quiz.html"].completa');
      }, function () {
        SALIDA.retoma = true;
        SALIDA.lms = JSON.parse(DATA["cmi.suspend_data"]);
        fin();
      });
    });
  });
});
</script>
""", encoding="utf-8")
    salida = _salida_chrome(destino / "lms.html")
    assert "error" not in salida, json.dumps(salida)
    assert salida["progreso"] == "0.25" and salida["anteriorInicio"] is True
    assert (salida["nota"], salida["exito"], salida["completo"]) == ("100", "passed", "incomplete")
    assert salida["progresoQuiz"] == "0.50" and salida["siguienteAlFinal"] is True
    assert salida["retoma"] and salida["lms"]["u"] == "temas/practica.html"
    assert salida["lms"]["p"]["temas/quiz.html"]["ok"] == 1


# ---------------------------------------------------------------------------
# mermaid y --offline
# ---------------------------------------------------------------------------

SITIO_LIBRERIAS = {
    "myst.yml": "version: 1\nproject:\n  title: Libs\n  toc:\n    - file: index.md\n    - file: temas/b.md\n    - file: c.md\n",
    "index.md": "# A\n\n```{mermaid}\n:caption: Flujo.\ngraph LR\n  A --> B\n```\n",
    "temas/b.md": "# B\n\n$$x^2$$\n",
    "c.md": "# C\n\nSin fórmulas.\n",
}


def test_mermaid_se_dibuja_desde_la_cdn_y_deja_el_codigo(tmp_path):
    from scorm_tools.core.myst_vendor import MATHJAX, MERMAID

    raiz = _escribir(tmp_path / "s", SITIO_LIBRERIAS)
    datos = _convertir(raiz, tmp_path / "c")
    assert not datos["avisos"]
    pagina = (tmp_path / "c" / "index.html").read_text(encoding="utf-8")
    assert '<pre class="mermaid">graph LR\n  A --&gt; B</pre>' in pagina
    assert "<figcaption>Flujo.</figcaption>" in pagina and "Código del diagrama" in pagina
    assert MERMAID.en_linea in pagina and MATHJAX.en_linea not in pagina
    assert MATHJAX.en_linea in (tmp_path / "c" / "temas" / "b.html").read_text(encoding="utf-8")
    assert "mermaid" not in (tmp_path / "c" / "c.html").read_text(encoding="utf-8")
    assert sum("--offline" in n for n in datos["notas"]) == 2
    assert not (tmp_path / "c" / "vendor").exists()


def test_offline_incluye_solo_las_librerias_que_se_usan(tmp_path, monkeypatch):
    from scorm_tools.core.myst_vendor import MATHJAX, MERMAID

    for lib in (MATHJAX, MERMAID):
        local = tmp_path / f"{lib.nombre}.js"
        local.write_text(f"// {lib.nombre} local\n", encoding="utf-8")
        monkeypatch.setenv(lib.variable, str(local))
    raiz = _escribir(tmp_path / "s", SITIO_LIBRERIAS)
    datos = _convertir(raiz, tmp_path / "c", "--offline", "--build")
    assert datos["validacion"]["ok"]
    assert (tmp_path / "c" / MERMAID.archivo).read_text(encoding="utf-8") == "// mermaid local\n"
    assert f'src="../{MATHJAX.archivo}"' in (tmp_path / "c" / "temas" / "b.html").read_text(encoding="utf-8")
    assert f'src="{MERMAID.archivo}"' in (tmp_path / "c" / "index.html").read_text(encoding="utf-8")
    assert "cdn.jsdelivr" not in (tmp_path / "c" / "index.html").read_text(encoding="utf-8")
    with zipfile.ZipFile(datos["zip"]) as zf:
        assert {MATHJAX.archivo, MERMAID.archivo} <= set(zf.namelist())
        manifiesto = zf.read("imsmanifest.xml").decode()
    assert MERMAID.archivo in manifiesto
    assert sum("no es la versión verificada" in n for n in datos["notas"]) == 2

    # Sin fórmulas ni mermaid no se agrega nada, aunque se pida --offline (y desde myst-scorm.yml).
    sola = _escribir(tmp_path / "s2", {"index.md": "# Solo texto\n", "myst-scorm.yml": "offline: true\n"})
    _convertir(sola, tmp_path / "c2")
    assert not (tmp_path / "c2" / "vendor").exists()


def test_librerias_se_bajan_una_vez_y_se_verifican(tmp_path, monkeypatch):
    import hashlib

    from scorm_tools.core import myst_vendor
    from scorm_tools.core.myst_vendor import Libreria, obtener

    contenido = b"// libreria\n"
    lib = Libreria("prueba", "1.0", "https://cdn.example/prueba.js", hashlib.sha256(contenido).hexdigest(),
                   "vendor/prueba.js")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.delenv(lib.variable, raising=False)
    bajadas = []
    monkeypatch.setattr(myst_vendor, "_descargar", lambda url: bajadas.append(url) or contenido)
    assert obtener(lib, []) == contenido and obtener(lib, []) == contenido
    assert len(bajadas) == 1  # la segunda vez sale de la caché
    assert (tmp_path / "cache" / "scorm-tools" / "vendor" / "prueba-1.0.js").is_file()

    otra = Libreria("otra", "1.0", "https://cdn.example/otra.js", "0" * 64, "vendor/otra.js")
    monkeypatch.delenv(otra.variable, raising=False)
    with pytest.raises(ValueError, match="SHA-256"):
        obtener(otra, [])

    def sin_red(url):
        raise OSError("sin red")

    monkeypatch.setattr(myst_vendor, "_descargar", sin_red)
    with pytest.raises(ValueError, match="SCORM_TOOLS_OTRA=<archivo>"):
        obtener(otra, [])
