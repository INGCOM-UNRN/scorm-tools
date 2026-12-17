/**
 * Contenedor de `scorm-tools from-myst --un-sco`: todo el sitio es un único SCO.
 *
 * myst-curso.html muestra el índice y carga cada página en un iframe. Para las páginas, este
 * contenedor es el LMS: expone su propio API_1484_11, guarda lo que cada una informa y lo suma
 * para el LMS real (SCORM 1.2 o 2004):
 *
 * - progreso: páginas completas / páginas; completo cuando están todas;
 * - nota: promedio de las páginas con cuestionarios evaluables (las no entregadas cuentan 0);
 * - aprobado cuando aprueban todas esas páginas, desaprobado si alguna desaprobó y ya están
 *   todas calificadas;
 * - cmi.suspend_data guarda el estado de cada página y la última visitada, para retomar ahí.
 */
(function () {
  "use strict";

  var datos = JSON.parse(document.getElementById("scorm-curso").textContent);
  var marco = document.getElementById("marco");
  var base = location.href.replace(/[?#].*$/, "").replace(/[^\/]*$/, "");
  var porRuta = {};
  datos.paginas.forEach(function (p, i) { p.orden = i; porRuta[p.ruta] = p; });

  // ------------------------------------------------------------ LMS real
  var lms = { api: null, version: null, conectado: false, inicio: Date.now() };

  function buscarAPI() {
    // Desde el padre: esta misma ventana tiene el API que ven las páginas.
    var win = window.parent !== window ? window.parent : window.opener;
    for (var i = 0; win && i < 500; i++) {
      if (win.API_1484_11) return { api: win.API_1484_11, version: "2004" };
      if (win.API) return { api: win.API, version: "1.2" };
      if (win.parent && win.parent !== win) win = win.parent;
      else if (win.opener) win = win.opener;
      else break;
    }
    return null;
  }

  function escribir(clave12, clave2004, valor) {
    if (!lms.conectado) return;
    var clave = lms.version === "2004" ? clave2004 : clave12;
    if (!clave) return;
    if (lms.version === "2004") lms.api.SetValue(clave, String(valor));
    else lms.api.LMSSetValue(clave, String(valor));
  }

  function leer(clave12, clave2004) {
    if (!lms.conectado) return "";
    var clave = lms.version === "2004" ? clave2004 : clave12;
    return String(lms.version === "2004" ? lms.api.GetValue(clave) : lms.api.LMSGetValue(clave));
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
    escribir("cmi.core.exit", "cmi.exit", "suspend");
    guardar();
    if (lms.version === "2004") lms.api.Terminate("");
    else lms.api.LMSFinish("");
    lms.conectado = false;
  }

  // ------------------------------------------------------------ estado
  // paginas[ruta] = {a: estado de sus actividades, c: 1 si está completa, n: nota, ok: 1|0}
  var paginas = {};
  var ultima = null;

  function restaurar() {
    try {
      var guardado = JSON.parse(leer("cmi.suspend_data", "cmi.suspend_data") || "null");
      if (guardado && guardado.un) {
        paginas = guardado.p || {};
        ultima = guardado.u || null;
      }
    } catch (e) { /* suspend_data ajeno: se ignora */ }
  }

  function informar() {
    var completas = 0, evaluables = 0, suma = 0, aprobadas = 0, calificadas = 0;
    datos.paginas.forEach(function (pg) {
      var p = paginas[pg.ruta] || {};
      if (p.c) completas++;
      if (!pg.evaluable) return;
      evaluables++;
      suma += typeof p.n === "number" ? p.n : 0;
      if (p.ok === 1) aprobadas++;
      if (p.ok === 0 || p.ok === 1) calificadas++;
    });
    var total = datos.paginas.length;
    var completo = completas === total;
    escribir(null, "cmi.suspend_data", JSON.stringify({ v: 1, un: 1, u: ultima, p: paginas }));
    escribir("cmi.core.lesson_location", "cmi.location", ultima || "");
    escribir(null, "cmi.progress_measure", (completas / total).toFixed(2));
    escribir(null, "cmi.completion_status", completo ? "completed" : "incomplete");
    var estado12 = completo ? "completed" : "incomplete";
    if (evaluables) {
      var nota = Math.round(suma / evaluables);
      escribir("cmi.core.score.raw", "cmi.score.raw", nota);
      escribir("cmi.core.score.min", "cmi.score.min", 0);
      escribir("cmi.core.score.max", "cmi.score.max", 100);
      escribir(null, "cmi.score.scaled", (nota / 100).toFixed(2));
      var exito = aprobadas === evaluables ? "passed" : calificadas === evaluables ? "failed" : "unknown";
      escribir(null, "cmi.success_status", exito);
      if (completo) estado12 = exito === "passed" ? "passed" : "failed";
    }
    escribir("cmi.core.lesson_status", null, estado12);
    guardar();
    marcarIndice();
  }

  // ------------------------------------------- el LMS que ven las páginas
  var actual = null, valores = {};

  function rutaDelMarco() {
    try {
      var href = marco.contentWindow.location.href.replace(/[?#].*$/, "");
      return href.indexOf(base) === 0 ? decodeURIComponent(href.slice(base.length)) : null;
    } catch (e) {
      return null;  // una página de otro origen
    }
  }

  function volcar() {
    if (!actual || !porRuta[actual]) return;
    var p = paginas[actual] || (paginas[actual] = {});
    if (valores["cmi.suspend_data"]) {
      try { p.a = JSON.parse(valores["cmi.suspend_data"]).a; } catch (e) { /* se ignora */ }
    }
    if (valores["cmi.completion_status"] === "completed") p.c = 1;
    if (valores["cmi.score.raw"] !== undefined) p.n = Number(valores["cmi.score.raw"]);
    if (valores["cmi.success_status"] === "passed") p.ok = 1;
    else if (valores["cmi.success_status"] === "failed") p.ok = 0;
    informar();
  }

  // Una página llama Initialize mientras se carga, cuando el iframe ya muestra su dirección, y
  // Terminate al irse, antes de que la siguiente se inicie. La página informa antes del load
  // del iframe: `ultima` se fija acá para que lo guardado ya apunte a ella.
  window.API_1484_11 = {
    Initialize: function () {
      actual = rutaDelMarco();
      valores = {};
      if (porRuta[actual]) mostrarPagina(actual);
      return "true";
    },
    GetValue: function (clave) {
      var p = paginas[actual];
      return clave === "cmi.suspend_data" && p && p.a ? JSON.stringify({ v: 1, a: p.a }) : "";
    },
    SetValue: function (clave, valor) { valores[clave] = String(valor); return "true"; },
    Commit: function () { volcar(); return "true"; },
    Terminate: function () { volcar(); actual = null; return "true"; },
    GetLastError: function () { return "0"; },
    GetErrorString: function () { return ""; },
    GetDiagnostic: function () { return ""; }
  };

  // ------------------------------------------------------------ navegación
  var enlaces = Array.prototype.slice.call(document.querySelectorAll("nav.indice a[data-ruta]"));
  var anterior = document.getElementById("anterior");
  var siguiente = document.getElementById("siguiente");
  var indice = document.getElementById("indice");
  var botonIndice = document.getElementById("ver-indice");

  function ir(ruta) { marco.src = ruta; }

  function marcarIndice() {
    enlaces.forEach(function (a) {
      var p = paginas[a.getAttribute("data-ruta")] || {};
      var marca = a.querySelector(".estado");
      var texto = p.ok === 0 ? "desaprobada" : p.c ? "completa" : "";
      a.classList.toggle("completa", !!p.c && p.ok !== 0);
      a.classList.toggle("desaprobada", p.ok === 0);
      marca.textContent = texto ? " (" + texto + ")" : "";
    });
  }

  /** Índice, botones y título para la página que muestra el iframe. */
  function mostrarPagina(ruta) {
    var pg = porRuta[ruta];
    ultima = ruta;
    enlaces.forEach(function (a) {
      if (a.getAttribute("data-ruta") === ruta) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    });
    anterior.disabled = pg.orden === 0;
    siguiente.disabled = pg.orden === datos.paginas.length - 1;
    document.title = pg.titulo + " · " + datos.titulo;
    try { marco.contentDocument.documentElement.classList.add("en-curso"); } catch (e) { /* otro origen */ }
  }

  // Las páginas del curso llaman Initialize mientras cargan (ver arriba); el load cubre las que
  // no tienen runtime, como un archivo descargable o una página suelta.
  marco.addEventListener("load", function () {
    var ruta = rutaDelMarco();
    if (!ruta || !porRuta[ruta]) return;
    mostrarPagina(ruta);
    escribir("cmi.core.lesson_location", "cmi.location", ruta);
    guardar();
    if (window.matchMedia("(max-width: 48rem)").matches) mostrarIndice(false);
  });

  anterior.addEventListener("click", function () {
    var pg = porRuta[ultima];
    if (pg && pg.orden > 0) ir(datos.paginas[pg.orden - 1].ruta);
  });
  siguiente.addEventListener("click", function () {
    var pg = porRuta[ultima];
    if (pg && pg.orden < datos.paginas.length - 1) ir(datos.paginas[pg.orden + 1].ruta);
  });

  function mostrarIndice(ver) {
    botonIndice.setAttribute("aria-expanded", ver ? "true" : "false");
    indice.classList.toggle("oculto", !ver);
  }
  botonIndice.addEventListener("click", function () {
    mostrarIndice(botonIndice.getAttribute("aria-expanded") !== "true");
  });

  // ------------------------------------------------------------ arranque
  var h = buscarAPI();
  if (h) {
    lms.api = h.api;
    lms.version = h.version;
    var ok = h.version === "2004" ? h.api.Initialize("") : h.api.LMSInitialize("");
    lms.conectado = ok === "true" || ok === true;
  } else {
    console.warn("[myst-scorm] No hay API de LMS: el curso funciona sin registrar nada.");
  }
  restaurar();
  marcarIndice();
  // El iframe arranca vacío: si cargara una página antes de que exista el API de arriba, la
  // página encontraría el del LMS y le informaría directamente.
  ir(ultima && porRuta[ultima] ? ultima : datos.paginas[0].ruta);
  window.addEventListener("pagehide", terminar);
  window.addEventListener("beforeunload", terminar);
})();
