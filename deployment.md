# Pipeline de Sismos Chile — Guía de Implementación

Pipeline de datos end-to-end que consume sismos en tiempo real desde la API del Centro Sismológico Nacional, los procesa en capas Bronze → Silver → Gold con PostgreSQL, orquesta todo con Airflow en Docker y visualiza los resultados en Power BI.

---

## Paso 1 — Fuente de datos: API de sismos

La API pública de GAEL Cloud expone los últimos sismos registrados en Chile. Los datos sismológicos se actualizan cada 5 minutos según el Centro Sismológico Nacional.

**Endpoint:** `https://api.gael.cloud/#publica`

Para consumirla basta con hacer un `GET` a esa URL y recibirás el listado de sismos recientes.

---

## Paso 2 — Levantar PostgreSQL con Docker

Crea el archivo `docker-compose.yml` en la raíz del proyecto con el siguiente contenido:

```yaml
version: "3.9"

services:
  postgres:
    image: postgres:15
    container_name: earthquakes_postgres
    environment:
      POSTGRES_USER: admin
      POSTGRES_PASSWORD: admin123
      POSTGRES_DB: earthquakes_db
    ports:
      - "5432:5432"
    volumes:
      - postgres_data:/var/lib/postgresql/data

volumes:
  postgres_data:
```

Levanta el contenedor con:

```bash
docker compose up -d
```

Conéctate a la base de datos usando DBeaver (o cualquier cliente SQL) con las credenciales del compose.

---

## Paso 3 — Capa Bronze: ingesta cruda

La capa Bronze recibe los datos tal como llegan desde la API, sin transformaciones. Crea la tabla con los siguientes campos:

- `id` — autoincremental
- `payload` — el JSON completo de la API, almacenado como `JSONB` (formato binario optimizado de PostgreSQL)
- `ingestion_timestamp` — fecha y hora automática de inserción
- `event_hash` — identificador único para evitar duplicados

Un índice `UNIQUE` sobre `event_hash` impide que un mismo sismo se inserte dos veces:

```sql
CREATE UNIQUE INDEX unique_event_hash
ON earthquakes_raw (event_hash);
```

> **¿Qué es un índice?** Es como el índice de un libro: permite buscar más rápido, optimiza consultas y puede imponer reglas como `UNIQUE`.

<!-- IMAGEN: tabla earthquakes_raw con datos crudos cargados en DBeaver -->
![Datos crudos cargados en earthquakes_raw](imagen_bronze_raw.png)

---

## Paso 4 — Script Python de ingesta (`bronze.py`)

El script utiliza las siguientes librerías:

- `requests` — para hacer peticiones HTTP a la API
- `psycopg2` — driver oficial de PostgreSQL para Python
- `json` — librería estándar para trabajar con JSON
- `hashlib` — librería estándar para generar hashes criptográficos

**Lógica principal:**

1. Obtiene los datos de la API con un `GET`
2. Por cada evento, genera un hash SHA256 único a partir del contenido ordenado del evento
3. Inserta el registro en `earthquakes_raw`; si el `event_hash` ya existe, lo omite silenciosamente
4. Al finalizar, muestra por consola cuántos registros se ingresaron y cuántos se ignoraron por duplicados

---

## Paso 5 — Capa Silver: datos estructurados y limpios

Crea la tabla `earthquakes_silver` con los datos extraídos y formateados desde Bronze:

