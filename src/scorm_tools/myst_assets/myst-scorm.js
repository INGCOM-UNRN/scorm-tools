/**
 * Runtime de las páginas generadas por `scorm-tools from-myst`.
 *
 * Cada página es un SCO. Lee la configuración de <script id="scorm-pagina"> (umbral de
 * aprobación y actividades), corrige los cuestionarios (voight, idkfa), registra los
 * ejercicios (deckard) e informa al LMS (SCORM 1.2 o 2004):
 *
 * - Una página sin actividades queda completa al abrirla.
 * - Con actividades, queda completa cuando están todas hechas; si alguna es evaluable,
 *   la nota es el promedio ponderado de las evaluables. Aprueba si ese promedio llega a la
 *   aprobación de la página o, si alguna actividad fija la suya (:aprobacion:), si cada
 *   evaluable llega a su propio umbral.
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
    var conUmbral = evaluables.some(function (a) { return typeof a.aprobacion === "number"; });
    var aprobado = conUmbral
      ? evaluables.every(function (a) {
          var umbral = typeof a.aprobacion === "number" ? a.aprobacion : config.aprobacion;
          return (estado[a.id].nota || 0) >= umbral;
        })
      : nota >= config.aprobacion;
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

  function mezclar(lista) {
    for (var i = lista.length - 1; i > 0; i--) {
      var j = Math.floor(Math.random() * (i + 1));
      var tmp = lista[i]; lista[i] = lista[j]; lista[j] = tmp;
    }
    return lista;
  }

  /** Reordena opciones y/o preguntas en la página; la corrección usa los índices originales. */
  function aplicarMezcla(act, seccion) {
    var modo = act.mezclar;
    if (!modo) return;
    if (modo === "opciones" || modo === "todo") {
      seccion.querySelectorAll(".pregunta").forEach(function (caja) {
        var etiquetas = Array.prototype.slice.call(caja.querySelectorAll("label.opcion"));
        var ancla = caja.querySelector(".retro");
        mezclar(etiquetas).forEach(function (l) { caja.insertBefore(l, ancla); });
      });
    }
    if (modo === "preguntas" || modo === "todo") {
      var form = seccion.querySelector("form");
      var boton = form.querySelector("button[type=submit]");
      var cajas = Array.prototype.slice.call(form.querySelectorAll(".pregunta"));
      mezclar(cajas).forEach(function (c) { form.insertBefore(c, boton); });
      form.querySelectorAll(".pregunta .numero").forEach(function (n, i) { n.textContent = (i + 1) + "."; });
    }
  }

  /** HTML de la respuesta correcta, para :mostrar-correctas:. */
  function textoCorrecta(clave, caja) {
    if (clave.tipo === "vf") return clave.correcta ? "Verdadero" : "Falso";
    if (clave.tipo === "corta") return clave.respuestas[0] || "";
    if (clave.tipo === "numerica") {
      var r = clave.respuestas[0] || {};
      if (r.min !== undefined) return "entre " + r.min + " y " + r.max;
      return String(r.value) + (r.tolerance ? " ± " + r.tolerance : "");
    }
    return (clave.correctas || []).map(function (j) {
      var entrada = caja.querySelector('input[value="' + j + '"]');
      var texto = entrada && entrada.parentNode.querySelector("span");
      return texto ? texto.innerHTML : "";
    }).join(" o ");
  }

  function prepararCuestionario(act, seccion) {
    var form = seccion.querySelector("form");
    var boton = form.querySelector("button[type=submit]");
    var resultado = seccion.querySelector(".resultado");
    function caja(i) { return seccion.querySelector('.pregunta[data-pregunta="' + i + '"]'); }
    function restantes() {
      return act.intentos ? act.intentos - ((estado[act.id] && estado[act.id].intentos) || 0) : Infinity;
    }
    function cerrarSiAgotado() {
      if (restantes() > 0) return false;
      form.querySelectorAll("input").forEach(function (e) { e.disabled = true; });
      boton.disabled = true;
      return true;
    }
    function leyendaIntentos() {
      var quedan = restantes();
      if (quedan === Infinity) return "";
      if (quedan <= 0) return " No quedan intentos.";
      return quedan === 1 ? " Queda 1 intento." : " Quedan " + quedan + " intentos.";
    }

    aplicarMezcla(act, seccion);
    if (estado[act.id] && estado[act.id].hecha) {
      resultado.textContent = (act.evaluable
        ? "Ya entregaste este cuestionario: " + estado[act.id].nota + "/100."
        : "Ya registraste tu respuesta.") + (cerrarSiAgotado() ? " No quedan intentos." : leyendaIntentos() ||
        " Podés volver a entregarlo.");
    }
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      if (restantes() <= 0) return;
      var faltan = 0, correctas = 0, conClave = 0;
      var corregidas = act.claves.map(function (clave, i) {
        var r = corregir(clave, caja(i));
        if (!r.respondida) faltan++;
        return r;
      });
      if (faltan) {
        resultado.textContent = faltan === 1
          ? "Falta responder 1 pregunta."
          : "Faltan responder " + faltan + " preguntas.";
        return;
      }
      var anterior = estado[act.id] || {};
      var registro = { hecha: true, intentos: (anterior.intentos || 0) + 1 };
      estado[act.id] = registro;
      var agotado = restantes() <= 0;
      var mostrar = act.mostrar === "si" || (act.mostrar === "al-agotar" && agotado);
      var sinClave = [];
      corregidas.forEach(function (r, i) {
        var clave = act.claves[i];
        var c = caja(i);
        var retro = c.querySelector(".retro");
        var partes = [];
        if (r.correcta === null) {
          sinClave.push(r.elegida);
          partes.push("Respuesta registrada: la corrige el equipo docente.");
        } else {
          conClave++;
          if (r.correcta) correctas++;
          partes.push(r.correcta ? "✓ Correcto." : "✗ Incorrecto.");
          c.classList.toggle("correcta", r.correcta);
          c.classList.toggle("incorrecta", !r.correcta);
          if (!r.correcta && mostrar) partes.push("Respuesta correcta: " + textoCorrecta(clave, c) + ".");
        }
        if (clave.retro && clave.retro[r.elegida]) partes.push(clave.retro[r.elegida]);
        if (clave.general) partes.push(clave.general);
        retro.innerHTML = partes.join(" ");
      });
      // Solo lo que no se puede corregir acá se guarda para el equipo docente.
      if (sinClave.length) registro.respuestas = sinClave;
      if (conClave) {
        registro.nota = Math.round((correctas / conClave) * 100);
        resultado.textContent = "Calificación: " + registro.nota + "/100 (" + correctas + " de " +
          conClave + " correctas)." + leyendaIntentos();
      } else {
        resultado.textContent = "Respuestas registradas." + leyendaIntentos();
      }
      cerrarSiAgotado();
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
