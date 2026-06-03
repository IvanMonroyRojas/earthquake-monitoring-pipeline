# Setup

## Requisitos

- Docker y Docker Compose
- Power BI Desktop (solo para el dashboard)

---

## 1 — Clonar el repositorio

```bash
git clone <url-del-repositorio>
cd chile-earthquake-pipeline
```

---

## 2 — Levantar el stack

```bash
docker compose up -d
```

Esto levanta los siguientes servicios:

| Servicio | Descripción |
|---|---|
| `postgres` | Base de datos principal (sismos) |
| `airflow-postgres` | Base de datos interna de Airflow |
| `airflow-webserver` | UI de Airflow en `http://localhost:8080` |
| `airflow-scheduler` | Motor de ejecución de DAGs |
| `ingestion` | Script Bronze (ejecutable manualmente) |
| `transform` | Script Silver (ejecutable manualmente) |

---

## 3 — Inicializar Airflow (solo la primera vez)

```bash
docker compose exec airflow-webserver airflow db init
```

```bash
docker compose exec airflow-webserver airflow users create \
  --username admin \
  --firstname Admin \
  --lastname Admin \
  --role Admin \
  --email admin@admin.com \
  --password admin
```

Accede a la UI en: `http://localhost:8080`

- **Usuario:** `admin`
- **Password:** `admin`

---

## 4 — Crear la conexión a PostgreSQL en Airflow

Dentro de la UI de Airflow: **Admin → Connections → +**

| Campo | Valor |
|---|---|
| Connection Id | `earthquakes_postgres` |
| Connection Type | `Postgres` |
| Host | `postgres` |
| Database | `earthquakes_db` |
| Login | `admin` |
| Password | `admin123` |
| Port | `5432` |

---

## 5 — Activar el DAG

En la UI de Airflow, activa el DAG `earthquake_pipeline`. El pipeline corre automáticamente cada 2 minutos ejecutando Bronze → Silver → Gold en secuencia.

Para ejecutar manualmente los scripts fuera de Airflow:

```bash
docker compose up ingestion
docker compose up transform
```

---

## 6 — Conectar Power BI

Abre Power BI Desktop y conecta a PostgreSQL con los siguientes datos:

| Campo | Valor |
|---|---|
| Servidor | `localhost` |
| Puerto | `5432` |
| Base de datos | `earthquakes_db` |
| Usuario | `admin` |
| Contraseña | `admin123` |

Importa las vistas `earthquakes_gold_daily_stats`, `earthquakes_gold_geographic` y `earthquakes_gold_city_stats`.