```sql
CREATE TABLE IF NOT EXISTS earthquakes_silver (
    event_hash           TEXT PRIMARY KEY,
    fecha                TIMESTAMP,
    magnitud             NUMERIC,
    profundidad          NUMERIC,
    referencia_geografica TEXT,
    distancia_km         INTEGER,
    direccion_cardinal   VARCHAR(3),
    ciudad_referencia    TEXT,
    ingestion_timestamp  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

El script `silver_transform.py` lee los registros de Bronze, parsea el campo `payload` JSON y los inserta estructurados en Silver.

---

## Paso 6 — Capa Gold: agregaciones como VIEWs

La capa Gold se crea directamente en PostgreSQL como **vistas SQL** (`VIEW`), ya que solo son agregaciones sobre Silver y es más performante que materializar otra tabla.

> **¿Qué es una VIEW?** Es una tabla virtual basada en un `SELECT`. No guarda datos físicamente; cada vez que la consultas, ejecuta la query y devuelve el resultado actualizado.

### Vista diaria

```sql
CREATE OR REPLACE VIEW earthquakes_gold_daily_stats AS
SELECT
    DATE(fecha)                                          AS fecha,
    COUNT(*)                                             AS total_sismos,
    COUNT(*) FILTER (WHERE magnitud >= 4.0)              AS sismos_mayor_4,
    COUNT(*) FILTER (WHERE magnitud >= 5.0)              AS sismos_mayor_5,
    ROUND(AVG(magnitud), 2)                              AS magnitud_promedio,
    MAX(magnitud)                                        AS magnitud_maxima,
    ROUND(AVG(profundidad), 2)                           AS profundidad_promedio
FROM earthquakes_silver
GROUP BY DATE(fecha);
```

### Vista geográfica

Dataset principal para el mapa. Requiere que las coordenadas estén disponibles:

```sql
CREATE OR REPLACE VIEW earthquakes_gold_geographic AS
SELECT
    fecha,
    magnitud,
    profundidad,
    ciudad_referencia,
    latitud_evento,
    longitud_evento
FROM earthquakes_silver
WHERE latitud_evento IS NOT NULL;
```

### Vista por ciudad de referencia

Permite analizar el top de ciudades con más actividad sísmica:

```sql
CREATE OR REPLACE VIEW earthquakes_gold_city_stats AS
SELECT
    ciudad_referencia,
    COUNT(*)              AS total_sismos,
    ROUND(AVG(magnitud), 2) AS magnitud_promedio,
    MAX(magnitud)          AS magnitud_maxima
FROM earthquakes_silver
GROUP BY ciudad_referencia
ORDER BY total_sismos DESC;
```

---

## Paso 7 — Tabla de localidades con coordenadas

Para enriquecer los datos con latitud y longitud, se usa como base el CSV de comunas de Chile disponible en:

`https://github.com/altazor-1967/Comunas-de-Chile/blob/master/Latitud%20-%20Longitud%20Chile.csv`

Las localidades faltantes se agregan manualmente al dataset. Crea la tabla de dimensión:

```sql
CREATE TABLE dim_localidades (
    comuna    TEXT PRIMARY KEY,
    latitud   NUMERIC(10,6),
    longitud  NUMERIC(10,6)
);
```

Luego carga el CSV (delimitador `;`) con el cliente SQL o un script de importación.

---

## Paso 8 — Contenerizar los scripts Python

### `requirements.txt`

Crea un `requirements.txt` separado dentro de cada carpeta (`ingestion/` y `transform/`) con las librerías que necesita cada script.

### Dockerfile

Crea un `Dockerfile` por cada script, que define cómo se construye la imagen que lo ejecutará. Tendrás 2 imágenes: una para ingesta y otra para transformación.

### Actualizar `docker-compose.yml`

Todos los servicios deben vivir en la misma red. Agrega las variables de entorno de conexión a la base de datos en cada servicio.

Ejecuta para aplicar los cambios:

```bash
docker compose up -d
```

Los scripts quedan estáticos dentro del contenedor y se ejecutan manualmente con:

```bash
docker compose up ingestion
docker compose up transform
```

<!-- IMAGEN: salida de docker compose con los servicios creados -->
![Servicios Docker creados](imagen_docker_services.png)

---

## Paso 9 — Orquestación con Apache Airflow

### Agregar Airflow al `docker-compose.yml`

Airflow necesita su propia base de datos para guardar el estado interno de los DAGs, historial de ejecuciones, logs y reintentos. Se reutiliza el PostgreSQL ya levantado.

Agrega los siguientes servicios:

