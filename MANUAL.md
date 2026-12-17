# Manual de Uso y Referencia Técnica: scorm-tools

> **SCORM-TOOLS** — Herramientas para crear, empaquetar y validar contenido SCORM (1.2 / 2004) para Moodle.
> **Versión:** `0.1.0` · **CLI principal:** `scorm-tools` · **Plugin Ripley:** `scorm-tools`

---

## 1. Arquitectura y Propósito Pedagógico

`scorm-tools` forma parte del ecosistema de herramientas de la cátedra de Programación 1 (UNRN). Su objetivo central es resolver de forma modular, determinista y automatizada las tareas asociadas a su dominio específico dentro del ciclo de desarrollo, evaluación y aprendizaje de software en C.

### Alcance Funcional (Qué cubre)
- Inicialización, validación formal y empaquetado de módulos de aprendizaje interactivo en formato SCORM para Moodle.
- Soporte completo para especificaciones SCORM 1.2 y SCORM 2004 4th Edition.
- Validación rigurosa de manifiestos `imsmanifest.xml` contra los esquemas XSD oficiales provistos localmente.
- Accesibilidad de las páginas HTML del paquete (`validate --a11y`, criterios de WCAG 2.1): idioma, `<title>`, texto alternativo, orden de encabezados, enlaces, campos sin etiqueta, iframes, subtítulos y contraste.
- Scaffolding declarativo de cursos a través de archivo de configuración `scorm.yaml`.
- Generación de paquetes comprimidos `.zip` listos para desplegar en plataformas LMS.

### Límites de Responsabilidad y Delegación (Qué no cubre)
- Autoría del contenido interactivo HTML, CSS o JavaScript del módulo.
- Calificación directa de entregas de código de software (delegado a `dredd`).
- Gestión de bancos de preguntas Moodle XML o GIFT (delegado a `voight`).

### Principios de Diseño
- **Enfoque Pedagógico:** Diagnósticos y mensajes en español rioplatense orientados a facilitar la comprensión de errores conceptuales.
- **Salida Estructurada Dual:** Soporte nativo para visualización enriquecida en terminal (Rich) y salida parseable para orquestadores (`--json`).
- **Integración Contractual:** Capacidad de emitir secciones de reporte para `dredd` (`dredd-section`) y actuar como satélite orquestado por `ripley`.
- **Idempotencia y Robustez:** Validación de precondiciones y comandos de autodiagnóstico (`doctor`) para verificación del entorno.

---

## 2. Instalación y Requisitos

