from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from scorm_tools.cli import app
from scorm_tools import __version__

runner = CliRunner()


def test_cli_version_flags() -> None:
    res1 = runner.invoke(app, ["--version"])
    assert res1.exit_code == 0
    assert __version__ in res1.output

    res2 = runner.invoke(app, ["-V"])
    assert res2.exit_code == 0
    assert __version__ in res2.output


def test_cli_help() -> None:
    res = runner.invoke(app, ["--help"])
    assert res.exit_code == 0
    assert "Herramientas para crear" in res.output
    assert "doctor" in res.output
    assert "init" in res.output
    assert "build" in res.output
    assert "validate" in res.output
    assert "info" in res.output


def test_cli_doctor() -> None:
    res = runner.invoke(app, ["doctor"])
    assert res.exit_code == 0
    assert "Diagnóstico del Entorno" in res.output
    assert "✓ OK" in res.output


def test_cli_lifecycle_roundtrip(tmp_path: Path) -> None:
    target_dir = tmp_path / "mi_curso"
    
    # 1. init
    res_init = runner.invoke(app, ["init", str(target_dir), "--title", "Curso CLI", "--scorm-version", "2004-4ed"])
    assert res_init.exit_code == 0
    assert (target_dir / "scorm.yaml").exists()

    # 2. info
    res_info = runner.invoke(app, ["info", str(target_dir)])
    assert res_info.exit_code == 0
    assert "Curso CLI" in res_info.output

    # 3. info --json
    res_info_json = runner.invoke(app, ["info", str(target_dir), "--json"])
    assert res_info_json.exit_code == 0
    info_data = json.loads(res_info_json.output)
    assert info_data["title"] == "Curso CLI"
    assert info_data["version"] == "2004-4ed"

    # 4. build
    output_zip = tmp_path / "mi_curso.zip"
    res_build = runner.invoke(app, ["build", str(target_dir), "-o", str(output_zip)])
    assert res_build.exit_code == 0
    assert output_zip.exists()

    # 5. validate standard
    res_val = runner.invoke(app, ["validate", str(output_zip)])
    assert res_val.exit_code == 0
    assert "✓ Paquete válido." in res_val.output

    # 6. validate --json
    res_val_json = runner.invoke(app, ["validate", str(output_zip), "--json"])
    assert res_val_json.exit_code == 0
    val_data = json.loads(res_val_json.output)
    assert val_data["ok"] is True
    assert val_data["scorm_version"] in ("1.2", "2004")

    # 7. validate --md
    res_val_md = runner.invoke(app, ["validate", str(output_zip), "--md"])
    assert res_val_md.exit_code == 0
    assert "### Informe de Validación SCORM" in res_val_md.output
    assert "✓ **Válido**" in res_val_md.output

    # 8. check-sequencing
    res_seq = runner.invoke(app, ["check-sequencing", str(target_dir)])
    assert res_seq.exit_code == 0
    assert "Árbol de Secuenciamiento" in res_seq.output

    res_seq_json = runner.invoke(app, ["check-sequencing", str(target_dir), "--json"])
    assert res_seq_json.exit_code == 0
    seq_data = json.loads(res_seq_json.output)
    assert seq_data["valid"] is True

    # 9. check-size
    res_size = runner.invoke(app, ["check-size", str(output_zip)])
    assert res_size.exit_code == 0
    assert "Auditoría de Tamaño de Paquete" in res_size.output

    res_size_json = runner.invoke(app, ["check-size", str(output_zip), "--json"])
    assert res_size_json.exit_code == 0
    size_data = json.loads(res_size_json.output)
    assert size_data["total_bytes"] > 0
    assert "html" in size_data["categories_kb"]

    # 10. moodle-config
    moodle_cfg = tmp_path / "moodle_settings.json"
    res_moodle = runner.invoke(app, ["moodle-config", str(target_dir), "-o", str(moodle_cfg)])
    assert res_moodle.exit_code == 0
    assert moodle_cfg.exists()
    moodle_data = json.loads(moodle_cfg.read_text(encoding="utf-8"))
    assert moodle_data["course_title"] == "Curso CLI"
    assert "activity_settings" in moodle_data


