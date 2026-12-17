"""Tests de `scorm-tools preview`: lectura del manifiesto, servidor y LMS simulado."""

from __future__ import annotations

import json
import re
import subprocess
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from scorm_tools.core.preview import PreviewError, crear_servidor, leer_manifiesto, preparar, url_de
from test_from_myst import CHROME, _convertir

pytestmark = pytest.mark.usefixtures("sin_herramientas")


def _hojas(items):
    for item in items:
        if item["href"]:
            yield item
        yield from _hojas(item["hijos"])


def test_lee_la_organizacion_de_un_curso_armado(sitio, tmp_path):
    datos = _convertir(sitio, tmp_path / "curso", "--build")
    curso = preparar(Path(datos["zip"]))
    try:
        assert curso.curso["version"] == "2004" and curso.curso["titulo"] == "Programación I"
        hojas = {h["href"]: h for h in _hojas(curso.curso["items"])}
        assert hojas["temas/quiz.html"]["mastery"] == 70  # minNormalizedMeasure 0.70
        assert hojas["index.html"]["mastery"] is None
        grupo = next(i for i in curso.curso["items"] if i["titulo"] == "Evaluación")
        assert grupo["href"] is None and grupo["hijos"]
        assert (curso.contenido / "temas" / "quiz.html").is_file()
    finally:
        carpeta = curso.contenido
        curso.cerrar()
    assert not carpeta.exists()  # el .zip se extrajo a una carpeta temporal


def test_lee_scorm_12_y_un_curso_sin_armar(sitio, tmp_path):
    _convertir(sitio, tmp_path / "curso", "--scorm-version", "1.2")
    curso = preparar(tmp_path / "curso")  # sin imsmanifest.xml: lo genera desde scorm.yaml
    assert curso.curso["version"] == "1.2"
    assert {h["href"]: h["mastery"] for h in _hojas(curso.curso["items"])}["temas/quiz.html"] == 70


def test_manifiesto_con_xml_base_y_parametros():
    xml = b"""<manifest identifier="M" xmlns="http://www.imsglobal.org/xsd/imscp_v1p1"
      xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_v1p3">
      <metadata><schemaversion>2004 4th Edition</schemaversion></metadata>
      <organizations default="B"><organization identifier="A"><title>Otra</title></organization>
        <organization identifier="B"><title>Curso B</title>
          <item identifier="I1" identifierref="R1" parameters="?modo=x"><title>Uno</title></item>
        </organization></organizations>
      <resources xml:base="contenido/"><resource identifier="R1" href="uno.html" xml:base="sco1/"/></resources>
    </manifest>"""
    curso = leer_manifiesto(xml)
    assert curso["titulo"] == "Curso B"
    assert curso["items"][0]["href"] == "contenido/sco1/uno.html?modo=x"


def test_errores_claros(tmp_path):
    with pytest.raises(PreviewError, match="ni scorm.yaml"):
        preparar(tmp_path)
    roto = tmp_path / "roto.zip"
    roto.write_bytes(b"no es un zip")
    with pytest.raises(PreviewError, match="no es un .zip"):
        preparar(roto)


# Directo al servidor local, aunque el entorno tenga un proxy configurado.
_SIN_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _servir(curso):
    servidor = crear_servidor(curso, 0)
    hilo = threading.Thread(target=servidor.serve_forever, daemon=True)
    hilo.start()
    return servidor


def test_servidor_sirve_el_lms_y_el_contenido(sitio, tmp_path):
    _convertir(sitio, tmp_path / "curso")
    servidor = _servir(preparar(tmp_path / "curso"))
    try:
        url = url_de(servidor)
        base = url.removesuffix("/__preview/")
        with _SIN_PROXY.open(base + "/") as r:  # redirige a la vista previa
            assert r.url == url and "preview.js" in r.read().decode()
        with _SIN_PROXY.open(url + "curso.json") as r:
            assert json.loads(r.read())["titulo"] == "Programación I"
        with _SIN_PROXY.open(base + "/temas/quiz.html") as r:
            assert r.headers["Cache-Control"] == "no-store" and b"scorm-pagina" in r.read()
        with pytest.raises(urllib.error.HTTPError):
            _SIN_PROXY.open(base + "/no-existe.html")
    finally:
        servidor.shutdown()
        servidor.server_close()


def test_comando_preview_avisa_sin_curso(tmp_path):
    from typer.testing import CliRunner

    from scorm_tools.cli import app

    res = CliRunner().invoke(app, ["preview", str(tmp_path), "--no-abrir"])
    assert res.exit_code == 1 and "ni scorm.yaml" in res.output


