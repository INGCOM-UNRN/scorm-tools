# Changelog

Todos los cambios notables de este proyecto se documentan en este archivo.
Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/);
versiones según [SemVer](https://semver.org/lang/es/).

## [Sin publicar]

### Agregado

- **from-myst**: convertir un sitio MyST en un curso SCORM, un SCO por página del índice, con
  diagramas de dibu (`{dibu}`, ```` ```estructura ````), ejercicios de deckard (`{deckard}`),
  tracing de idkfa (`{idkfa}`) y cuestionarios de voight (`{voight}`/`{cuestionario}`)
- **doctor**: informar dibu, voight, idkfa y gcc como programas opcionales
- **from-myst**: opciones del sitio en `myst-scorm.yml` (la línea de comandos tiene prioridad)
- **from-myst**: caché de las variantes de idkfa y los SVG de dibu (`--cache`, `--sin-cache`,
  `--resortear`); republicar ya no vuelve a sortear las preguntas
- **from-myst**: avisos con archivo y línea, notas informativas aparte y `--estricto` para CI
- **from-myst**: «¿quisiste decir…?» para directivas, roles, ids de deckard y opciones mal escritos
- **from-myst**: `--build` valida el paquete (`--no-validate`, `--a11y`)
- **from-myst**: `--force` vacía solo un destino que generó from-myst (marca `.from-myst`)
- **from-myst**: opciones de los cuestionarios `:mezclar:`, `:intentos:`, `:mostrar-correctas:` y
  `:aprobacion:`; las opciones desconocidas de las directivas del ecosistema se avisan
- **from-myst**: `moodle_settings.json` junto al curso, ajustado a varios SCO (fuera del `.zip`)
- **from-myst**: `--un-sco` arma todo el sitio como un único SCO con índice propio
- **preview**: probar un curso (carpeta o `.zip`) en un LMS simulado local
- **from-myst**: `{mermaid}` se dibuja con mermaid.js (antes se mostraba como código)
- **from-myst**: `--offline` incluye MathJax y mermaid en el paquete, verificados por SHA-256

### Corregido

- **manifest**: los `<file>` de un recurso van antes que sus `<dependency>`, como pide IMS CP
  (un recurso con dependencias no pasaba la validación XSD)
- **moodle-config**: la calificación de los items anidados se tiene en cuenta (un curso con grupos
  quedaba sin nota) y `--grade-method` describe los valores reales de Moodle (0 a 3)
- **build**: `moodle_settings.json` ya no entra en el `.zip`
- **build**, **from-deckard**, **from-gift**, **from-idkfa**, **playground**: el `.zip` por omisión
  conserva el nombre de la carpeta (`curso-1.2/` daba `curso-1.zip`)

## [2027-A.0] - 2026-12-02

### Agregado

- **a11y**: auditar cabeceras de tablas WCAG 2.1 AA y exponer check-a11y (`d506aaa`)
- **validate**: --a11y revisa la accesibilidad de las páginas del paquete (revisión 05 §3) (`58d6a3a`)

### Cambiado

- **gift**: delega parseo GIFT en voight convert gift-to-json (SCORM-D0902) (`991d04a`)
- **diagram-memory**: delegar en bishop, el dueño de los diagramas de memoria (`cfb1ad9`)
- **cli**: usar el TyperConErrores y los textos en español de yutani (N-ECO-14) (`5638403`)

### Corregido

- **deps,mypy**: actualizar pines con yutani y anotar catalogo kaneda (`bcd82fb`)
- **mensajes**: unificar términos con el apunte en los textos docentes (Ola 43) (`32d8389`)
- **diagram-memory**: delegar en bishop solo su propio snapshot y aceptar su formato en las pruebas (`a3d1965`)
- **playground**: no pisar un directorio con archivos sin --force (`c4a12ec`)
- **cli**: emitir el JSON y el Markdown sin pasar por Rich (N-SCORM-01) (`488debe`)
- **cli**: una ruta de entrada que no existe es un error de uso (N-ECO-18) (`3d7975c`)

### Documentación

- **readme**: actualizar información de contacto (`87bb553`)
- **readme**: códigos de salida y salida JSON en la referencia generada (N-ECO-09) (`6f6d421`)
- **manual**: instalar desde git y no desde la ruta local del docente (N-ECO-21) (`d87b7c0`)
- **readme**: referencia generada de requisitos por sistema y comandos (N-ECO-09) (`4ec5441`)

### Mantenimiento

- **workflows**: actualizar actions a versiones con Node.js 24 (`d7b64a7`)
- **deps**: actualizar pin de yutani a 6e42d7ab (`09e34b0`)
- **deps**: apuntar yutani a INGCOM-UNRN (`d450df1`)
- **paridad**: el test de paridad GIFT se llama por voight (`c69ed41`)
- **paridad**: comparar con el parser de voight (antes moodle-toolbox) (`0a98902`)
- **mypy**: tipos del paquete sin errores y exigidos en el CI (`e86c4ea`)
- **ruff**: exigir las reglas B (bugbear, sin B008) (`8ac208a`)
- **deps**: sube yutani a cf49348 (problemas de YAML en español) y alinea fijaciones (`db06c9b`)
- **deps**: subir yutani a 31f79c9 (taxonomía común de hallazgos) (`6cf8e2e`)
- **pyproject**: apuntar las URLs al repositorio real (N-ECO-11) (`d021f15`)
- **deps**: subir yutani a 4b99a42 (N-ECO-14) (`ee63696`)
- **deps**: declarar bishop, kaneda y spunkmeyer como extras en lugar de importarlos de carpetas hermanas (N-ECO-01) (`3c7112a`)

## [0.2.0] - 2026-09-28

Primera versión con registro de cambios; lo anterior está en el historial de git.

### Agregado

- **cli**: cumplir el contrato de línea de comandos de LINEAMIENTOS §3.2 (N-ECO-04) (`406af74`)

### Cambiado

- **cli**: tomar la versión de scorm_tools.__version__ en lugar de repetirla (N-ECO-06) (`2ffd13e`)

### Corregido

- **cli**: mostrar los errores de datos como mensajes en lugar de tracebacks (N-ECO-05) (`c63d656`)

### Documentación

- agregar el texto de la licencia GPL-3.0-or-later que declara pyproject (N-ECO-06) (`bb4ea22`)
- incorporar manual de uso integral y referencia tecnica (scorm-tools) (`2ceebcb`)

### Mantenimiento

- **calidad**: verificar errores de Python y dependencias vulnerables (N-ECO-08, N-ECO-13) (`fad33a7`)