def test_cli_build_with_optimization_and_moodle_flags(tmp_path: Path) -> None:
    target_dir = tmp_path / "curso_opt"
    runner.invoke(app, ["init", str(target_dir), "--title", "Curso Opt"])

    out_zip = tmp_path / "curso_opt.zip"
    res = runner.invoke(
        app,
        [
            "build",
            str(target_dir),
            "-o",
            str(out_zip),
            "--minify",
            "--sourcemap",
            "--inject-resizer",
            "--completed-on-view",
        ],
    )
    assert res.exit_code == 0
    assert out_zip.exists()

    # Validar que el zip contenga los archivos procesados
    import zipfile
    with zipfile.ZipFile(out_zip) as zf:
        namelist = zf.namelist()
        assert "style.css" in namelist
        assert "style.css.map" in namelist
        html = zf.read("index.html").decode("utf-8")
        assert "iframe-resizer helper" in html
        assert "completed-on-view auto-marker" in html


def test_cli_from_deckard_roundtrip(tmp_path: Path) -> None:
    guia_yaml = tmp_path / "guia.yaml"
    guia_yaml.write_text("""
nombre: "Guía 1: Punteros"
minutos_totales: 30
ejercicios:
  - id: swap-punteros
    minutos: 15
    bloom: 3
    tema: punteros
""", encoding="utf-8")

    target_dir = tmp_path / "scorm_deckard"
    res = runner.invoke(app, ["from-deckard", str(guia_yaml), str(target_dir), "--build"])
    assert res.exit_code == 0
    assert (target_dir / "scorm.yaml").exists()
    assert (target_dir / "swap-punteros.html").exists()
    assert (target_dir.with_suffix(".zip")).exists()


def test_cli_from_gift_roundtrip(tmp_path: Path) -> None:
    gift_file = tmp_path / "preguntas.gift"
    gift_file.write_text("""
::Punteros en C:: ¿El operador & obtiene la dirección de memoria? {T}

::Desreferencia:: ¿Qué operador desreferencia un puntero? {
  = *
  ~ &
  ~ ->
}
""", encoding="utf-8")

    target_dir = tmp_path / "scorm_gift"
    res = runner.invoke(app, ["from-gift", str(gift_file), str(target_dir), "--title", "Quiz Punteros", "--build"])
    assert res.exit_code == 0
    assert (target_dir / "scorm.yaml").exists()
    assert (target_dir / "index.html").exists()
    assert (target_dir.with_suffix(".zip")).exists()


def test_cli_audit_c(tmp_path: Path) -> None:
    # Caso 1: curso sin infracciones
    curso_limpio = tmp_path / "curso_limpio"
    curso_limpio.mkdir()
    (curso_limpio / "index.html").write_text("<code>int x = 42;</code>", encoding="utf-8")
    res_ok = runner.invoke(app, ["audit-c", str(curso_limpio)])
    assert res_ok.exit_code == 0

    # Caso 2: curso con gets() (Kaneda)
    curso_inseguro = tmp_path / "curso_inseguro"
    curso_inseguro.mkdir()
    (curso_inseguro / "index.html").write_text("<code>char buf[10]; gets(buf);</code>", encoding="utf-8")
    res_bad = runner.invoke(app, ["audit-c", str(curso_inseguro)])
    assert res_bad.exit_code != 0
    assert "gets()" in res_bad.output
    assert "KAN001" in res_bad.output

    # Caso 3: curso con antipatrones (Spunkmeyer)
    curso_antipatron = tmp_path / "curso_antipatron"
    curso_antipatron.mkdir()
    (curso_antipatron / "index.html").write_text("<code>int *p = (int *)malloc(sizeof(int)); while (!feof(f)) {}</code>", encoding="utf-8")
    res_ap = runner.invoke(app, ["audit-c", str(curso_antipatron)])
    assert res_ap.exit_code != 0
    assert "AP001" in res_ap.output
    assert "AP002" in res_ap.output


def test_cli_dredd_sync(tmp_path: Path) -> None:
    tracking_json = tmp_path / "tracking.json"
    tracking_json.write_text(json.dumps([
        {"student_id": "EST-101", "score_raw": 85, "lesson_status": "passed"},
        {"student_id": "EST-102", "score_raw": 40, "lesson_status": "failed"},
    ]), encoding="utf-8")

    out_file = tmp_path / "dredd_report.json"
    res = runner.invoke(app, ["dredd-sync", str(tracking_json), "-o", str(out_file)])
    assert res.exit_code == 0
    assert out_file.exists()
    assert "EST-101" in res.output
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert len(data) == 2
    assert data[0]["passed"] is True
    assert data[1]["passed"] is False


