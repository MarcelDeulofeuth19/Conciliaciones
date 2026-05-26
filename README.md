# Conciliaciones

> Plataforma interna de **conciliación financiera** entre proveedores corresponsales y los sistemas de cuentas por cobrar. Reemplaza el flujo manual basado en macros VBA por una aplicación web auditable, idempotente y observable.

---

## Índice

1. [Visión General](#1-visión-general)
2. [Arquitectura](#2-arquitectura)
3. [Stack Tecnológico](#3-stack-tecnológico)
4. [Modelo de Dominio](#4-modelo-de-dominio)
5. [Capas y Responsabilidades](#5-capas-y-responsabilidades)
6. [Flujo de una Conciliación](#6-flujo-de-una-conciliación)
7. [Estrategia de Caché](#7-estrategia-de-caché)
8. [Convenciones Críticas](#8-convenciones-críticas)
9. [Modelo de Seguridad](#9-modelo-de-seguridad)
10. [API REST](#10-api-rest)
11. [Migraciones y Esquema](#11-migraciones-y-esquema)
12. [Configuración](#12-configuración)
13. [Desarrollo Local](#13-desarrollo-local)
14. [CI/CD y Despliegue](#14-cicd-y-despliegue)
15. [Operación](#15-operación)
16. [Testing](#16-testing)
17. [Decisiones de Diseño](#17-decisiones-de-diseño)
18. [Roadmap / Deuda Técnica](#18-roadmap--deuda-técnica)

---

## 1. Visión General

### Problema
La conciliación diaria entre los archivos de **corresponsales** (terceros que recaudan pagos) y las **bases internas** de cuentas por cobrar era un proceso manual: macro Excel + intervención humana, sin auditoría, sin reintentos, sin historial. Cualquier discrepancia se descubría tarde y sin trazabilidad.

### Solución
Una aplicación web que:

- Ingiere los 3 archivos de corresponsales (PSE, EFECTY, 92380).
- Consulta en paralelo las bases internas (3 orígenes distintos).
- Ejecuta el motor de cruce (puerto fiel del macro VBA, con tests de paridad).
- Persiste el resultado, items no conciliados, KPIs y warnings en una base local.
- Genera el reporte en Excel con el mismo formato esperado por el negocio.
- Notifica por correo y deja audit log de cada acción.

### Valor

| Antes (VBA) | Ahora |
| --- | --- |
| 30–45 min de ejecución manual | < 60 s en frío, ~ 0 s con caché |
| Sin historial ni rollback | Persistencia transaccional con audit |
| Sin permisos | RBAC + IDOR guards |
| Reportes individuales no comparables | KPIs históricos consultables |

---

## 2. Arquitectura

### Vista de despliegue (alto nivel)

```mermaid
flowchart LR
    U[Usuario] -->|HTTPS| EDGE[Reverse Proxy / TLS]
    EDGE --> FE[Frontend Next.js standalone]
    EDGE --> BE[Backend FastAPI]
    BE --> PG[(Postgres local<br/>app + audit + cache)]
    BE -.read-only.-> MX[(Origen externo A<br/>MySQL)]
    BE -.read-only.-> PX[(Origen externo B<br/>Postgres)]
    BE -. SMTP .-> SMTP{{Notificación correo}}

    classDef external stroke-dasharray: 5 5;
    class MX,PX,SMTP external
```

- **Frontend** y **Backend** corren como contenedores stateless detrás de un *reverse proxy*.
- **Postgres local** es la única fuente de verdad transaccional.
- Los **orígenes externos** se consultan en *read-only* mediante `pool_pre_ping` y se cachean localmente.
- El **SMTP** es best-effort: una falla allí jamás aborta un run.

### Vista de componentes (backend)

```mermaid
flowchart TB
    subgraph Presentation
        R1[Router /api/v1/payments]
        R2[Router /api/v1/auth]
        R3[Router /api/v1/admin]
        MW[Audit Middleware]
    end

    subgraph Application
        UC1[RunPaymentReconciliationUseCase]
        UC2[AuditService]
    end

    subgraph Infrastructure
        REPO[Repositories<br/>SQLAlchemy]
        EXT[External DB adapters]
        CI[cache_internal]
        EXC[excel_writer / loader]
        SMTP[smtp_notifier]
        SCH[APScheduler]
        SH[security_helpers]
    end

    subgraph Domain
        ENT[Entities + Value Objects]
        INT[Interfaces / Ports]
    end

    R1 --> UC1
    UC1 --> EXT
    UC1 --> CI
    UC1 --> EXC
    UC1 --> REPO
    UC1 --> SMTP
    SCH --> CI
    MW --> UC2
    R1 -.calls.-> SH
    UC1 -.uses.-> ENT
    REPO -.implements.-> INT
```

### Vista de procesos (runtime)

- **uvicorn** servidor ASGI del backend.
- **APScheduler** embebido: jobs cron en `America/Bogota` (refresh de caché de internas a las 05:00, limpieza de uploads cada hora, dispatcher de conciliaciones programadas).
- **Background tasks** de FastAPI para ejecutar el motor sin bloquear la respuesta HTTP.

---

## 3. Stack Tecnológico

| Capa | Tecnología | Notas |
| --- | --- | --- |
| Frontend | Next.js 15 (App Router) | TypeScript estricto, server components + client hydration |
| UI | Tailwind CSS | Sin librería de componentes; design system propio mínimo |
| Backend | FastAPI + Python 3.11 | Pydantic v2, ASGI con uvicorn |
| ORM | SQLAlchemy 2.x | Sesiones por request, repositorios por agregado |
| Migrations | Alembic | Esquema versionado lineal |
| DB principal | PostgreSQL 15 | `NUMERIC` para dinero, no `float` |
| Orígenes ext. | MySQL + Postgres | Sólo lectura, vía SQLAlchemy `create_engine` |
| Scheduler | APScheduler | `CronTrigger` con TZ explícito |
| Excel I/O | openpyxl + pandas | Streaming para uploads, batch para writes |
| Auth | JWT (`HS256`) | Catálogo de permisos en código, RBAC |
| Audit | Tabla `audit_logs` | Middleware + llamadas explícitas |
| Containerización | Docker + Compose | Multi-stage en frontend (standalone) |
| CI/CD | Gitea Actions | Pipeline declarativo por entorno |

---

## 4. Modelo de Dominio

```mermaid
classDiagram
    class Run {
        +int id
        +datetime fecha_inicio
        +datetime fecha_fin  // EXCLUSIVO
        +str status  // QUEUED/RUNNING/OK/ERROR
        +str input_hash
        +int? served_from_cache_of
        +datetime started_at
        +datetime? finished_at
        +KPIs kpis_json
        +bytes? excel_bytes
        +str? warnings_json
    }
    class Item {
        +int id
        +int run_id  // CASCADE
        +str origen
        +str estado  // Multiples / No concilia
        +Decimal valor
        +str? cus
        +str? cedula
        +str? diagnostico
        +str? accion
    }
    class KPIs {
        +list~Proveedor~ proveedores
        +list~Interna~ internas
        +list~NoConciliado~ no_conciliados
        +Decimal diferencia_internas_vs_corresponsales
    }
    class User {
        +int id
        +str email
        +str hashed_password
        +Role role
        +bool active
    }
    class Role {
        +int id
        +str name
        +list~Permission~ permissions
    }
    class AuditLog {
        +int id
        +str action
        +str? resource
        +str? resource_id
        +bool success
        +datetime created_at
    }
    Run "1" --> "0..*" Item
    Run "1" --> "1" KPIs : kpis_json
    User "1" --> "1" Role
    Role "*" --> "*" Permission
    User "1" --> "0..*" Run : creates
    User "1" --> "0..*" AuditLog : produces
```

### Conceptos clave

- **Corresponsal**: proveedor externo que recauda pagos (PSE, EFECTY, 92380). Aporta un archivo Excel por ejecución.
- **Interna**: base interna de cuentas por cobrar. Hay tres orígenes funcionales, cada uno con su esquema.
- **Run**: una ejecución del motor sobre un periodo concreto + 3 archivos concretos. Inmutable una vez `OK`/`ERROR`.
- **Item**: pago no conciliado o ambiguo, persistido para drill-down posterior.
- **KPIs**: agregados por proveedor y globales (cifras, valores, %).

---

## 5. Capas y Responsabilidades

Arquitectura limpia (puertos y adaptadores) con dependencias estrictas hacia adentro:

```
backend/src/
├── domain/              # Núcleo: entidades, value objects, interfaces (ports)
│   ├── auth/
│   ├── payment_reconciliation/
│   └── entities.py
├── application/         # Use cases: orquestación, sin I/O directo
│   ├── audit_service.py
│   ├── auth/
│   └── payment_reconciliation/
│       ├── engine.py       # Motor de cruce (port fiel del VBA)
│       └── use_cases.py    # Orquesta ingesta → motor → persist → notify
├── infrastructure/      # Adaptadores: DB, archivos, red, SMTP
│   ├── auth/                   # JWT, deps, audit middleware, RBAC catalog
│   ├── payment_reconciliation/ # excel_loader, excel_writer, repos, external_db
│   ├── database.py             # Engine + settings (pydantic-settings)
│   ├── scheduler.py            # APScheduler bootstrap
│   ├── security_helpers.py     # sanitize_filename, safe_path_under, ...
│   └── parsers.py
└── presentation/        # FastAPI routers + DTOs
    ├── api.py                  # Router raíz
    ├── auth/
    └── payment_reconciliation/
```

### Reglas

- `domain/` **no importa nada** de `infrastructure/` ni de FastAPI.
- `application/` recibe sus dependencias por inyección (constructor).
- `infrastructure/` implementa las interfaces declaradas en `domain/`.
- `presentation/` arma el grafo: instancia repos, los pasa a use cases, expone endpoints.

---

## 6. Flujo de una Conciliación

```mermaid
sequenceDiagram
    participant U as Usuario
    participant API as Backend (POST /payments/run)
    participant UC as RunPaymentReconciliationUseCase
    participant ICACHE as Cache Internas
    participant EXT as Orígenes Externos
    participant DB as Postgres local
    participant SMTP as SMTP

    U->>API: 3 archivos + fecha_inicio + fecha_fin + force
    API->>API: Sanitizar uploads (streaming + cap)
    API->>API: Normalizar periodo (user input > derive)
    API->>API: Calcular input_hash determinístico
    alt periodo incluye HOY (Bogotá)
        Note over API: force = true automático
    end

    API->>DB: ¿Run OK con mismo hash?
    alt cache hit
        API->>DB: Crear run virtual served_from_cache_of=N
        API-->>U: 200 from_cache=true
    else cache miss
        API->>DB: ¿Run en QUEUED/RUNNING con mismo hash?
        alt inflight hit
            API-->>U: 200 deduplicated=true
        else
            API->>DB: Crear run QUEUED
            API-->>U: 202 QUEUED (background task)
            API->>UC: execute(...)
            alt periodo incluye HOY
                UC->>EXT: fetch en vivo (PHONE+TW1, TW2)
            else
                UC->>ICACHE: read snapshot
                alt cache vacía
                    UC->>EXT: fallback live
                end
            end
            UC->>UC: Motor de cruce
            UC->>DB: Persist run + items + KPIs + Excel
            UC-->>SMTP: best-effort notify
        end
    end
```

### Etapas del motor (`engine.py`)

1. Normalización de columnas (rename y type coercion por origen).
2. Limpieza de identificadores: CUS, cédula, contrato (strip + leading zeros).
3. Indexación por claves de cruce (CUS, cédula+valor, fecha+valor, etc.).
4. Cruce probabilístico con prioridades (CUS > documento+valor > heurísticas).
5. Clasificación: `Conciliado`, `Múltiples` (ambiguo), `No concilia`.
6. Cálculo de KPIs por proveedor.
7. Composición del workbook (hojas por proveedor + resumen).

---

## 7. Estrategia de Caché

El sistema tiene **tres capas** explícitas. Conocerlas evita confusión operativa.

| Capa | Qué cachea | Granularidad | Invalidación |
| --- | --- | --- | --- |
| **Run cache** | Resultado completo de un run (KPIs + items + Excel) | `input_hash` (fechas + sha256 de cada archivo) | Mismo hash + `force=true` |
| **Internas cache** | Filas de PHONE / TWIST 1 / TW 2 dentro de una ventana | Diaria, refresh a las 05:00 Bogotá | Refresh idempotente, retention 90d |
| **Inflight dedup** | Runs en `QUEUED`/`RUNNING` con mismo hash | Por hash | Termina cuando el run termina |

### Bypass automático

Si la `fecha_fin` del periodo solicitado contiene **el día de hoy** (`America/Bogota`):

- `force = true` (no se devuelve cache de runs).
- `force_live_internas = true` (no se lee la snapshot de las 05:00, se va directo a los orígenes externos).

Justificación: los pagos del día siguen entrando; un snapshot de 05:00 está stale para un periodo que llega hasta hoy.

### input_hash

```
SHA256(
  fecha_inicio.isoformat() + "|" +
  fecha_fin.isoformat() + "|" +
  sha256(pse_file) + "|" +
  sha256(efecty_file) + "|" +
  sha256(92380_file)
)
```

Si vienen Excels internos opcionales, se concatenan en el orden fijo. Determinístico y reproducible.

---

## 8. Convenciones Críticas

### Periodo: `fecha_fin` es EXCLUSIVO
- Almacenado como `00:00:00` del día siguiente al último día inclusivo.
- Las queries SQL usan `< :fecha_fin` para incluir todo el último día sin condiciones de borde.
- **Display**: el frontend resta 1 día antes de renderizar para mostrar el rango inclusivo al usuario.
- **Check de "incluye hoy"**: `ff.date() > today_local` (estricto, no `>=`).

### Periodo: lo digita el usuario
- `fecha_inicio` y `fecha_fin` del wizard tienen **prioridad absoluta**.
- `derive_period()` (min/max de los archivos) sólo se usa si el cliente no envía fechas.

### Timezone
- **Negocio**: `America/Bogota` (cron jobs, "incluye hoy", parsing humano).
- **Técnico**: UTC (`datetime.utcnow()` en columnas `started_at` / `created_at`).

### UUIDs y Excel
- Los orígenes externos devuelven columnas `UUID` que openpyxl no sabe serializar.
- `_stringify_uuids_inplace()` normaliza a `str` antes de pasar al motor.

### Dinero
- Migración `money_to_numeric` reemplazó todos los `Float` por `Numeric(precision, scale)`.
- No se permiten cálculos con `float` para valores monetarios.

---

## 9. Modelo de Seguridad

### Autenticación
- JWT firmado con `HS256`.
- `Authorization: Bearer <token>` en cada request privado.
- Token contiene `sub` (user id), `email`, `role` y `exp`.

### Autorización (RBAC)
Roles declarados:

| Rol | Capacidades |
| --- | --- |
| Admin | Todo, incluyendo gestión de usuarios y configuración |
| Analista | Ejecutar y consultar conciliaciones propias |
| Auditor | Lectura global (ve runs ajenos), no ejecuta |
| Viewer | Lectura limitada de su perfil |

Cada endpoint declara su permiso requerido:

```python
@router.post("/payments/run")
def run_reconciliation(
    user: UserDBModel = Depends(require_permission("payments:execute")),
):
    ...
```

El catálogo de permisos vive en `infrastructure/auth/permissions_catalog.py` (single source of truth).

### IDOR Guards
Los endpoints de runs filtran por dueño cuando el rol no es Admin/Auditor:

```python
def _user_can_view_run(run, actor):
    role = actor.role.name if actor.role else ""
    if role in ("Admin", "Auditor"):
        return True
    return run.user_id == actor.id
```

Aplica en list, detail, items y download.

### Hardening de uploads
- `sanitize_filename`: elimina path traversal, normaliza Unicode, recorta longitudes.
- `safe_path_under`: asegura que el path resultante quede dentro del directorio permitido (defensa en profundidad contra `..` en filenames procesados).
- `stream_upload_to_disk`: escritura en streaming con cap de bytes; cualquier exceso aborta el upload y limpia el archivo parcial.
- Whitelist de extensiones (`.xlsx`, `.xls`).

### Audit
- Middleware (`audit_middleware.py`) registra automáticamente cada request privado con: usuario, IP, método, path, status, user-agent, payload reducido.
- Eventos de dominio adicionales (run started, run ok, run error, cache hit, excel downloaded, notify sent) se loggean explícitamente con `severity` y `event_type`.

---

## 10. API REST

Todos los endpoints están bajo `/api/v1/`. Documentación interactiva en `/docs` (gated por entorno).

### Conciliación de Pagos

| Método | Path | Permiso | Notas |
| --- | --- | --- | --- |
| POST | `/payments/run` | `payments:execute` | Multipart: 3 archivos obligatorios + 3 opcionales (modo Excel internas) + fechas + `force` |
| GET | `/payments/runs` | `payments:view` | Paginado; IDOR-filtered |
| GET | `/payments/runs/{id}` | `payments:view` | Detalle con KPIs |
| GET | `/payments/runs/{id}/items` | `payments:view` | Drill-down filtrable por estado/origen |
| GET | `/payments/runs/{id}/excel` | `payments:download` | Descarga binaria |
| POST | `/payments/runs/{id}/notify` | `payments:notify` | Reenvío manual del correo |
| GET | `/payments/runs/lookup` | `payments:view` | Buscar runs OK que cubren un periodo |
| POST | `/payments/cache/refresh` | `payments:execute` | Backfill manual del cache de internas |
| GET | `/payments/cache/status` | `payments:view` | Estado del cache: rango cubierto, último refresh |

### Auth / Admin
| Método | Path | Notas |
| --- | --- | --- |
| POST | `/auth/login` | Email + password → JWT |
| GET | `/auth/me` | Perfil del usuario actual |
| GET | `/admin/users` | Lista de usuarios (Admin) |
| ... | `/admin/*` | CRUD de usuarios, roles y reglas programadas |

### Health
- `GET /health` → `200 OK` (liveness + dependencia básica de DB)

---

## 11. Migraciones y Esquema

Alembic con histórico lineal:

| Revisión | Propósito |
| --- | --- |
| `78ab8ec…_initial_schema` | Base inicial heredada del proyecto previo |
| `a1b2c3d…_add_auth_tables` | Users, Roles, Permissions, AuditLogs |
| `b2c3d4e…_add_payment_reconciliation` | Runs e Items |
| `c3d4e5f…_add_payments_cache_and_audit` | `input_hash`, `served_from_cache_of`, eventos de audit |
| `d4e5f6a…_add_warnings_to_runs` | Columna `warnings_json` para warnings no fatales |
| `e1f2g3h…_money_to_numeric` | Migración de columnas monetarias a `NUMERIC` |
| `f5a6b7c…_add_cached_internal_payments` | Tabla de caché local + log de refreshes |

Comandos comunes (dentro del contenedor backend):

```bash
alembic upgrade head
alembic revision -m "describe change"
alembic downgrade -1
```

---

## 12. Configuración

Variables de entorno cargadas vía `pydantic-settings`. Categorías:

| Grupo | Variables (no exhaustivo) |
| --- | --- |
| App | `APP_ENV`, `TZ`, `LOG_LEVEL`, `SECRET_KEY` |
| DB local | `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` |
| Origen externo A | `MYSQL_*_HOST/PORT/DB/USER/PASSWORD` |
| Origen externo B | `POSTGRES_PDS_*` |
| Uploads | `UPLOAD_DIR`, `MAX_UPLOAD_SIZE` |
| Auth | `JWT_ALGORITHM`, `JWT_EXPIRE_MINUTES`, `ADMIN_INITIAL_PASSWORD` |
| SMTP | `SMTP_HOST/PORT/USER/PASSWORD/FROM/TLS` |
| Frontend | `NEXT_PUBLIC_API_URL` (build-time) |

`.env` queda fuera de git (`.gitignore`). Para nuevos entornos, partir de `.env.example` (debe mantenerse actualizado).

---

## 13. Desarrollo Local

### Requisitos
- Docker + Compose v2
- Acceso de red a los orígenes externos *o* archivos Excel de prueba (modo VBA)

### Setup
```bash
cp .env.example .env       # rellenar variables
docker compose up -d       # incluye override de dev (bind-mount + --reload)
docker compose logs -f backend
```

El override `docker-compose.override.yml` activa:
- Bind-mount `./backend → /app` para hot reload.
- `uvicorn --reload`.

El frontend NO tiene hot reload en el contenedor (build standalone). Para iterar UI:

```bash
cd frontend
npm install
npm run dev    # http://localhost:3000 contra backend en :8005
```

### Migraciones en dev
```bash
docker compose exec backend alembic upgrade head
```

### Reset de DB (destructivo)
```bash
docker compose down -v   # elimina volumen postgres_data
docker compose up -d
```

---

## 14. CI/CD y Despliegue

Pipeline Gitea Actions con dos entornos:

- **`deploy-pre.yml`**: pre-producción (rama `master` post-PR aprobado, o tags `pre/*`).
- **`deploy-prod.yml`**: producción (push a `master` tras validación pre).

Cada workflow:

1. Pull del código en el runner del entorno.
2. `docker compose -f docker-compose.yml -f .gitea/docker-compose.deploy.yml build`.
3. `docker compose -f ... up -d` con restart policy `always`.
4. Health checks de los contenedores.

El override `.gitea/docker-compose.deploy.yml` **neutraliza** el override de desarrollo:
- `volumes: []` (sin bind-mount).
- `command` sin `--reload`.

> **Nota operativa**: cualquier `docker compose up` manual en un entorno gestionado por CI debe usar `-f` explícito para evitar que se aplique accidentalmente el override de dev.

---

## 15. Operación

### Salud
- `GET /health` para liveness.
- `docker compose ps` para estado de contenedores.

### Logs
```bash
docker compose logs -f backend
docker compose logs -f frontend
docker compose logs --since 1h --tail 500 backend | grep -i error
```

### Caché de internas
- Refresh automático: cron `0 5 * * *` `America/Bogota`.
- Refresh manual (backfill):
  ```http
  POST /api/v1/payments/cache/refresh?desde=2026-05-01T00:00:00&hasta=2026-05-10T00:00:00
  ```
- Status:
  ```http
  GET /api/v1/payments/cache/status
  ```

### Limpieza de uploads
- Job APScheduler cada hora; corte 24h. Configurable en `scheduler.py`.

### Re-ejecutar un periodo "sucio"
1. Identificar el run problemático: `GET /payments/runs/{id}`.
2. Si está `ERROR`, revisar `error_message` y `warnings_json`.
3. Re-ejecutar desde el wizard con **Forzar re-ejecución** activado.

### Postgres local
- `pg_dump` recomendado antes de cualquier migración con riesgo.
- Backups fuera del alcance de este README (gestión a nivel de plataforma).

---

## 16. Testing

```
backend/tests/
├── payment_reconciliation/
│   ├── test_period_derivation.py   # casos límite de derive_period
│   ├── test_engine_parity.py       # comparación output del motor vs VBA legacy
│   └── ...
└── auth/
    └── ...
```

- **Parity tests**: fixture con archivos representativos + output esperado del macro VBA. Cualquier cambio en el motor debe pasar paridad.
- **Period tests**: bordes (un solo día, periodo vacío, formatos mixtos, DDMMYYYY entero).
- **No integration tests contra orígenes externos** (no se quiere acoplar el repo a credenciales). Usar Excels en modo VBA.

Correr suite:
```bash
docker compose exec backend pytest -q
```

---

## 17. Decisiones de Diseño

### ADR-001: Almacenar `fecha_fin` como exclusivo
**Decisión**: el storage de `fecha_fin` es `(último_día_inclusivo + 1 día) 00:00`.
**Por qué**: las queries SQL usan `< :fecha_fin`, evitando condiciones de borde (last microsecond del día) sin perder precisión. El display lo compensa restando 1 día al renderizar.
**Trade-off**: cualquier consumidor nuevo debe ser consciente del convenio o el dato visible se desfasa 1 día.

### ADR-002: Caché de runs por hash de input
**Decisión**: `SHA-256(fechas + bytes de archivos)`. Mismo input → mismo output.
**Por qué**: las conciliaciones son determinísticas dada una snapshot de datos. Re-ejecutar un input idéntico es desperdicio.
**Trade-off**: el cache puede mostrar un resultado stale si las internas cambiaron entre el run original y el lookup. Por eso existe el bypass automático para periodos que tocan hoy.

### ADR-003: Bypass forzado cuando el periodo incluye hoy
**Decisión**: si `fecha_fin.date() > hoy_Bogotá` (estricto, recordar el convenio exclusivo) → `force=true` + `force_live_internas=true`.
**Por qué**: el snapshot del cache de internas es de 05:00. Un usuario corriendo a las 16:00 con periodo que llega hasta hoy obtendría datos parciales.
**Trade-off**: penalizamos latencia en runs del día actual a cambio de exactitud.

### ADR-004: El usuario digita el periodo (no derivamos)
**Decisión**: `fecha_inicio` y `fecha_fin` del wizard prevalecen siempre. `derive_period` queda como fallback.
**Por qué**: el archivo puede tener pagos de un día puntual, pero el usuario puede querer cuadrar contra una ventana específica diferente. La UI prometía respetar el rango; el backend debía hacerlo.

### ADR-005: Persistencia binaria del Excel
**Decisión**: `excel_bytes` se almacena dentro del run en Postgres.
**Por qué**: garantiza reproducibilidad (lo descargado es exactamente lo generado), no requiere objeto storage adicional, soporta TTL por retention de runs.
**Trade-off**: tamaño de la DB crece con cada run (típicamente 100-500 KB). Aceptable con retention.

### ADR-006: Audit middleware + eventos de dominio
**Decisión**: middleware loggea todos los requests; los use cases loggean eventos de negocio relevantes con `severity` y `event_type`.
**Por qué**: el middleware da observabilidad completa (forense/compliance); los eventos de dominio dan analytics de negocio sin tener que parsear paths.

### ADR-007: Caché local de internas en lugar de joins remotos en cada run
**Decisión**: job diario a las 05:00 trae las últimas 7 days a Postgres local; upsert idempotente.
**Por qué**: latencia y carga sobre los orígenes externos. Permite operar incluso con orígenes momentáneamente caídos.
**Trade-off**: agrega un componente que puede silenciosamente quedar atrás. Mitigación: `GET /payments/cache/status` + warnings explícitos en los runs.

---

## 18. Roadmap / Deuda Técnica

| Prioridad | Item | Notas |
| --- | --- | --- |
| Alta | Forzar `-f` explícito en startup manual de prod | El override de dev se aplica si se hace `docker compose up` plano |
| Alta | Métricas Prometheus + alertas básicas | Latencia de runs, % de cache hit, edad del cache de internas |
| Media | Re-evaluar cache de Next.js (`x-nextjs-cache: HIT` con `s-maxage` largo) | Revalidation explícita por endpoint |
| Media | Vistas/funciones en orígenes externos para encapsular SQL | Hoy las queries viven en el repo |
| Media | Tests de integración con doubles de los orígenes externos | Aumentar cobertura sin acoplar credenciales |
| Baja | Soft-delete + retention policy para runs antiguos | Hoy las eliminaciones son DELETE duro |
| Baja | i18n del frontend | Hoy todo está en es-CO |

---

## Apéndice: Glosario Express

| Término | Significado |
| --- | --- |
| Corresponsal | Tercero que recauda pagos y entrega un archivo Excel |
| Interna | Base interna de cuentas por cobrar (origen funcional) |
| Run | Ejecución del motor sobre un periodo + inputs |
| Item | Pago no conciliado / ambiguo persistido en un run |
| Cache hit | Reutilización de un run previo por hash de input idéntico |
| Inflight | Run actualmente en QUEUED o RUNNING (dedup target) |
| Bypass | Saltar el cache de runs y/o de internas para forzar fresh |
| Modo VBA | Subir Excels internos en vez de consultar orígenes externos |
| IDOR | Insecure Direct Object Reference (bug class evitado por guards) |
