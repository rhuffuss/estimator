# Estimator

Servicio que convierte la transcripción de una reunión con un cliente en una **estimación de proyecto de software** generada por un LLM. Lo voy construyendo de forma incremental durante el **Máster AI Engineering de LIDR**. Cada ejercicio se entrega en su propia rama, que parte de la anterior.

| Sesión | Rama | Contenido |
|---|---|---|
| S2 | [`pre-session-02`](../../tree/pre-session-02) | Scaffolding FastAPI con arquitectura CAG + pipeline de validación |

> Rama actual: **`pre-session-02`**.

---

## Arquitectura: CAG (Cache Augmented Generation)

Todo el conocimiento de referencia (estimaciones de proyectos anteriores y tarifas por rol) cabe en la ventana de contexto. Por eso viaja **dentro de cada llamada** como contexto estático. No hay base de datos, ni retrieval, ni estado entre peticiones.

```mermaid
flowchart LR
    C[Cliente<br/>curl · Swagger] -->|POST /api/v1/estimate| R[routers/estimations.py<br/>valida con Pydantic]
    R --> S[services/llm_service.py<br/>monta el prompt CAG]
    X[context/examples.py<br/>estimaciones de referencia<br/>+ tarifas] --> S
    S -->|system: instrucciones + contexto<br/>user: transcripción| L[(OpenAI / Anthropic)]
    L --> S --> R -->|JSON| C
```

Cada llamada al LLM tiene dos mensajes:

| Rol | Contenido | ¿Cambia entre peticiones? |
|---|---|---|
| `system` | Rol y tarea → formato de salida → tarifas por rol → estimaciones de referencia → reglas | No: es estático y byte a byte idéntico |
| `user` | La transcripción, delimitada con `<transcription>…</transcription>`, seguida de un recordatorio de la tarea | Sí |

El orden del system prompt sigue las pautas de gestión de contexto: instrucciones al principio, datos de referencia en medio y reglas justo antes de la transcripción. Las reglas son lo que más atención necesita.

### Estructura

```text
estimator/
├── .github/workflows/ci.yml      # pipeline de validación automática
├── examples/transcripts/         # transcripciones de reunión de ejemplo (ficticias)
└── ai-service/                   # servicio IA (Python 3.11 · uv · FastAPI)
    ├── app/
    │   ├── main.py               # app FastAPI, /health, logging y lifecycle
    │   ├── config.py             # Settings (pydantic-settings) con validación al arrancar
    │   ├── routers/estimations.py  # transporte HTTP: valida, delega y mapea errores
    │   ├── services/llm_service.py # prompt CAG + llamada al proveedor
    │   ├── services/postprocessing.py # recalcula costes y totales en código
    │   ├── schemas/estimation.py   # contratos de request/response
    │   └── context/examples.py     # estimaciones de referencia y tarifas (datos estáticos)
    ├── scripts/smoke_test.sh     # smoke test contra un servidor arrancado
    ├── tests/unit/               # tests herméticos (CI): 100 % de cobertura
    ├── tests/live/               # tests end-to-end contra los LLM reales (opt-in)
    ├── .env.example
    └── pyproject.toml / uv.lock
```

---

## Puesta en marcha

