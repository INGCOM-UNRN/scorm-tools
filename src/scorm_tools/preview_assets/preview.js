/**
 * LMS simulado de `scorm-tools preview`.
 *
 * Expone el API de la versión del curso (window.API para SCORM 1.2, window.API_1484_11 para
 * 2004), lanza cada SCO en un iframe y guarda su modelo de datos en localStorage, como un LMS
 * que recuerda los intentos. Aplica lo que en Moodle decide el LMS y no el SCO:
 *
 * - 1.2: con masteryscore y una nota, lesson_status pasa a passed o failed según la nota;
 * - 2004: con scaled_passing_score (minNormalizedMeasure) y score.scaled, el LMS decide
 *   success_status;
 * - 2004: adl.nav.request (continue, previous, choice) al terminar el SCO.
 *
 * No aplica el resto del secuenciamiento IMSSS (prerrequisitos, reglas de rollup).
 */
(function () {
  "use strict";

  var marco = document.getElementById("sco");
  var registro = document.getElementById("registro");
  var LIMITE = { "1.2": 4096, "2004": 64000 };
  var ERRORES = {
    "0": "Sin error", "101": "Excepción general", "103": "Ya estaba inicializado",
    "112": "Terminate antes de Initialize", "113": "Terminate después de Terminate",
    "122": "GetValue antes de Initialize", "123": "GetValue después de Terminate",
    "132": "SetValue antes de Initialize", "133": "SetValue después de Terminate",
    "142": "Commit antes de Initialize", "143": "Commit después de Terminate",
    "301": "No inicializado", "401": "Elemento no definido", "403": "Elemento de solo lectura",
    "404": "Elemento de solo escritura", "405": "Tipo de dato incorrecto"
  };

  var curso, v12, hojas = [], porId = {}, clave, guardado = {}, reiniciando = false;
  var actual = null, pendiente = null, abierta = false, terminada = false, ultimoError = "0", inicio = 0;

  // -------------------------------------------------------------- modelo de datos
  function k(c12, c2004) { return v12 ? c12 : c2004; }

  var SOLO_LECTURA = v12Set([
    "cmi.core.student_id", "cmi.core.student_name", "cmi.core.entry", "cmi.core.credit", "cmi.core.lesson_mode",
    "cmi.core.total_time", "cmi.student_data.mastery_score", "cmi.launch_data"
  ], [
    "cmi.learner_id", "cmi.learner_name", "cmi.entry", "cmi.credit", "cmi.mode", "cmi.total_time",
    "cmi.scaled_passing_score", "cmi.completion_threshold", "cmi.launch_data", "cmi._version"
  ]);
  var SOLO_ESCRITURA = v12Set(["cmi.core.session_time", "cmi.core.exit"], ["cmi.session_time", "cmi.exit"]);

  function v12Set(a, b) { return { a: a, b: b, tiene: function (x) { return (v12 ? a : b).indexOf(x) >= 0; } }; }

  function datos(id) {
    var d = guardado[id] || (guardado[id] = { cmi: {}, sesiones: 0 });
    return d;
  }

  function persistir() {
    if (reiniciando) return;
    try { localStorage.setItem(clave, JSON.stringify(guardado)); } catch (e) { /* sin almacenamiento */ }
  }

  function segundos(t) {
    if (!t) return 0;
    var m = /^(\d+):(\d{2}):(\d{2}(?:\.\d+)?)$/.exec(t);
    if (m) return +m[1] * 3600 + +m[2] * 60 + +m[3];
    m = /^P(?:(\d+)Y)?(?:(\d+)M)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?)?$/.exec(t);
    if (!m) return 0;
    return (+m[3] || 0) * 86400 + (+m[4] || 0) * 3600 + (+m[5] || 0) * 60 + (+m[6] || 0);
  }

  function duracion(s) {
    s = Math.round(s);
    if (!v12) return "PT" + s + "S";
    function dos(n) { return (n < 10 ? "0" : "") + n; }
    return ("000" + Math.floor(s / 3600)).slice(-4) + ":" + dos(Math.floor(s % 3600 / 60)) + ":" + dos(s % 60);
  }

  /** Lo que decide el LMS a partir de lo que informó el SCO (ver el comentario de arriba). */
  function decidir(id) {
    var item = porId[id], cmi = datos(id).cmi;
    if (item.mastery === null || item.mastery === undefined) return;
    if (v12) {
      var raw = parseFloat(cmi["cmi.core.score.raw"]);
      if (!isNaN(raw)) {
        var estado = raw >= item.mastery ? "passed" : "failed";
        if (cmi["cmi.core.lesson_status"] !== estado) {
          cmi["cmi.core.lesson_status"] = estado;
          anotar("lms", id, "lesson_status → " + estado + " (nota " + raw + ", masteryscore " + item.mastery + ")");
        }
      }
    } else {
      var escalada = parseFloat(cmi["cmi.score.scaled"]);
      if (!isNaN(escalada)) {
        var exito = escalada >= item.mastery / 100 ? "passed" : "failed";
        if (cmi["cmi.success_status"] !== exito) {
          cmi["cmi.success_status"] = exito;
          anotar("lms", id, "success_status → " + exito + " (score.scaled " + escalada +
            ", scaled_passing_score " + item.mastery / 100 + ")");
        }
      }
    }
  }

  function valorInicial(id, elemento) {
    var item = porId[id], d = datos(id);
    switch (elemento) {
      case "cmi.core.student_id": case "cmi.learner_id": return "alumno-prueba";
      case "cmi.core.student_name": case "cmi.learner_name": return "Prueba, Alumno";
      case "cmi.core.credit": case "cmi.credit": return "credit";
      case "cmi.core.lesson_mode": case "cmi.mode": return "normal";
      case "cmi.core.lesson_status": return "not attempted";
      case "cmi.completion_status": case "cmi.success_status": return "unknown";
      case "cmi.core.total_time": case "cmi.total_time": return duracion(d.tiempo || 0);
      case "cmi._version": return "1.0";
      case "cmi.student_data.mastery_score": return item.mastery === null ? "" : String(item.mastery);
      case "cmi.scaled_passing_score": return item.mastery === null ? "" : String(item.mastery / 100);
      case "adl.nav.request_valid.continue": return siguienteHoja(id, 1) ? "true" : "false";
      case "adl.nav.request_valid.previous": return siguienteHoja(id, -1) ? "true" : "false";
      default: return "";
    }
  }

  // -------------------------------------------------------------------- el API
  function error(codigo) { ultimoError = String(codigo); return "false"; }

  function initialize() {
    if (abierta && !terminada) {
      if (pendiente === null) return error(v12 ? 101 : 103);
      anotar("error", actual, "el SCO anterior se fue sin llamar Terminate/LMSFinish");
      cerrar();
    }
    var id = itemDelMarco() || pendiente || actual;
    if (!id) return error(101);
    actual = id; pendiente = null; abierta = true; terminada = false; inicio = Date.now();
    var d = datos(id), cmi = d.cmi;
    var salida = cmi[k("cmi.core.exit", "cmi.exit")];
    cmi[k("cmi.core.entry", "cmi.entry")] = salida === "suspend" ? "resume" : d.sesiones ? "" : "ab-initio";
    delete cmi[k("cmi.core.exit", "cmi.exit")];
    delete cmi[k("cmi.core.session_time", "cmi.session_time")];
    delete cmi["adl.nav.request"];
    d.sesiones++;
    marcarActual();
    anotar("", id, (v12 ? "LMSInitialize" : "Initialize") + " (entry=" + (cmi[k("cmi.core.entry", "cmi.entry")] || "\"\"") + ")");
    persistir();
    pintar(id);
    ultimoError = "0";
    return "true";
  }

  function cerrar() {
    var d = datos(actual), cmi = d.cmi;
    var sesion = cmi[k("cmi.core.session_time", "cmi.session_time")];
    d.tiempo = (d.tiempo || 0) + (sesion ? segundos(sesion) : (Date.now() - inicio) / 1000);
    decidir(actual);
    terminada = true;
    persistir();
    pintar();
  }

  function terminate() {
    if (!abierta) return error(v12 ? 301 : 112);
    if (terminada) return error(v12 ? 101 : 113);
    anotar("", actual, v12 ? "LMSFinish" : "Terminate");
    var id = actual, pedido = datos(id).cmi["adl.nav.request"];
    cerrar();
    if (!v12 && pedido) navegar(id, pedido);
    ultimoError = "0";
    return "true";
  }

  function getValue(elemento) {
    if (!abierta) { error(v12 ? 301 : 122); return ""; }
    if (terminada) { error(v12 ? 101 : 123); return ""; }
    if (SOLO_ESCRITURA.tiene(elemento)) { error(v12 ? 404 : 405); return ""; }
    ultimoError = "0";
    var cmi = datos(actual).cmi;
    if (elemento in cmi) return cmi[elemento];
    return valorInicial(actual, elemento);
  }

  function setValue(elemento, valor) {
    valor = String(valor);
    if (!abierta) { error(v12 ? 301 : 132); anotar("error", actual || pendiente, "SetValue antes de Initialize: " + elemento); return "false"; }
    if (terminada) { error(v12 ? 101 : 133); anotar("error", actual, "SetValue después de Terminate: " + elemento); return "false"; }
    if (SOLO_LECTURA.tiene(elemento)) {
      error(v12 ? 403 : 404);
      anotar("error", actual, elemento + " es de solo lectura");
      return "false";
    }
    if (!/^(cmi|adl)\./.test(elemento)) {
      error(v12 ? 201 : 401);
      anotar("error", actual, "elemento desconocido: " + elemento);
      return "false";
    }
    var cmi = datos(actual).cmi;
    if (cmi[elemento] !== valor) {
      cmi[elemento] = valor;
      var texto = elemento === "cmi.suspend_data" ? valor.length + " caracteres" : valor;
      anotar("", actual, elemento + " = " + texto);
      if (elemento === "cmi.suspend_data" && valor.length > LIMITE[curso.version]) {
        anotar("error", actual, "suspend_data supera el límite de SCORM " + curso.version + " (" +
          LIMITE[curso.version] + " caracteres): un LMS puede truncarlo o rechazarlo");
      }
    }
    ultimoError = "0";
    persistir();
    return "true";
  }

  function commit() {
    if (!abierta) return error(v12 ? 301 : 142);
    if (terminada) return error(v12 ? 101 : 143);
    decidir(actual);
    persistir();
    pintar();
    ultimoError = "0";
    return "true";
  }

  function getLastError() { return ultimoError; }
  function getErrorString(c) { return ERRORES[String(c)] || ""; }
  function getDiagnostic(c) { return ERRORES[String(c || ultimoError)] || ""; }

  function publicarAPI() {
    if (v12) {
      window.API = {
        LMSInitialize: initialize, LMSFinish: terminate, LMSGetValue: getValue, LMSSetValue: setValue,
        LMSCommit: commit, LMSGetLastError: getLastError, LMSGetErrorString: getErrorString,
        LMSGetDiagnostic: getDiagnostic
      };
    } else {
      window.API_1484_11 = {
        Initialize: initialize, Terminate: terminate, GetValue: getValue, SetValue: setValue, Commit: commit,
        GetLastError: getLastError, GetErrorString: getErrorString, GetDiagnostic: getDiagnostic
      };
    }
  }

  // ------------------------------------------------------------- navegación
  function siguienteHoja(id, paso) {
    var i = hojas.indexOf(porId[id]);
    return hojas[i + paso] || null;
  }

  function navegar(id, pedido) {
    var destino = null;
    var eleccion = /^\{target=([^}]+)\}choice$/.exec(pedido);
    if (pedido === "continue") destino = siguienteHoja(id, 1);
    else if (pedido === "previous") destino = siguienteHoja(id, -1);
    else if (eleccion) destino = porId[eleccion[1]] && porId[eleccion[1]].href ? porId[eleccion[1]] : null;
    anotar("lms", id, "adl.nav.request " + pedido + (destino ? " → " + destino.titulo : ""));
    if (destino) setTimeout(function () { lanzar(destino.id); }, 0);
  }

  function lanzar(id) {
    var item = porId[id];
    if (!item || !item.href) return;
    pendiente = id;
    try { localStorage.setItem(clave + ":ultimo", id); } catch (e) { /* sin almacenamiento */ }
    marco.src = "/" + item.href.replace(/^\/+/, "");
    marcarActual(id);
    pintar(id);
  }

  function itemDelMarco() {
    try {
      var ruta = decodeURIComponent(marco.contentWindow.location.pathname).replace(/^\/+/, "");
      for (var i = 0; i < hojas.length; i++) {
        if (hojas[i].href.split(/[?#]/)[0] === ruta) return hojas[i].id;
      }
    } catch (e) { /* otro origen */ }
    return null;
  }

  // ------------------------------------------------------------------ pantalla
  function anotar(tipo, id, texto) {
    var li = document.createElement("li");
    if (tipo) li.className = tipo;
    var sco = document.createElement("span");
    sco.className = "sco";
    sco.textContent = (porId[id] ? porId[id].titulo : "—") + " · ";
    li.appendChild(sco);
    li.appendChild(document.createTextNode((tipo === "lms" ? "LMS: " : "") + texto));
    registro.appendChild(li);
    while (registro.children.length > 300) registro.removeChild(registro.firstChild);
    registro.parentNode.scrollTop = registro.parentNode.scrollHeight;
  }

  function resumen(id) {
    var cmi = (guardado[id] || { cmi: {} }).cmi;
    var estado = v12 ? cmi["cmi.core.lesson_status"] : (cmi["cmi.success_status"] && cmi["cmi.success_status"] !== "unknown"
      ? cmi["cmi.success_status"] : cmi["cmi.completion_status"]);
    var nota = cmi[k("cmi.core.score.raw", "cmi.score.raw")];
    var icono = { passed: ["✓", "ok"], completed: ["✓", "ok"], failed: ["✗", "mal"], incomplete: ["◐", "medio"],
      browsed: ["◐", "medio"] }[estado] || ["○", ""];
    return { estado: estado || (v12 ? "not attempted" : "unknown"), nota: nota, icono: icono };
  }

  function construirIndice(items, ul) {
    items.forEach(function (item) {
      var li = document.createElement("li");
      if (item.href) {
        var b = document.createElement("button");
        b.type = "button";
        b.className = "item";
        b.setAttribute("data-id", item.id);
        b.innerHTML = '<span class="icono" aria-hidden="true"></span><span class="titulo"></span><span class="nota"></span>';
        b.querySelector(".titulo").textContent = item.titulo;
        b.addEventListener("click", function () { lanzar(item.id); });
        li.appendChild(b);
      } else {
        var s = document.createElement("span");
        s.className = "grupo";
        s.textContent = item.titulo;
        li.appendChild(s);
      }
      if (item.hijos.length) {
        var sub = document.createElement("ul");
        construirIndice(item.hijos, sub);
        li.appendChild(sub);
      }
      ul.appendChild(li);
    });
  }

  function marcarActual(id) {
    id = id || actual;
    document.querySelectorAll("nav button.item").forEach(function (b) {
      if (b.getAttribute("data-id") === id) b.setAttribute("aria-current", "true");
      else b.removeAttribute("aria-current");
    });
  }

  var mostrado = null;
  function pintar(id) {
    if (id) mostrado = id;
    id = mostrado || actual;
    document.querySelectorAll("nav button.item").forEach(function (b) {
      var r = resumen(b.getAttribute("data-id"));
      var icono = b.querySelector(".icono");
      icono.textContent = r.icono[0];
      icono.className = "icono " + r.icono[1];
      b.querySelector(".nota").textContent = r.nota ? r.nota : "";
      b.setAttribute("aria-label", b.querySelector(".titulo").textContent + ": " + r.estado +
        (r.nota ? ", nota " + r.nota : ""));
    });
    if (!id) return;
    var item = porId[id], d = guardado[id] || { cmi: {}, sesiones: 0 }, cmi = d.cmi;
    var filas = [["SCO", item.titulo], ["Archivo", item.href]];
    if (v12) {
      filas.push(["lesson_status", cmi["cmi.core.lesson_status"] || "not attempted"]);
      filas.push(["score.raw", cmi["cmi.core.score.raw"] || "—"]);
    } else {
      filas.push(["completion_status", cmi["cmi.completion_status"] || "unknown"]);
      filas.push(["success_status", cmi["cmi.success_status"] || "unknown"]);
      filas.push(["score.raw", cmi["cmi.score.raw"] || "—"]);
      filas.push(["score.scaled", cmi["cmi.score.scaled"] || "—"]);
      filas.push(["progress_measure", cmi["cmi.progress_measure"] || "—"]);
    }
    filas.push(["Aprueba con", item.mastery === null ? "lo que decida el SCO" : item.mastery + "/100"]);
    filas.push(["location", cmi[k("cmi.core.lesson_location", "cmi.location")] || "—"]);
    var sd = cmi["cmi.suspend_data"] || "";
    filas.push(["suspend_data", sd.length + " / " + LIMITE[curso.version] + " caracteres"]);
    filas.push(["Sesiones", String(d.sesiones || 0)]);
    filas.push(["Tiempo total", duracion(d.tiempo || 0)]);
    var dl = document.getElementById("estado");
    dl.innerHTML = "";
    filas.forEach(function (f) {
      var dt = document.createElement("dt"), dd = document.createElement("dd");
      dt.textContent = f[0];
      dd.textContent = f[1];
      if (f[0] === "suspend_data" && sd.length > LIMITE[curso.version]) dd.style.color = "var(--mal)";
      dl.appendChild(dt);
      dl.appendChild(dd);
    });
  }

  // ---------------------------------------------------------------- arranque
  function recorrer(items) {
    items.forEach(function (item) {
      porId[item.id] = item;
      if (item.href) hojas.push(item);
      recorrer(item.hijos);
    });
  }

  fetch("curso.json").then(function (r) { return r.json(); }).then(function (c) {
    curso = c;
    v12 = c.version === "1.2";
    clave = "scorm-preview:" + c.identificador;
    try { guardado = JSON.parse(localStorage.getItem(clave) || "{}"); } catch (e) { guardado = {}; }
    recorrer(c.items);
    publicarAPI();
    document.getElementById("titulo").textContent = c.titulo;
    document.getElementById("version").textContent = "SCORM " + c.version;
    document.title = c.titulo + " · vista previa";
    construirIndice(c.items, document.getElementById("indice"));
    pintar();
    var ultimo = null;
    try { ultimo = localStorage.getItem(clave + ":ultimo"); } catch (e) { /* sin almacenamiento */ }
    var inicial = porId[ultimo] && porId[ultimo].href ? ultimo : hojas.length ? hojas[0].id : null;
    if (inicial) lanzar(inicial);
    else anotar("error", null, "la organización no tiene ningún item que se pueda lanzar");
  });

  document.getElementById("reiniciar").addEventListener("click", function () {
    reiniciando = true;
    try {
      localStorage.removeItem(clave);
      localStorage.removeItem(clave + ":ultimo");
    } catch (e) { /* sin almacenamiento */ }
    location.reload();
  });
  document.getElementById("limpiar").addEventListener("click", function () { registro.innerHTML = ""; });
  window.addEventListener("pagehide", function () { if (abierta && !terminada) persistir(); });
})();