### Requisitos del Sistema
- **Python:** `>= 3.10` (recomendado Python 3.11 o 3.12).
- **Gestor de paquetes:** [`uv`](https://github.com/astral-sh/uv) (entorno estándar de cátedra).
- **Toolchain C (si aplica):** GCC / Clang, Make, GDB y bibliotecas estándar de desarrollo.

### Instalación en el Entorno de Usuario
Para instalar la herramienta de forma global y aislada en el sistema mediante `uv tool`:
```bash
uv tool install "scorm-tools[ecosistema] @ git+https://github.com/INGCOM-UNRN/scorm-tools"
```

### Verificación de Instalación
Ejecutá el comando `doctor` para constatar que todas las dependencias y binarios requeridos estén presentes y operativos:
```bash
scorm-tools doctor
```

---

## 3. Guía Integral de Comandos (CLI)

| Comando | Descripción Breve |
| :--- | :--- |
| [`scorm-tools doctor`](#doctor) | Verificá el estado del entorno, dependencias y esquemas XSD de scorm-tools. |
| [`scorm-tools init`](#init) | Creá un curso SCORM de ejemplo listo para editar. |
| [`scorm-tools build`](#build) | Generá imsmanifest.xml y empaquetá el curso en un .zip para Moodle. |
| [`scorm-tools validate`](#validate) | Validá un paquete SCORM contra el esquema XSD y reglas de Moodle. |
| [`scorm-tools info`](#info) | Mostrá un resumen de la estructura del curso definida en scorm.yaml. |
| [`scorm-tools preview`](#preview) | Probá el curso en un LMS simulado: índice, estado de cada SCO y llamadas al API. |
| [`scorm-tools check-sequencing`](#checksequencing) | Verificá el grafo de secuenciamiento IMSSS y detectá ciclos o actividades huérfanas. |
| [`scorm-tools check-size`](#checksize) | Audita el peso del paquete y su desglose por tipo de contenido para Moodle. |
| [`scorm-tools moodle-config`](#moodleconfig) | Generá la configuración recomendada de actividad Moodle (moodle_settings.json). |
| [`scorm-tools from-deckard`](#fromdeckard) | Convertí una guía de ejercicios de Deckard a un curso SCORM interactivo. |
| [`scorm-tools from-gift`](#fromgift) | Convertí un banco de preguntas GIFT (Moodle) en un módulo SCORM interactivo autoevaluable. |
| [`scorm-tools audit-c`](#auditc) | Auditá fragmentos de código C embebidos en el contenido SCORM contra reglas Ripley. |
| [`scorm-tools dredd-sync`](#dreddsync) | Procesá registros de tracking de Moodle SCORM para integrarlos al calificador docente Dredd. |
| [`scorm-tools diagram-memory`](#diagrammemory) | Generá un diagrama Mermaid de memoria Stack y Heap (Bishop/Sebastian) para lecciones SCORM. |
| [`scorm-tools from-idkfa`](#fromidkfa) | Convertí una plantilla de tracing C de IDKFA a una lección interactiva SCORM autoevaluable. |
| [`scorm-tools playground`](#playground) | Generá un módulo SCORM interactivo con compilador C WebAssembly en el navegador. |
| [`scorm-tools from-myst`](#frommyst) | Convertí un sitio MyST en un curso SCORM (diagramas dibu, idkfa, deckard y cuestionarios de voight). |

### `scorm-tools doctor`

Verificá el estado del entorno, dependencias y esquemas XSD de scorm-tools.

#### Opciones y Banderas
| Opción / Banderas | Tipo | Por Defecto | Descripción |
| :--- | :--- | :--- | :--- |
| `--json` | `bool` | `False` | Emite el resultado en formato JSON versionado. |

#### Ejemplo de Invocación
```bash
scorm-tools doctor
```

### `scorm-tools init`

Creá un curso SCORM de ejemplo listo para editar.

#### Argumentos
| Argumento | Tipo | Descripción |
| :--- | :--- | :--- |
| `target` | `Path` | Directorio destino del nuevo curso. |
| `title` | `str` | Título del curso. |

#### Opciones y Banderas
| Opción / Banderas | Tipo | Por Defecto | Descripción |
| :--- | :--- | :--- | :--- |
| `--scorm-version` | `ScormVersion` | `ScormVersion.SCORM_2004_4ED` | Versión de SCORM (1.2 o 2004). |
| `--id` | `Optional[str]` | `None` | Identificador único del curso (por defecto se deriva del título). |
| `--json` | `bool` | `False` | Emite el resultado en formato JSON versionado. |

#### Ejemplo de Invocación
```bash
scorm-tools init <target> <title>
```

### `scorm-tools build`

Generá imsmanifest.xml y empaquetá el curso en un .zip para Moodle.

#### Argumentos
| Argumento | Tipo | Descripción |
| :--- | :--- | :--- |
| `source` | `Path` | Directorio del curso (con scorm.yaml). |

#### Opciones y Banderas
| Opción / Banderas | Tipo | Por Defecto | Descripción |
| :--- | :--- | :--- | :--- |
| `--output`, `-o` | `Optional[Path]` | `None` | Ruta del .zip resultante (por defecto, `<source>.zip` junto a la carpeta: `curso-1.2/` → `curso-1.2.zip`). |
| `--validate/--no-validate` | `bool` | `True` | Validar el paquete tras generarlo. |
| `--minify` | `bool` | `False` | Minificar scripts JavaScript y estilos CSS antes de empaquetar. |
| `--sourcemap` | `bool` | `False` | Generar source maps .map para archivos minificados. |
| `--inject-resizer` | `bool` | `False` | Inyectar helper iframe-resizer para vista enmarcada en Moodle. |
| `--completed-on-view` | `bool` | `False` | Marcar automáticamente el SCO como completado al abrirse. |
| `--json` | `bool` | `False` | Emite el resultado en formato JSON versionado. |

#### Ejemplo de Invocación
```bash
scorm-tools build <source>
```

### `scorm-tools validate`

Validá un paquete SCORM contra el esquema XSD y reglas de Moodle.

#### Argumentos
| Argumento | Tipo | Descripción |
| :--- | :--- | :--- |
| `path` | `Path` | Paquete SCORM: directorio o archivo .zip. |

#### Opciones y Banderas
| Opción / Banderas | Tipo | Por Defecto | Descripción |
| :--- | :--- | :--- | :--- |
| `--json` | `bool` | `False` | Emite el informe en formato JSON estructurado. |
| `--md`, `--output-md` | `bool` | `False` | Emite el informe en formato Markdown. |
| `--a11y` | `bool` | `False` | Revisa también la accesibilidad de las páginas HTML (WCAG 2.1). |

Con `--a11y` revisa además la accesibilidad de cada página HTML del paquete (WCAG 2.1, los mismos
criterios que `myst-tools check-a11y` aplica al fuente MyST). Los errores invalidan el paquete y los
avisos se informan; en `--json`, la lista `accesibilidad` trae cada hallazgo con archivo, línea, regla
y severidad.

| Regla | Severidad | Qué detecta |
| :--- | :--- | :--- |
| `idioma`, `titulo-pagina` | error | `<html>` sin `lang`; página sin `<title>`. |
| `alt-faltante`, `alt-generico` | error, aviso | `<img>` sin `alt` (o `alt=""` si es decorativa); un alt que no describe nada. |
| `encabezado-salto`, `titulo-repetido` | error, aviso | `<h2>` → `<h4>`; más de un `<h1>`. |
| `enlace-generico`, `enlace-sin-texto` | error | Enlaces «acá» o «click aquí»; enlaces sin texto ni `aria-label`. |
| `campo-sin-etiqueta` | error | `<input>`, `<select>` o `<textarea>` sin `<label>` ni `aria-label`. |
| `iframe-sin-titulo`, `video-sin-subtitulos` | error, aviso | `<iframe>` sin `title`; `<video>` sin `<track kind="captions">`. |
| `contraste` | error, o aviso sin fondo declarado | `style="color: …"` con contraste menor que 4.5:1. |

#### Ejemplo de Invocación
```bash
scorm-tools validate <path>
scorm-tools validate mi-curso.zip --a11y
```

### `scorm-tools info`

Mostrá un resumen de la estructura del curso definida en scorm.yaml.

#### Argumentos
| Argumento | Tipo | Descripción |
| :--- | :--- | :--- |
| `source` | `Path` | Directorio del curso (con scorm.yaml). |

#### Opciones y Banderas
| Opción / Banderas | Tipo | Por Defecto | Descripción |
| :--- | :--- | :--- | :--- |
| `--json` | `bool` | `False` | Emite la estructura del curso en formato JSON estructurado. |

#### Ejemplo de Invocación
```bash
scorm-tools info <source>
```

### `scorm-tools preview`

Probá el curso en un LMS simulado: índice, estado de cada SCO y llamadas al API.

#### Argumentos
| Argumento | Tipo | Descripción |
| :--- | :--- | :--- |
| `source` | `Path` | Curso: carpeta con `imsmanifest.xml` o `scorm.yaml` (sin armar), o paquete `.zip`. |

#### Opciones y Banderas
| Opción / Banderas | Tipo | Por Defecto | Descripción |
| :--- | :--- | :--- | :--- |
| `--puerto`, `-p` | `int` | `8000` | Puerto local; si está ocupado se prueban los siguientes. |
| `--abrir/--no-abrir` | `bool` | `True` | Abrir la vista previa en el navegador. |

#### Qué muestra
Sirve el curso en `127.0.0.1` (sin caché: al regenerar el curso, alcanza con recargar) y abre
`/__preview/`, una página que hace de LMS:

- el índice de la organización por omisión, con el estado (○ sin empezar, ◐ incompleto, ✓,
  ✗) y la nota de cada SCO;
- el SCO en un iframe, que encuentra el API de la versión del curso (`API` para 1.2,
  `API_1484_11` para 2004; solo uno, como en un LMS);
- el modelo de datos del SCO actual: completitud, aprobación, nota, `location`, cuánto de
  `suspend_data` usa contra el límite de la versión (4096 en 1.2), sesiones y tiempo total;
- las llamadas al API, con los errores (un `SetValue` antes de `Initialize`, un elemento de solo
  lectura) en rojo.

Lo guardado queda en el navegador, como un LMS que recuerda los intentos: al volver a un SCO
llega `entry=resume`. «Empezar de cero» lo borra. El LMS simulado aplica lo que en Moodle decide
el LMS y no el SCO: `masteryscore` en 1.2 y `scaled_passing_score` (`minNormalizedMeasure`) en
2004 deciden el aprobado a partir de la nota, y `adl.nav.request` (`continue`, `previous`,
`choice`) navega al terminar el SCO. No aplica el resto del secuenciamiento IMSSS
(prerrequisitos, rollup): para eso está `check-sequencing`.

#### Ejemplo de Invocación
```bash
scorm-tools from-myst ./apunte ./scorm-apunte --force && scorm-tools preview ./scorm-apunte
scorm-tools preview curso.zip --puerto 9000 --no-abrir
```

### `scorm-tools check-sequencing`

Verificá el grafo de secuenciamiento IMSSS y detectá ciclos o actividades huérfanas.

#### Argumentos
| Argumento | Tipo | Descripción |
| :--- | :--- | :--- |
| `source` | `Path` | Directorio del curso (con scorm.yaml). |

#### Opciones y Banderas
| Opción / Banderas | Tipo | Por Defecto | Descripción |
| :--- | :--- | :--- | :--- |
| `--json` | `bool` | `False` | Emite el análisis del grafo en formato JSON estructurado. |

#### Ejemplo de Invocación
```bash
scorm-tools check-sequencing <source>
```

### `scorm-tools check-size`

Audita el peso del paquete y su desglose por tipo de contenido para Moodle.

#### Argumentos
| Argumento | Tipo | Descripción |
| :--- | :--- | :--- |
| `path` | `Path` | Paquete SCORM: archivo .zip o directorio. |

#### Opciones y Banderas
| Opción / Banderas | Tipo | Por Defecto | Descripción |
| :--- | :--- | :--- | :--- |
| `--max-mb` | `float` | `50.0` | Límite máximo permitido en MB (defecto: 50MB). |
| `--json` | `bool` | `False` | Emite el informe de tamaño en formato JSON estructurado. |

#### Ejemplo de Invocación
```bash
scorm-tools check-size <path>
```

### `scorm-tools moodle-config`

Generá la configuración recomendada de actividad Moodle (moodle_settings.json).

#### Argumentos
| Argumento | Tipo | Descripción |
| :--- | :--- | :--- |
| `source` | `Path` | Directorio del curso (con scorm.yaml). |

#### Opciones y Banderas
| Opción / Banderas | Tipo | Por Defecto | Descripción |
| :--- | :--- | :--- | :--- |
| `--output`, `-o` | `Optional[Path]` | `None` | Ruta donde guardar moodle_settings.json (opcional). |
| `--grade-method` | `int` (0-3) | `1` | Método de calificación de Moodle: 0=Objetos de aprendizaje, 1=Más alta, 2=Promedio, 3=Suma. |
| `--max-attempts` | `int` | `3` | Número máximo de intentos permitidos. |
| `--popup` | `int` | `0` | Visualización: 0=Enmarcado en página, 1=Nueva ventana. |
| `--json` | `bool` | `False` | Emite la configuración exclusivamente en JSON. |

#### Ejemplo de Invocación
```bash
scorm-tools moodle-config <source>
```

### `scorm-tools from-deckard`

Convertí una guía de ejercicios de Deckard a un curso SCORM interactivo.

#### Argumentos
| Argumento | Tipo | Descripción |
| :--- | :--- | :--- |
| `guia` | `Path` | Archivo guia.yaml de ejercicios de Deckard. |
| `target` | `Path` | Directorio destino del paquete SCORM. |

#### Opciones y Banderas
| Opción / Banderas | Tipo | Por Defecto | Descripción |
| :--- | :--- | :--- | :--- |
| `--scorm-version` | `ScormVersion` | `ScormVersion.SCORM_2004_4ED` | Versión SCORM (1.2 o 2004). |
| `--build`, `-b` | `bool` | `False` | Compilar automáticamente a archivo .zip tras generar los fuentes. |
| `--json` | `bool` | `False` | Emite el resultado en formato JSON versionado. |

#### Ejemplo de Invocación
```bash
scorm-tools from-deckard <guia> <target>
```

### `scorm-tools from-gift`

Convertí un banco de preguntas GIFT (Moodle) en un módulo SCORM interactivo autoevaluable.

#### Argumentos
| Argumento | Tipo | Descripción |
| :--- | :--- | :--- |
| `gift_file` | `Path` | Archivo de preguntas en formato GIFT. |
| `target` | `Path` | Directorio destino del paquete SCORM. |

#### Opciones y Banderas
| Opción / Banderas | Tipo | Por Defecto | Descripción |
| :--- | :--- | :--- | :--- |
| `--title`, `-t` | `str` | `Cuestionario SCORM` | Título del cuestionario. |
| `--build`, `-b` | `bool` | `False` | Compilar automáticamente a archivo .zip tras generar los fuentes. |
| `--json` | `bool` | `False` | Emite el resultado en formato JSON versionado. |

#### Ejemplo de Invocación
```bash
scorm-tools from-gift <gift_file> <target>
```

### `scorm-tools audit-c`

Auditá fragmentos de código C embebidos en el contenido SCORM contra reglas Ripley.

#### Argumentos
| Argumento | Tipo | Descripción |
| :--- | :--- | :--- |
| `source` | `Path` | Directorio del curso SCORM a auditar. |

#### Opciones y Banderas
| Opción / Banderas | Tipo | Por Defecto | Descripción |
| :--- | :--- | :--- | :--- |
| `--json` | `bool` | `False` | Emite los hallazgos en formato JSON estructurado. |

#### Ejemplo de Invocación
```bash
scorm-tools audit-c <source>
```

### `scorm-tools dredd-sync`

Procesá registros de tracking de Moodle SCORM para integrarlos al calificador docente Dredd.

#### Argumentos
| Argumento | Tipo | Descripción |
| :--- | :--- | :--- |
| `tracking_file` | `Path` | Archivo JSON con registros de tracking SCORM exportados. |

#### Opciones y Banderas
| Opción / Banderas | Tipo | Por Defecto | Descripción |
| :--- | :--- | :--- | :--- |
| `--output`, `-o` | `Optional[Path]` | `None` | Archivo donde guardar el reporte para Dredd. |
| `--json` | `bool` | `False` | Emite el resultado en formato JSON versionado. |

#### Ejemplo de Invocación
```bash
scorm-tools dredd-sync <tracking_file>
```

### `scorm-tools diagram-memory`

Generá un diagrama Mermaid de memoria Stack y Heap (Bishop/Sebastian) para lecciones SCORM.

#### Argumentos
| Argumento | Tipo | Descripción |
| :--- | :--- | :--- |
| `trace_file` | `Path` | Archivo JSON con la traza de memoria (frames y heap). |

#### Opciones y Banderas
| Opción / Banderas | Tipo | Por Defecto | Descripción |
| :--- | :--- | :--- | :--- |
| `--output`, `-o` | `Optional[Path]` | `None` | Archivo de salida para el diagrama Mermaid. |
| `--json` | `bool` | `False` | Emite el resultado en formato JSON versionado. |

#### Ejemplo de Invocación
```bash
scorm-tools diagram-memory <trace_file>
```

### `scorm-tools from-idkfa`

Convertí una plantilla de tracing C de IDKFA a una lección interactiva SCORM autoevaluable.

#### Argumentos
| Argumento | Tipo | Descripción |
| :--- | :--- | :--- |
| `template` | `Path` | Plantilla C de ejercicio de tracing de IDKFA. |
| `target` | `Path` | Directorio destino del paquete SCORM. |

#### Opciones y Banderas
| Opción / Banderas | Tipo | Por Defecto | Descripción |
| :--- | :--- | :--- | :--- |
| `--build`, `-b` | `bool` | `False` | Compilar automáticamente a archivo .zip. |
| `--json` | `bool` | `False` | Emite el resultado en formato JSON versionado. |

#### Ejemplo de Invocación
```bash
scorm-tools from-idkfa <template> <target>
```

### `scorm-tools playground`

Generá un módulo SCORM interactivo con compilador C WebAssembly en el navegador.

#### Argumentos
| Argumento | Tipo | Descripción |
| :--- | :--- | :--- |
| `target` | `Path` | Directorio destino del módulo Playground Wasm. |

#### Opciones y Banderas
| Opción / Banderas | Tipo | Por Defecto | Descripción |
| :--- | :--- | :--- | :--- |
| `--title`, `-t` | `str` | `Playground C WebAssembly` | Título del módulo. |
| `--build`, `-b` | `bool` | `False` | Compilar automáticamente a archivo .zip. |
| `--json` | `bool` | `False` | Emite el resultado en formato JSON versionado. |

#### Ejemplo de Invocación
```bash
scorm-tools playground <target>
```

### `scorm-tools from-myst`

Convertí un sitio MyST en un curso SCORM: un SCO por página del índice de `myst.yml`, con las
etiquetas del ecosistema convertidas en diagramas y actividades.

#### Argumentos
| Argumento | Tipo | Descripción |
| :--- | :--- | :--- |
| `sitio` | `Path` | Directorio del sitio MyST (el que tiene `myst.yml`). |
| `target` | `Path` | Directorio destino del curso SCORM. |

#### Opciones y Banderas
| Opción / Banderas | Tipo | Por Defecto | Descripción |
| :--- | :--- | :--- | :--- |
| `--scorm-version` | `ScormVersion` | `2004-4ed` | Versión SCORM (1.2 o 2004). |
| `--title`, `-t` | `str` | título de `myst.yml` | Título del curso. |
| `--aprobacion` | `int` (0-100) | `70` | Nota para aprobar una página con cuestionarios de voight o idkfa. |
| `--banco-deckard` | `Path` (repetible) | — | Banco donde buscar los ejercicios que `{deckard}` nombra por id. |
| `--tema-dibu` | `str` | el de dibu (`ink`) | Theme de los diagramas: `ink`, `color`, `high-contrast`, `dark` o un archivo. |
| `--variantes-idkfa` | `int` | `1` | Variantes que idkfa sortea por plantilla (cada una es una pregunta). |
| `--build`, `-b` | `bool` | `False` | Compilar automáticamente a archivo .zip. |
| `--validate/--no-validate` | `bool` | `True` | Con `--build`, validar el paquete (XSD y reglas de Moodle). |
| `--a11y` | `bool` | `False` | Con `--build`, revisar también la accesibilidad (WCAG 2.1 AA). |
| `--force`, `-f` | `bool` | `False` | Reemplazar un destino con archivos; si lo generó from-myst, se vacía antes. |
| `--estricto` | `bool` | `False` | Terminar con código 1 si hubo avisos (para CI). |
| `--cache` | `Path` | `<sitio>/_build/scorm-tools` | Carpeta de la caché de idkfa y dibu. |
| `--sin-cache` | `bool` | `False` | No leer ni guardar la caché. |
| `--resortear` | `bool` | `False` | Sortear de nuevo las variantes de idkfa en lugar de reusar las de la caché. |
| `--un-sco/--un-sco-por-pagina` | `bool` | un SCO por página | Todo el sitio en un único SCO, con el índice al costado. |
| `--offline/--en-linea` | `bool` | en línea | Incluir MathJax y mermaid en el paquete para que funcione sin conexión. |
| `--json` | `bool` | `False` | Emite el resultado (páginas, actividades, diagramas, avisos, notas, validación) en JSON versionado. |

Lo que no se pasa por línea de comandos se toma de `myst-scorm.yml` (ver abajo) y, si tampoco
está ahí, del valor por omisión de la tabla.

#### Configuración del sitio: `myst-scorm.yml`
Junto a `myst.yml`, para no repetir las opciones en cada conversión y versionarlas con el sitio.
Va en un archivo aparte porque mystmd avisa «extra key ignored» por cualquier clave que no conoce
en `myst.yml`. Las rutas son relativas al sitio.

```yaml
version: 2004-4ed          # 1.2 | 2004-3ed | 2004-4ed
titulo: Programación I — Arreglos
aprobacion: 70
banco_deckard: [../banco]  # o un solo texto; se suma a los --banco-deckard
tema_dibu: color           # un preset o un archivo de theme
variantes_idkfa: 2
cache: scorm-cache         # p. ej. una carpeta versionada, para fijar los sorteos
un_sco: false              # true: todo el sitio en un único SCO
offline: false             # true: MathJax y mermaid dentro del paquete
```

Una opción desconocida se avisa (con «¿quisiste decir…?»); un valor inválido es un error.

#### Caché de idkfa y dibu
Las variantes de idkfa (por plantilla y cantidad) y los SVG de dibu (por bloque, theme y versión
de dibu) se guardan entre conversiones. Además de ahorrar tiempo, la caché mantiene las mismas
preguntas al republicar el curso: un sorteo nuevo cambiaría la respuesta correcta de lo que los
alumnos ya entregaron. Si la plantilla cambia, se sortea de nuevo; `--resortear` lo fuerza. La
carpeta por omisión está dentro de `_build`, que `myst clean` borra: para conservar los sorteos,
usá una carpeta versionada con `cache:` o `--cache`.

#### Avisos, notas y `--estricto`
Los avisos dicen archivo y línea (`temas/quiz.md:12: …`, la del bloque que lo origina; lo que viene
de otro archivo, como el enunciado de un ejercicio, apunta a la directiva). Un nombre mal escrito
trae sugerencia: `{voigth}` → «¿quisiste decir `{voight}`?», también para roles e ids de deckard.
Las notas son informativas (MathJax desde la CDN, uso de la caché) y no cuentan para `--estricto`.

#### Destino
`from-myst` deja la marca `.from-myst` en el destino (no entra en el .zip). Con `--force`, un
destino con la marca se vacía antes de escribir, para que no queden archivos de una conversión
anterior; uno sin la marca no se borra: se escribe encima y se avisa. El destino no puede ser el
sitio ni una carpeta que lo contenga.

#### Estructura del curso
- Cada entrada `file` del `toc` es un SCO; un `title` sin archivo es un grupo. Una página con
  `children` se vuelve un grupo cuyo primer hijo es la propia página (en SCORM un item con hijos
  no se lanza). Sin `toc` se toman los `.md` por carpeta, con `index.md`/`README.md` primero.
- El runtime común (`myst-scorm.js`, `myst-scorm.css`) es un recurso `asset` del que dependen
  todos los SCO; las imágenes y los SVG de dibu se listan en el recurso de la página que los usa.
- `mastery_score` va solo en las páginas con algo que calificar y sin umbral propio (`:aprobacion:`).
- Junto al curso queda `moodle_settings.json`, la configuración recomendada de la actividad de
  Moodle para este curso (no entra en el `.zip`): con cuestionarios, «Calificación promedio» de
  las páginas con nota y nota mínima para finalizar; sin ellos, «Objetos de aprendizaje», que
  cuenta las páginas completas. En ambos casos, intentos ilimitados sin forzar intentos nuevos
  (el progreso queda en el intento) y la estructura del curso al costado si hay más de un SCO.

#### Un solo SCO (`--un-sco`)
Para sitios chicos, o cuando la navegación de Moodle entre muchos SCO incomoda. El paquete tiene
un único SCO, `myst-curso.html`, con el índice del sitio al costado (✓ completa, ✗ desaprobada),
«Anterior» y «Siguiente», y cada página en un iframe; en pantallas angostas el índice se abre con
un botón. Las páginas son las mismas y se pueden abrir solas.

El contenedor hace de LMS para las páginas y le informa al real la suma: progreso por páginas
completas, completo cuando están todas, nota promedio de las páginas con cuestionarios (las no
entregadas cuentan 0) y aprobado cuando aprueban todas. Guarda el estado de cada página y la
última visitada, para retomar ahí. Con SCORM 1.2, `suspend_data` admite solo 4096 caracteres: en
un curso con muchas actividades conviene 2004 (se avisa en las notas).

#### MyST soportado
Encabezados con ancla, frontmatter (`title`, `subtitle`), `(etiqueta)=`, `[](#etiqueta)`,
`{ref}`, `{numref}`, `{doc}`, `{download}`, `{math}`, `{abbr}`, `{sub}`, `{sup}`, `{kbd}`,
matemática con `$`/`$$` (MathJax), diagramas `mermaid` (mermaid.js), tablas, notas al pie, listas de definiciones y de
tareas; directivas de admonición (`note`, `tip`, `warning`…, con `:class: dropdown`), `code`,
`code-block`, `literalinclude`, `include`, `figure`, `image`, `math`, `table`, `list-table`,
`iframe`, `dropdown`, `tab-set`/`tab-item`, `card`, `exercise`/`solution`, entre otras.
Lo que no tiene equivalente se informa como aviso.

Un `{mermaid}` (con `:caption:` opcional) se dibuja en el navegador; su código queda en un
desplegable «Código del diagrama», para quien no ve el dibujo y como respaldo si la librería no
carga.

#### Sin conexión (`--offline`)
Por omisión, MathJax y mermaid se cargan desde cdn.jsdelivr.net (con la versión fija): sin
conexión, las fórmulas se ven en LaTeX y los diagramas como código, y las notas lo dicen. Con
`--offline` (u `offline: true`) van dentro del paquete, en `vendor/`, solo si alguna página los
usa: MathJax 3.2.2 (`tex-svg.js`, con las fuentes dentro; ~2 MB) y mermaid 11.4.1 (la versión
UMD, que carga también desde `file://`; ~2,5 MB). Se bajan una vez a
`$XDG_CACHE_HOME/scorm-tools/vendor` (por omisión `~/.cache/...`) y se verifican por SHA-256.
En una máquina sin red, `SCORM_TOOLS_MATHJAX` y `SCORM_TOOLS_MERMAID` apuntan a un archivo
local; si no es la versión verificada, se incluye igual y se avisa en las notas.

MathJax sin conexión cubre TeX con AMS; un paquete que MathJax carga a pedido (por ejemplo, con
`\require`) no está en el paquete.

#### Etiquetas del ecosistema
````markdown
:::{dibu}
:caption: Pila después de apilar 3, 7 y 1.
:label: fig-pila
type: stack
values: [3, 7, 1]
:::

:::{voight} bancos/arreglos.gift
:titulo: Autoevaluación de arreglos
:peso: 2
:mezclar: opciones
:intentos: 3
:mostrar-correctas: al-agotar
:aprobacion: 60
:::

:::{idkfa} plantillas/forpy.c
:variantes: 2
:::

:::{deckard} contar-pares
:solucion: oculta
:::
````

- **dibu**: también los bloques ```` ```estructura ````, ```` ```statics ```` y ```` ```dibu ````
  (como el plugin dibu-myst). El argumento de `{dibu}` puede ser un `.yaml` relativo a la página.
  Una lista de bloques se dibuja como varias imágenes en la misma figura.
- **voight**: el código de los bancos (fullwidth, `·`, `↵`) se restaura en la página. Las
  preguntas que el cuestionario no sabe corregir (ensayo, emparejamiento, cloze) se informan.
- **Opciones de los cuestionarios** (`{voight}` e `{idkfa}`):

  | Opción | Valores | Efecto |
  | :--- | :--- | :--- |
  | `:peso:` | número (1) | Peso en el promedio de la página. |
  | `:mezclar:` | `opciones`, `preguntas`, `todo` | Reordena en cada carga; la corrección no cambia. |
  | `:intentos:` | entero (0: sin límite) | Entregas permitidas; después el formulario se cierra. |
  | `:mostrar-correctas:` | `si`, `al-agotar` | Muestra la respuesta correcta de lo que se erró: siempre o al gastar los intentos. |
  | `:aprobacion:` | 0 a 100 | Umbral propio: la página aprueba si cada cuestionario llega al suyo. |

  Una opción mal escrita en una directiva del ecosistema se avisa con sugerencia
  (`:intento:` → «¿quisiste decir `:intentos:`?»); un valor inválido se avisa y se ignora.
- **idkfa**: necesita `idkfa`, `voight` y `gcc`. Sin ellos se usa la plantilla tal cual; si su
  `/*correcta*/` es una expresión que resuelve el sorteo, la actividad registra la respuesta sin
  calificarla.
- **deckard**: carpeta del ejercicio, su `ejercicio.yaml` o su id (buscado en `--banco-deckard`).
  `enunciado.md` y `solucion.c` tienen prioridad sobre los campos del YAML. `protegida` cuenta
  como `oculta`: un paquete SCORM se descarga entero.

#### Seguimiento en el LMS
- Sin actividades: `completed` al abrir la página.
- Ejercicios de deckard: «Marcar como realizado» registra la completitud, nunca una nota.
- Cuestionarios: `cmi.score.raw`/`scaled` con el promedio ponderado (`:peso:`) de los
  evaluables y `passed`/`failed` contra `--aprobacion` (o contra el `:aprobacion:` de cada
  cuestionario), cuando todas las actividades están hechas.
- Lo entregado queda en `cmi.suspend_data` y se muestra al volver a la página.

#### Ejemplo de Invocación
```bash
scorm-tools from-myst ./apunte ./scorm-apunte --banco-deckard ../banco --build --a11y
scorm-tools from-myst ./apunte ./scorm-apunte --force --estricto   # en CI
scorm-tools from-myst ./apunte ./scorm-apunte --un-sco --force && scorm-tools preview ./scorm-apunte
```

---

## 4. Formatos de Salida e Integración con el Ecosistema

### Modo Interactivo / Terminal (Rich)
Por defecto, la herramienta renderiza paneles, árboles y tablas estilizadas para facilitar la lectura del estudiante y docente en terminales modernas con soporte ANSI.

### Modo Estructurado JSON (`--json`)
Para integración con pipelines de CI/CD, scripts de automatización u orquestadores externos, la opción `--json` emite un documento JSON estricto por la salida estándar (`stdout`), dirigiendo cualquier mensaje de logging a `stderr`:
```bash
scorm-tools doctor --json
```

### Integración con Dredd (`dredd-section`)
Cuando la herramienta genera reportes de evaluación para entregas de alumnos, produce una sección Markdown estandarizada conforme al contrato de integración de Dredd (v1.0.0):
```markdown
<!-- dredd-section: scorm-tools, tool=scorm-tools, version=0.1.0, status=ok -->
```
Este encabezado garantiza la agregación determinista de los hallazgos en la rúbrica docente.

### Integración con Ripley
`scorm-tools` está registrada en el catálogo de plugins satélites de Ripley (`SATELLITE_CATALOG`). Puede invocarse directamente a través del motor de evaluación de Ripley configurando el análisis en `ripley.toml`.

---

## 5. Diagnóstico y Códigos de Salida

### Códigos de Retorno (`exit code`)
| Código | Significado |
| :---: | :--- |
| `0` | Ejecución exitosa sin hallazgos críticos ni errores de sintaxis. |
| `1` | Hallazgos pedagógicos detectados, infracción de reglas o advertencias activas. |
| `2` | Error de sintaxis en argumentos CLI o archivo fuente no encontrado. |
| `>2` | Error no recuperable del sistema, fallo de memoria o excepción interna. |

### Diagnóstico del Entorno (`doctor`)
Ante comportamientos inesperados, verificá el estado operativo con:
```bash
scorm-tools doctor
```
Comprueba la presencia de las dependencias requeridas y la integridad de los componentes del paquete.