@pytest.mark.skipif(not CHROME, reason="requiere Chrome o Chromium")
@pytest.mark.parametrize("version", ["2004-4ed", "1.2"])
def test_lms_simulado_registra_lo_que_informa_el_curso(sitio, tmp_path, version):
    (sitio / "temas" / "quiz.md").write_text("# Q\n\n:::{voight} ../bancos/arreglos.gift\n:::\n", encoding="utf-8")
    destino = tmp_path / "curso"
    _convertir(sitio, destino, "--scorm-version", version)
    (destino / "prueba.html").write_text(r"""<meta charset="utf-8"><iframe id="p" src="/__preview/" style="width:1400px;height:800px"></iframe>
<script>
var SALIDA = {};
function vp() { return document.getElementById("p").contentWindow; }
function sco() { return vp().document.getElementById("sco").contentWindow; }
function fin() {
  document.body.insertAdjacentHTML("beforeend", '<pre id="SALIDA">' + JSON.stringify(SALIDA).replace(/</g, "&lt;") + "</pre>");
}
function esperar(cond, luego) {
  var n = 0;
  (function paso() {
    var ok = false;
    try { ok = cond(); } catch (e) { ok = false; }
    if (ok) return luego();
    if (++n > 400) { SALIDA.error = "se agotó la espera de " + String(cond).slice(14, 120); return fin(); }
    setTimeout(paso, 25);
  })();
}
function boton(titulo) {
  return Array.prototype.filter.call(vp().document.querySelectorAll("nav button.item"), function (b) {
    return b.textContent.indexOf(titulo) >= 0; })[0];
}
esperar(function () { return boton("Bienvenida").querySelector(".icono").textContent === "✓"; }, function () {
  SALIDA.api = [typeof vp().API_1484_11, typeof vp().API];
  boton("Q").click();
  esperar(function () { return sco().document.querySelector("#act-1 form") && vp().document.getElementById("estado").textContent.indexOf("quiz.html") >= 0; }, function () {
    var d = sco().document;
    function caja(i) { return d.querySelector('.pregunta[data-pregunta="' + i + '"]'); }
    caja(0).querySelector('input[value="1"]').checked = true;
    caja(1).querySelector('input[value="false"]').checked = true;
    caja(2).querySelector("input").value = "sizeof";
    caja(3).querySelector("input").value = "16";
    d.querySelector("#act-1 form").requestSubmit();
    esperar(function () { return boton("Q").querySelector(".nota").textContent === "75"; }, function () {
      SALIDA.panel = vp().document.getElementById("estado").textContent;
      SALIDA.icono = boton("Q").querySelector(".icono").textContent;
      SALIDA.registro = vp().document.getElementById("registro").textContent;
      fin();
    });
  });
});
</script>""", encoding="utf-8")
    servidor = _servir(preparar(destino))
    try:
        base = url_de(servidor).removesuffix("/__preview/")
        dom = subprocess.run(
            [CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", f"--user-data-dir={tmp_path / 'perfil'}", "--no-proxy-server",
             "--virtual-time-budget=20000", "--dump-dom", base + "/prueba.html"],
            capture_output=True, text=True, timeout=90).stdout
    finally:
        servidor.shutdown()
        servidor.server_close()
    import html
    encontradas = re.findall(r'<pre id="SALIDA">(.*?)</pre>', dom, re.S)
    assert encontradas, dom[-2000:]
    salida = json.loads(html.unescape(encontradas[-1]))
    assert "error" not in salida, json.dumps(salida)
    assert "Aprueba con70/100" in salida["panel"] and salida["icono"] == "✓"
    if version == "1.2":
        assert salida["api"] == ["undefined", "object"]  # solo el API de la versión del curso
        assert "lesson_statuspassed" in salida["panel"] and "score.raw75" in salida["panel"]
        assert "cmi.core.score.raw = 75" in salida["registro"] and "LMSInitialize (entry=ab-initio)" in salida["registro"]
    else:
        assert salida["api"] == ["object", "undefined"]
        # El SCO informó 75; con minNormalizedMeasure 0.70 el LMS lo da por aprobado.
        assert "score.raw75" in salida["panel"] and "success_statuspassed" in salida["panel"]
        assert "cmi.score.raw = 75" in salida["registro"] and "Initialize (entry=ab-initio)" in salida["registro"]