**`airflow-postgres`** — base de datos interna de Airflow (metadatos, estado de DAGs, logs)

**`airflow-webserver`** — interfaz gráfica (UI) expuesta en `http://localhost:8080`. Permite ver el grafo del pipeline, activar/pausar DAGs y revisar logs.

**`airflow-scheduler`** — el motor real de Airflow. Lee los DAGs, decide cuándo ejecutar tareas, lanza las tareas y controla dependencias. Sin scheduler, nada se ejecuta.

Variables de entorno importantes:

```
AIRFLOW__CORE__EXECUTOR: LocalExecutor
```
> Las tareas se ejecutarán en paralelo dentro del mismo contenedor.

```
AIRFLOW__DATABASE__SQL_ALCHEMY_CONN: <conexión a airflow-postgres>
```
> Le indica a Airflow dónde está su base de datos de metadata.

**Volumen de DAGs:**

```yaml
- ./dags:/opt/airflow/dags
```

Conecta la carpeta local `dags/` con `/opt/airflow/dags` dentro del contenedor. Cualquier archivo DAG que crees en tu PC, Airflow lo detecta automáticamente.

**Dependencia de inicio:**

```yaml
depends_on:
  - airflow-postgres
```

Airflow no arranca hasta que la base de datos esté disponible.

Aplica los cambios:

```bash
docker compose up -d
```

---

## Paso 10 — Inicializar Airflow (solo una vez)

### Crear las tablas internas de Airflow

```bash
docker compose exec airflow-webserver airflow db init
```

### Crear el usuario administrador

```bash
docker compose exec airflow-webserver airflow users create \
  --username admin \
  --firstname Ivan \
  --lastname Monroy \
  --role Admin \
  --email admin@admin.com \
  --password admin
```

Accede a la UI en: `http://localhost:8080/login/`

- **Usuario:** `admin`
- **Contraseña:** `admin`

<!-- IMAGEN: pantalla de login de Airflow UI -->
![Login de Airflow UI](imagen_airflow_login.png)

<!-- IMAGEN: vista del dashboard de Airflow UI -->
![Dashboard de Airflow UI](imagen_airflow_ui.png)

---

## Paso 11 — Configurar claves de seguridad en Airflow

### Generar Fernet Key

```bash
docker compose exec airflow-webserver python -c \
  "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Copia la clave generada y pégala en `AIRFLOW__CORE__FERNET_KEY`.

Además, crea la variable `AIRFLOW__WEBSERVER__SECRET_KEY` con una clave inventada. **Ambos servicios (webserver y scheduler) deben compartir las mismas claves** para validar sesiones y acceder a logs.

### Configurar logs compartidos

Agrega estas 3 líneas en **ambos** servicios (`airflow-webserver` y `airflow-scheduler`):

```yaml
AIRFLOW__LOGGING__BASE_LOG_FOLDER: /opt/airflow/logs
AIRFLOW__LOGGING__REMOTE_LOGGING: 'false'
AIRFLOW__CORE__HOSTNAME_CALLABLE: airflow.utils.net.get_host_ip_address
```

Y monta el volumen de logs en ambos:

```yaml
- ./logs:/opt/airflow/logs
```

> Esto hace que el webserver lea los logs directamente desde el volumen compartido, evitando conflictos por hostname internos entre contenedores.

También agrega las variables de conexión a la base de datos de sismos, ya que los scripts Python ahora se ejecutan desde `airflow-webserver` y `airflow-scheduler`, no desde los contenedores de ingesta/transform.

Reinicia los servicios para aplicar:

```bash
docker compose down && docker compose up -d
```

---

## Paso 12 — Crear el primer DAG

Dentro de la carpeta `dags/` que creó Docker automáticamente, crea el archivo `earthquake_pipeline.py`:

```python
from airflow import DAG
from airflow.operators.bash import BashOperator
from datetime import datetime