def test_cli_diagram_memory(tmp_path: Path) -> None:
    trace_json = tmp_path / "trace.json"
    trace_json.write_text(json.dumps({
        "stack": [{"function": "main", "variables": {"x": 10}}],
        "heap": [{"address": "0x1234", "size": 32, "tag": "array"}],
    }), encoding="utf-8")

    out_diag = tmp_path / "diagram.mmd"
    res = runner.invoke(app, ["diagram-memory", str(trace_json), "-o", str(out_diag)])
    assert res.exit_code == 0
    assert out_diag.exists()
    assert "graph TD" in out_diag.read_text(encoding="utf-8")


def test_cli_diagram_memory_bishop_format(tmp_path: Path) -> None:
    # Formato emitido por bishop: frames en español, variables como lista de dicts
    trace_json = tmp_path / "bishop_trace.json"
    trace_json.write_text(json.dumps({
        "frames": [
            {
                "funcion": "sumar",
                "variables": [
                    {"nombre": "a", "valor": "5", "tipo": "int"},
                    {"nombre": "b", "valor": "10", "tipo": "int"},
                ]
            }
        ],
        "heap": [
            {
                "direccion": "0x5555555592a0",
                "tamanio_bytes": 64,
                "esta_liberado": False,
            }
        ]
    }), encoding="utf-8")

    out_diag = tmp_path / "diagram_bishop.mmd"
    res = runner.invoke(app, ["diagram-memory", str(trace_json), "-o", str(out_diag)])
    assert res.exit_code == 0
    assert out_diag.exists()
    content = out_diag.read_text(encoding="utf-8")
    # Con bishop instalado (extra `ecosistema`) dibuja él, con su formato; si no, el diagrama propio.
    assert "sumar" in content and "0x5555555592a0" in content and "64 bytes" in content
    assert "a: 5" in content or ("int a" in content and "val: 5" in content)


def test_cli_from_idkfa(tmp_path: Path) -> None:
    template_c = tmp_path / "pregunta.c"
    template_c.write_text("""
// ¿Qué imprime este programa?
#include <stdio.h>
int main(void) {
    int a = 5;
    printf("%d", a);
    return 0;
}
/*name
Tracing Básico
*/
/*opciones
5
0
Error
*/
""", encoding="utf-8")

    target_dir = tmp_path / "scorm_idkfa"
    res = runner.invoke(app, ["from-idkfa", str(template_c), str(target_dir), "--build"])
    assert res.exit_code == 0
    assert (target_dir / "scorm.yaml").exists()
    assert (target_dir / "index.html").exists()
    assert target_dir.with_suffix(".zip").exists()


def test_cli_playground(tmp_path: Path) -> None:
    target_dir = tmp_path / "scorm_wasm"
    res = runner.invoke(app, ["playground", str(target_dir), "--title", "Wasm C Lab", "--build"])
    assert res.exit_code == 0
    assert (target_dir / "scorm.yaml").exists()
    assert (target_dir / "index.html").exists()
    assert target_dir.with_suffix(".zip").exists()
    html = (target_dir / "index.html").read_text(encoding="utf-8")
    # El playground no compila nada: no debe fingir que lo hace (SCORM-D0301).
    assert "clang-wasm" not in html
    assert "daedalus compile" in html


def test_version_solo_significa_version_del_paquete():
    """SCORM-D0401: --version no debe ser alias de --scorm-version en init/from-deckard."""
    import re
    for cmd in ("init", "from-deckard"):
        res = runner.invoke(app, [cmd, "--help"], env={"NO_COLOR": "1", "COLUMNS": "200"})
        clean_output = re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", res.output)
        assert "--scorm-version" in clean_output
        assert "--version" not in clean_output.replace("--scorm-version", "")



def test_zip_por_omision_no_corta_en_el_ultimo_punto(tmp_path: Path) -> None:
    gift_file = tmp_path / "p.gift"
    gift_file.write_text("::P:: ¿Sí? {T}\n", encoding="utf-8")
    target_dir = tmp_path / "quiz-1.2"
    res = runner.invoke(app, ["from-gift", str(gift_file), str(target_dir), "--build", "--json"])
    assert res.exit_code == 0, res.output
    assert json.loads(res.output)["zip"] == str(tmp_path / "quiz-1.2.zip")
    assert (tmp_path / "quiz-1.2.zip").is_file() and not (tmp_path / "quiz-1.zip").exists()

    curso = tmp_path / "curso-v2.1"
    assert runner.invoke(app, ["init", str(curso), "-t", "C"]).exit_code == 0
    res = runner.invoke(app, ["build", str(curso)])
    assert res.exit_code == 0, res.output
    assert (tmp_path / "curso-v2.1.zip").is_file() and not (tmp_path / "curso-v2.zip").exists()
