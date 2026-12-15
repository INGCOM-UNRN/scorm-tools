/**
 * Runtime de las páginas generadas por `scorm-tools from-myst`.
 *
 * Cada página es un SCO. Lee la configuración de <script id="scorm-pagina"> (umbral de
 * aprobación y actividades), corrige los cuestionarios (voight, idkfa), registra los
 * ejercicios (deckard) e informa al LMS (SCORM 1.2 o 2004):
 *
 * - Una página sin actividades queda completa al abrirla.
 * - Con actividades, queda completa cuando están todas hechas; si alguna es evaluable,
 *   la nota es el promedio ponderado de las evaluables y define aprobado o desaprobado.
 * - Lo hecho se guarda en cmi.suspend_data: al volver a la página se ve lo entregado.
 */
(function () {
  "use strict";

  // ------------------------------------------------------------------ LMS
  var lms = { api: null, version: null, conectado: false, inicio: Date.now() };

  function buscarAPI(win) {
    for (var i = 0; win && i < 500; i++) {
      if (win.API_1484_11) return { api: win.API_1484_11, version: "2004" };
      if (win.API) return { api: win.API, version: "1.2" };
      if (win.parent && win.parent !== win) win = win.parent;
      else if (win.opener) win = win.opener;
      else break;
    }
    return null;
  }

  function iniciar() {
    var h = buscarAPI(window);
    if (!h) {
      console.warn("[myst-scorm] No hay API de LMS: la página funciona sin registrar nada.");
      return;
    }
    lms.api = h.api;
    lms.version = h.version;
    var ok = h.version === "2004" ? h.api.Initialize("") : h.api.LMSInitialize("");
    lms.conectado = ok === "true" || ok === true;
  }

  function leer(clave12, clave2004) {
    if (!lms.conectado) return "";
    var clave = lms.version === "2004" ? clave2004 : clave12;
    if (!clave) return "";
    return String(lms.version === "2004" ? lms.api.GetValue(clave) : lms.api.LMSGetValue(clave));
  }

  function escribir(clave12, clave2004, valor) {
    if (!lms.conectado) return;
    var clave = lms.version === "2004" ? clave2004 : clave12;
    if (!clave) return;
    if (lms.version === "2004") lms.api.SetValue(clave, String(valor));
    else lms.api.LMSSetValue(clave, String(valor));
  }

  function guardar() {
    if (!lms.conectado) return;
    if (lms.version === "2004") lms.api.Commit("");
    else lms.api.LMSCommit("");
  }

  function duracion() {
    var s = Math.round((Date.now() - lms.inicio) / 1000);
    if (lms.version === "2004") return "PT" + s + "S";
    var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
    function dos(n) { return (n < 10 ? "0" : "") + n; }
    return (h < 1000 ? ("000" + h).slice(-4) : String(h)) + ":" + dos(m) + ":" + dos(r);
  }

  function terminar() {
    if (!lms.conectado) return;
    escribir("cmi.core.session_time", "cmi.session_time", duracion());
    // "suspend" conserva cmi.suspend_data para la próxima vez que se abra la página.
    escribir("cmi.core.exit", "cmi.exit", "suspend");
    guardar();
    if (lms.version === "2004") lms.api.Terminate("");
    else lms.api.LMSFinish("");
    lms.conectado = false;
  }

  // ------------------------------------------------------------ estado
  var nodo = document.getElementById("scorm-pagina");
  var config = nodo ? JSON.parse(nodo.textContent) : { aprobacion: 70, actividades: [] };
  var actividades = config.actividades || [];
  var estado = {};

  function restaurar() {
    var crudo = leer("cmi.suspend_data", "cmi.suspend_data");
    if (!crudo) return;
    try {
      var datos = JSON.parse(crudo);
      if (datos && typeof datos === "object" && datos.a) estado = datos.a;
    } catch (e) { /* suspend_data ajeno: se ignora */ }
  }

  function informar() {
    escribir("cmi.suspend_data", "cmi.suspend_data", JSON.stringify({ v: 1, a: estado }));
    var hechas = actividades.filter(function (a) { return estado[a.id] && estado[a.id].hecha; });
    if (actividades.length) {
      escribir(null, "cmi.progress_measure", (hechas.length / actividades.length).toFixed(2));
    }
    if (hechas.length < actividades.length) {
      escribir("cmi.core.lesson_status", "cmi.completion_status", "incomplete");
      guardar();
      return;
    }
    escribir(null, "cmi.completion_status", "completed");
    var evaluables = actividades.filter(function (a) { return a.evaluable; });
    if (!evaluables.length) {
      escribir("cmi.core.lesson_status", null, "completed");
      guardar();
      return;
    }
    var suma = 0, pesos = 0;
    evaluables.forEach(function (a) {
      var nota = estado[a.id].nota;
      suma += (typeof nota === "number" ? nota : 0) * a.peso;
      pesos += a.peso;
    });
    var nota = pesos ? Math.round(suma / pesos) : 0;
    var aprobado = nota >= config.aprobacion;
    escribir("cmi.core.score.raw", "cmi.score.raw", nota);
    escribir("cmi.core.score.min", "cmi.score.min", 0);
    escribir("cmi.core.score.max", "cmi.score.max", 100);
    escribir(null, "cmi.score.scaled", (nota / 100).toFixed(2));
    escribir(null, "cmi.success_status", aprobado ? "passed" : "failed");
    escribir("cmi.core.lesson_status", null, aprobado ? "passed" : "failed");
    guardar();
  }

  // ------------------------------------------------------- cuestionarios
  function normalizar(t) { return String(t).trim().toLowerCase().replace(/\s+/g, " "); }

  function numericaCorrecta(respuestas, texto) {
    var v = parseFloat(String(texto).trim().replace(",", "."));
    if (isNaN(v)) return false;
    return respuestas.some(function (r) {
      if (r.min !== undefined) return v >= r.min && v <= r.max;
      return Math.abs(v - r.value) <= (r.tolerance || 0) + 1e-9;
    });
  }

  /** {respondida, correcta (true/false, o null si no hay clave), elegida} */
  function corregir(clave, caja) {
    if (clave.tipo === "corta" || clave.tipo === "numerica") {
      var campo = caja.querySelector("input[type=text]");
      var texto = campo ? campo.value : "";
      if (!texto.trim()) return { respondida: false };
      var ok = clave.tipo === "corta"
        ? clave.respuestas.some(function (r) { return normalizar(r) === normalizar(texto); })
        : numericaCorrecta(clave.respuestas, texto);
      return { respondida: true, correcta: ok, elegida: texto };
    }
    var sel = caja.querySelector("input[type=radio]:checked");
    if (!sel) return { respondida: false };
    if (clave.sin_clave) return { respondida: true, correcta: null, elegida: sel.value };
    if (clave.tipo === "vf") {
      return { respondida: true, correcta: (sel.value === "true") === clave.correcta, elegida: sel.value };
    }
    var idx = parseInt(sel.value, 10);
    return { respondida: true, correcta: clave.correctas.indexOf(idx) !== -1, elegida: sel.value };
  }

  function prepararCuestionario(act, seccion) {
    var form = seccion.querySelector("form");
    var resultado = seccion.querySelector(".resultado");
    var cajas = seccion.querySelectorAll(".pregunta");
    if (estado[act.id] && estado[act.id].hecha) {
      resultado.textContent = act.evaluable
        ? "Ya entregaste este cuestionario: " + estado[act.id].nota + "/100. Podés volver a entregarlo."
        : "Ya registraste tu respuesta. Podés volver a entregarla.";
    }
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var faltan = 0, correctas = 0, conClave = 0, elegidas = [];
      var corregidas = act.claves.map(function (clave, i) {
        var r = corregir(clave, cajas[i]);
        if (!r.respondida) faltan++;
        return r;
      });
      if (faltan) {
        resultado.textContent = faltan === 1
          ? "Falta responder 1 pregunta."
          : "Faltan responder " + faltan + " preguntas.";
        return;
      }
      corregidas.forEach(function (r, i) {
        var clave = act.claves[i];
        var retro = cajas[i].querySelector(".retro");
        elegidas.push(r.elegida);
        var partes = [];
        if (r.correcta === null) {
          partes.push("Respuesta registrada: la corrige el equipo docente.");
        } else {
          conClave++;
          if (r.correcta) correctas++;
          partes.push(r.correcta ? "✓ Correcto." : "✗ Incorrecto.");
          cajas[i].classList.toggle("correcta", r.correcta);
          cajas[i].classList.toggle("incorrecta", !r.correcta);
        }
        if (clave.retro && clave.retro[r.elegida]) partes.push(clave.retro[r.elegida]);
        if (clave.general) partes.push(clave.general);
        retro.innerHTML = partes.join(" ");
      });
      var registro = { hecha: true, respuestas: elegidas };
      if (conClave) {
        registro.nota = Math.round((correctas / conClave) * 100);
        resultado.textContent = "Calificación: " + registro.nota + "/100 (" + correctas + " de " +
          conClave + " correctas).";
      } else {
        resultado.textContent = "Respuestas registradas.";
      }
      estado[act.id] = registro;
      informar();
    });
  }

  // ----------------------------------------------------------- ejercicios
  function prepararEjercicio(act, seccion) {
    var boton = seccion.querySelector("button.marcar");
    var resultado = seccion.querySelector(".resultado");
    function marcado() {
      boton.disabled = true;
      boton.textContent = "✓ Ejercicio registrado";
      resultado.textContent = "Registrado como realizado (no lleva nota: lo corrige el equipo docente).";
    }
    if (estado[act.id] && estado[act.id].hecha) marcado();
    boton.addEventListener("click", function () {
      estado[act.id] = { hecha: true };
      marcado();
      informar();
    });
  }

  // ---------------------------------------------------------------- inicio
  iniciar();
  restaurar();
  actividades.forEach(function (act) {
    var seccion = document.getElementById(act.id);
    if (!seccion) return;
    if (act.tipo === "cuestionario") prepararCuestionario(act, seccion);
    else prepararEjercicio(act, seccion);
  });
  informar();
  window.addEventListener("pagehide", terminar);
  window.addEventListener("beforeunload", terminar);
})();