Requisitos:
- Python 3.11+ y [uv](https://docs.astral.sh/uv/). uv descarga Python 3.11 si no lo tienes.
- Una API key de OpenAI o de Anthropic.
- [jq](https://jqlang.org/), solo para los ejemplos con transcripción y para `RUN_ESTIMATE=1`.

```bash
cd ai-service
uv sync
cp .env.example .env        # y rellena la API key del proveedor que uses
uv run uvicorn app.main:app --reload
```

- Swagger: http://localhost:8000/docs
- Health: http://localhost:8000/health

### Probar con la transcripción de ejemplo

`examples/transcripts/` contiene dos transcripciones ficticias:
- `reunion-taller-mecanico.txt`: reunión de descubrimiento completa.
- `reunion-landing-yoga.txt`: encargo breve.

```bash
jq -Rs '{transcription: .}' ../examples/transcripts/reunion-taller-mecanico.txt \
  | curl -s -X POST http://localhost:8000/api/v1/estimate \
      -H "Content-Type: application/json" -d @- \
  | jq -r '.estimation'
```

Petición mínima:

```bash
curl -s -X POST http://localhost:8000/api/v1/estimate \
  -H "Content-Type: application/json" \
  -d '{"transcription": "El cliente necesita una landing page con formulario de contacto, integración con su CRM y un blog con editor WYSIWYG. El diseño ya existe en Figma y quiere tenerlo en 4 semanas."}'
```

Respuesta:

```json
{
  "estimation": "## Estimación: Landing page con CRM y blog\n\n### Desglose de tareas\n...",
  "model": "gpt-4o-mini-2024-07-18",
  "provider": "openai",
  "usage": {"input_tokens": 2410, "output_tokens": 512, "total_tokens": 2922},
  "finish_reason": "stop",
  "latency_ms": 6840
}
```

| Código | Cuándo |
|---|---|
| `200` | Estimación generada |
| `422` | Petición inválida: falta `transcription`, tiene menos de 50 caracteres (tras quitar espacios) o más de 100.000 |
| `502` | El proveedor falla: error de API, autenticación o respuesta vacía |
| `504` | El proveedor no responde a tiempo: cada intento tiene un límite de `LLM_TIMEOUT_SECONDS` y hay 1 reintento |

---

## Configuración

Variables leídas de `ai-service/.env` o del entorno (`.env.example` las documenta):

| Variable | Descripción | Por defecto |
|---|---|---|
| `OPENAI_API_KEY` | API key de OpenAI | — (obligatoria si `LLM_PROVIDER=openai`) |
| `ANTHROPIC_API_KEY` | API key de Anthropic | — (obligatoria si `LLM_PROVIDER=anthropic`) |
| `LLM_PROVIDER` | `openai` o `anthropic` | `openai` |
| `LLM_MODEL` | Modelo. Si está vacío, se usa el del proveedor | `gpt-4o-mini` (OpenAI) · `claude-haiku-4-5` (Anthropic) |
| `APP_ENV` | `development`, `staging` o `production` | `development` |
| `LOG_LEVEL` | Nivel de logging | `DEBUG` |
| `LLM_MAX_OUTPUT_TOKENS` | Máximo de tokens de salida | `2000` |
| `LLM_TIMEOUT_SECONDS` | Timeout de cada intento de llamada al proveedor. El SDK reintenta una vez, así que la espera máxima es de ≈ 2× este valor | `60` |

La configuración se valida **al arrancar**. Si falta la key del proveedor elegido, el servicio no levanta, en lugar de fallar en la primera petición.

---

## Calidad del código y validación automática

### Herramientas

| Ámbito | Herramienta | Política |
|---|---|---|
| Validación de datos | **Pydantic v2** | Se valida en todas las fronteras. **Entrada HTTP**: `strict`, `extra="forbid"` y límites de longitud. **Salida HTTP**: modelos de respuesta y `ErrorResponse` documentado en OpenAPI. **Configuración**: `pydantic-settings`, que no arranca si falta la key o hay valores inválidos, y que rechaza claves desconocidas en `.env` para que una errata no pase desapercibida. **Datos del proveedor**: `LLMCompletion`; un dato inválido, como tokens negativos, se convierte en un 502 y nunca en un 500. **Datos de referencia**: dataclasses de Pydantic validadas al importar (`Role` es un `Literal` y las horas, `PositiveInt`). Los tests también leen las respuestas de la API con estos modelos. |
| Lint | **Ruff** con `select = ["ALL"]` | Están activas todas las reglas estables de Ruff; las de *preview* no. Hay 3 excepciones globales justificadas en `pyproject.toml`: conflicto con el formateador, cabeceras de copyright y mensajes en excepciones propias. La convención Google de pydocstyle desactiva las reglas de docstrings incompatibles con ella. En `tests/` se ignoran además la familia D (docstrings) y las reglas S101, PLR2004 y SLF001, y en todo el código hay un único `# noqa`, justificado. Es más estricto que las configuraciones curadas de proyectos de referencia como Home Assistant, Pydantic o FastAPI, que eligen subconjuntos. |
| Formato | **Ruff format** | Obligatorio en la CI. |
| Tipos | **Pyrefly** (Meta) con preset `strict` | Ningún `Any` implícito. Además son error: retornos sin anotar, `Any` explícito tanto al escribirlo como al usar valores de tipo `Any` (por ejemplo, JSON sin validar), APIs deprecadas y casts redundantes. **No se respeta ningún comentario de supresión** (`enabled-ignores = []`): `# type: ignore` y `# pyrefly: ignore` no tienen efecto. Todo el código, tests incluidos, está tipado al completo. |
| Tests | **pytest** | Orden aleatorio (`pytest-randomly`), los warnings son errores, `--strict-markers` y `--strict-config`. |
| Cobertura | **pytest-cov** | **100 % de líneas y ramas** obligatorio (`fail_under = 100`), sin marcadores de exclusión: `# pragma: no cover` no tiene efecto. |
| Propiedades | **Hypothesis** | El postprocesado se prueba con cientos de desgloses generados en cada ejecución (100 ejemplos por propiedad), con horas de hasta 99.999 y filas con ruido. Se comprueba que los totales siempre cuadran con la tabla de tarifas, que la función es idempotente, que ninguna entrada la hace fallar y que nunca dice que ha corregido algo que no ha cambiado. |
| Snapshots | **inline-snapshot** | Dos snapshots en `tests/unit/snapshots/`: el system prompt y la política de calidad (las secciones de Ruff, Pyrefly, coverage y pytest del `pyproject.toml`). Cualquier cambio aparece como un diff que hay que aprobar a propósito con `pytest --inline-snapshot=fix`. |

`test_quality_gates.py` hace que los tests también vigilen la calidad:
- Ejecuta Pyrefly sobre todo el proyecto.
- Comprueba que la política sigue rechazando 9 patrones prohibidos, entre ellos los comentarios `# type: ignore` y `# pyrefly: ignore`.
- Falla si alguien relaja la configuración de Ruff, Pyrefly, la cobertura o pytest sin actualizar el snapshot.

### Tests

```text
ai-service/tests/
├── unit/   # 111 tests herméticos: sin red, sin .env y sin LLM real (CI)
└── live/   # 10 tests end-to-end contra OpenAI y Anthropic reales (opt-in, cuestan dinero)
```

- **Estructura** (`test_structure.py`):
  - Existe el árbol de carpetas que pide el ejercicio.
  - `.env.example` documenta exactamente los campos de `Settings`: ni uno de más ni uno de menos, y sin secretos.
  - `.env` está ignorado por git.
  - Hay transcripciones de ejemplo y README.
- **Configuración** (`test_config.py`):
  - Carga desde el entorno.
  - Key obligatoria según el proveedor y modelo por defecto.
  - Rechazo de valores inválidos y de claves desconocidas en `.env`.
  - Los secretos no aparecen ni en `repr` ni en los errores.
- **Contexto CAG** (`test_context.py`):
  - Ejemplos con aritmética coherente, inyectados en el prompt y en orden.
  - Recordatorio de la tarea tras la transcripción.
  - Snapshot del prompt.
- **Servicio** (`test_llm_service.py`):
  - Mensajes system/user y despacho por proveedor.
  - Adaptadores de OpenAI y Anthropic, que se cierran después de cada petición, reciben la key y el timeout correctos y tienen reintentos acotados.
  - Tokens cacheados de Anthropic y uso de tokens ausente.
  - Datos inválidos del proveedor.
  - Cada error del SDK se mapea exactamente a 502 o 504.
  - Warning en las respuestas truncadas.
- **Postprocesado** (`test_postprocessing.py`):
  - Casos concretos: miles con punto, la coma siempre como separador decimal y valores absurdos.
  - Propiedades con Hypothesis.
- **API** (`test_api.py`):
  - `/health`, `/docs` y el contrato de `POST /api/v1/estimate`, con las respuestas validadas con Pydantic.
  - Los 502/504 están documentados en OpenAPI.
  - 422 sin llamar al LLM, también ante campos extra.
  - Un dato inválido del proveedor da 502 y no 500.
  - Ni el 502 ni el 504 filtran detalles internos.
  - Con `LOG_LEVEL=DEBUG`, los loggers del SDK y de HTTP no bajan de INFO.
- **Calidad** (`test_quality_gates.py`): Pyrefly en el proyecto, patrones prohibidos y snapshot de la política.
- **Live** (`tests/live/`), una vez por proveedor con key en `.env`:
  - Las transcripciones de ejemplo producen estimaciones coherentes, comprobadas con un validador independiente del postprocesado.
  - Una transcripción en inglés recibe respuesta en español, comprobado sobre el texto y no solo sobre los títulos.
  - Una prompt injection se ignora.
  - Una conversación que no es de software se rechaza.

### Pipeline (CI)

La CI de GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) se ejecuta en cada push y cada pull request:

1. `uv sync --locked`: las dependencias coinciden exactamente con `uv.lock`.
2. `ruff check` (todas las reglas) y `ruff format --check`.
3. `pyrefly check`: tipado estricto. Los errores aparecen como anotaciones en el PR.
4. `pytest`: tests unitarios con un 100 % de cobertura de ramas.
5. **Smoke test**: arranca el servidor real con uvicorn y comprueba `/health`, `/docs` y que `/openapi.json` documenta el endpoint.

La CI **nunca llama a un LLM real**: no hay coste ni secretos en el pipeline. En local, con tu `.env`:

```bash
cd ai-service
uv run ruff check . && uv run ruff format --check .   # lint y formato
uv run pyrefly check                                   # tipos
uv run pytest                                          # tests unitarios + cobertura
uv run pytest tests/unit/test_api.py --no-cov         # un subconjunto (sin el umbral del 100 %)
uv run pytest -m live --no-cov                         # end-to-end con los LLM reales
uv run uvicorn app.main:app &                          # servidor con tu .env…
RUN_ESTIMATE=1 ./scripts/smoke_test.sh                 # …y smoke test con estimación real
```

---

## Decisiones de diseño

- **Capas separadas:**
  - `routers` gestiona solo HTTP: valida, delega y traduce errores.
  - `services` contiene la lógica: prompt y llamada al LLM.
  - `schemas` define los contratos.
  - `context` guarda los datos de referencia.

  La capa `context` es el punto de sustitución para pasar de CAG a RAG: el servicio no sabe de dónde vienen los ejemplos.
- **Clientes asíncronos** (`AsyncOpenAI` y `AsyncAnthropic`). Una llamada al LLM tarda segundos; con clientes síncronos dentro de un endpoint `async` se bloquearía el event loop y el servicio no atendería otras peticiones mientras tanto. El cliente se crea en cada petición y se cierra con `async with`. Un cliente asíncrono queda ligado al event loop que lo creó, y uno cacheado que se reutilice desde otro loop falla con «Event loop is closed». Lo detectaron los tests live.
- **Dos proveedores** seleccionables con `LLM_PROVIDER`. Cada adaptador traduce la respuesta del SDK a un `LLMCompletion` común: texto, modelo, tokens y `finish_reason`.
- **Ejemplos como datos estructurados.** Las estimaciones de referencia se definen como tareas (horas y rol) y el Markdown se genera a partir de ellas. Así costes y totales siempre cuadran: el modelo aprende imitando los ejemplos, y un ejemplo con sumas incorrectas enseñaría a sumar mal. Los ejemplos están en el **mismo formato Markdown** que se pide como salida.
- **Prompt estático = prefijo cacheable.** El system prompt es idéntico en cada petición. OpenAI cachea automáticamente los prefijos largos repetidos. En Anthropic se marca con `cache_control`, que solo tiene efecto cuando el prompt supera el mínimo cacheable del modelo; por debajo de ese mínimo se ignora sin coste.
- **El modelo decide y el código calcula.** En las pruebas reales, gpt-4o-mini y claude-haiku-4-5 calculaban bien el coste de cada fila pero se equivocaban a menudo al sumar los totales (por ejemplo, «324 h» cuando las filas sumaban 264 h). `services/postprocessing.py` recalcula de forma determinista el coste de cada fila (horas × tarifa) y los totales, y los reescribe en el Markdown. Si la tabla no se puede interpretar con seguridad (un rol desconocido, horas ilegibles), devuelve el texto intacto. El log indica `totals_corrected=True/False`.
- **La transcripción se trata como dato.** Va delimitada y el prompt indica ignorar las instrucciones que contenga. Además, después de la transcripción se repite la tarea (defensa «sándwich»). Sin ese recordatorio, gpt-4o-mini rechazaba estimar una transcripción con una instrucción inyectada; con él, ignora la inyección y estima el proyecto real.
- **Salida siempre en español.** Los títulos del formato están en español y los modelos ignoraban la regla «responde en el idioma de la transcripción», así que la salida es en español en todos los casos.
- **Errores:** `502` o `504` con un mensaje genérico. En los logs se registran el tipo de error, el status y el `request_id` del proveedor, nunca en la respuesta.
- **Logs sin datos sensibles:** se registran proveedor, modelo, tokens, latencia, `finish_reason` y longitud de la transcripción, nunca su contenido. Los logs de los SDK HTTP se mantienen como mínimo en INFO para no volcar prompts. Las keys son `SecretStr` y no aparecen en `repr` ni en errores.

## Latencia, coste, calidad y seguridad

- **Latencia:** una llamada al LLM por petición, con un único reintento automático ante timeouts, 429 o 5xx. La respuesta incluye `latency_ms` y el timeout es configurable.
- **Coste:** modelos económicos por defecto. La respuesta incluye `usage` (tokens) y la salida está acotada con `LLM_MAX_OUTPUT_TOKENS`. La transcripción tiene un máximo de 100.000 caracteres (~25k tokens).
- **Calidad:**
  - Few-shot con ejemplos coherentes, formato de salida explícito y aritmética recalculada en código.
  - `finish_reason` permite detectar respuestas truncadas, que además se registran como warning.
  - Todavía no hay evaluación automática de la calidad de las estimaciones.
- **Seguridad:**
  - Keys fuera del código y del repositorio, validación de entrada y mitigación básica de prompt injection.
  - Los datos de ejemplo son ficticios.

## Limitaciones

- La salida es Markdown libre. Las sumas se corrigen en código, pero si el modelo se sale del formato de tabla la respuesta se devuelve tal cual, sin validar.
- No hay streaming, caché de respuestas, reintentos con fallback entre proveedores, autenticación ni rate limiting.
- El contexto es fijo: siempre se inyectan las mismas estimaciones, sean o no parecidas al proyecto.
- No hay persistencia ni histórico de estimaciones.