with DAG(
    dag_id="earthquake_pipeline",
    start_date=datetime(2026, 1, 1),
    schedule_interval="*/2 * * * *",  # cada 2 minutos
    catchup=False,
    description="Pipeline de sismos Bronze -> Silver"
) as dag:

    bronze_task = BashOperator(
        task_id="bronze_ingestion",
        bash_command="python /opt/pipeline/ingestion/bronze.py"
    )

    silver_task = BashOperator(
        task_id="silver_transform",
        bash_command="python /opt/pipeline/transform/silver.py"
    )

    bronze_task >> silver_task
```

Este DAG ejecuta Bronze y luego Silver en secuencia, cada 2 minutos.

---

## Paso 13 — Agregar la capa Gold al DAG

### Crear conexión en la UI de Airflow

Dentro de la interfaz de Airflow, crea una nueva conexión con los datos de PostgreSQL.

<!-- IMAGEN: formulario de nueva conexión en Airflow UI -->
![Nueva conexión en Airflow UI](imagen_airflow_nueva_conexion.png)

### Actualizar `earthquake_pipeline.py`

Agrega el import del operador de PostgreSQL:

```python
from airflow.providers.postgres.operators.postgres import PostgresOperator
```

Y añade el task de Gold al final del DAG:

```python
gold_task = PostgresOperator(
    task_id="gold_aggregation",
    postgres_conn_id="earthquakes_postgres",
    sql="""
        CREATE OR REPLACE VIEW earthquakes_gold_daily_stats AS
        SELECT
            DATE(fecha)                AS fecha,
            COUNT(*)                   AS total_sismos,
            ROUND(AVG(magnitud), 2)    AS magnitud_promedio,
            MAX(magnitud)              AS magnitud_maxima,
            ROUND(AVG(profundidad), 2) AS profundidad_promedio
        FROM earthquakes_silver
        GROUP BY DATE(fecha);
    """
)

bronze_task >> silver_task >> gold_task
```

Actualiza también el DAG para incluir las 3 vistas Gold completas (diaria, geográfica y por ciudad) siguiendo la misma estructura.

---

## Paso 14 — Dashboard en Power BI

### Conectar Power BI a PostgreSQL

Abre Power BI Desktop y agrega una nueva fuente de datos PostgreSQL con los datos de conexión del contenedor.

<!-- IMAGEN: configuración de conexión a PostgreSQL en Power BI -->
![Conexión a PostgreSQL en Power BI](imagen_powerbi_conexion.png)

### Modelo de datos

Importa las 3 tablas Gold. Las relaciones son:

- `gold_daily_stats` ↔ `gold_geographic` — por `fecha`
- `gold_geographic` ↔ `gold_city_stats` — por `fecha`

<!-- IMAGEN: modelo de datos en Power BI con las 3 tablas Gold -->
![Modelo de datos en Power BI](imagen_powerbi_modelo.png)

### Medidas DAX

**Tamaño de burbuja para el mapa** (eleva la magnitud a la 4ª potencia para ampliar la diferencia visual):

```dax
Bubble Size = POWER('public earthquakes_gold_geographic'[magnitud], 4)
```

**Etiqueta del sismo** (concatena ciudad, fecha y hora para identificar cada punto en el gráfico de barras, evitando que sismos en la misma ciudad se solapen):

```dax
Sismo Label =
[ciudad_referencia] & " - "
& FORMAT([fecha], "dd/MM/yyyy")
& " "
& FORMAT([hora], "HH:mm")
```

**Indicador de sismos mayor a 4** (columna calculada para filtrar en KPIs):

```dax
Sismo Mayor 4 =
IF(
    [magnitud] > 4,
    1,
    0
)
```

> **Nota:** La tabla `daily_stats` se usa principalmente para el filtro de fechas. Los KPIs y visualizaciones interactivas funcionan directamente sobre `gold_geographic` con medidas DAX, ya que los datos pre-agrupados en `daily_stats` no responden correctamente a los filtros por ciudad.

<!-- IMAGEN: dashboard final en Power BI -->
![Dashboard final en Power BI](imagen_powerbi_dashboard.png)
