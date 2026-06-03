# Pipeline de Sismos Chile — Arquitectura

Disclaimer: Este documento detalla cómo se construyó la pipeline desde el inicio a forma de diario de desarrollo, no está creado con la intención de que sea una guía para ejecutar la implementación paso a paso de este proyecto, para eso dirigirse a [SETUP.md](SETUP.md)

Pipeline de datos end-to-end que consume sismos en tiempo real desde la API del Centro Sismológico Nacional, los procesa en capas Bronze → Silver → Gold con PostgreSQL, orquesta todo con Airflow en Docker y visualiza los resultados en Power BI.

---

## Paso 1 — Fuente de datos: API de sismos

La API pública de GAEL Cloud expone los últimos sismos registrados en Chile. Los datos sismológicos se actualizan cada 5 minutos según el Centro Sismológico Nacional.

**Endpoint:** `https://api.gael.cloud/#publica`

Para consumirla basta con hacer un `GET` a esa URL y recibirás el listado de sismos recientes.

---

## Paso 2 — Levantar PostgreSQL con Docker

Crea el archivo [docker-compose.yml](docker-compose.yml) en la raíz del proyecto con el siguiente contenido:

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

<img width="428" height="117" alt="image" src="https://github.com/user-attachments/assets/c7717e94-be60-434e-87c1-360f460a8466" />

Conéctate a la base de datos usando DBeaver (o cualquier cliente SQL) con las credenciales del compose.

<img width="615" height="260" alt="image" src="https://github.com/user-attachments/assets/9f64e576-34c9-428c-8b41-d6670979e21d" />

---

## Paso 3 — Capa Bronze: ingesta cruda ([01_bronze_schema.sql](sql/01_bronze_schema.sql))

La capa Bronze recibe los datos tal como llegan desde la API, sin transformaciones. Crea la tabla con los siguientes campos:

```sql
CREATE TABLE IF NOT EXISTS earthquakes_raw (
    id SERIAL PRIMARY KEY,
    payload JSONB NOT NULL,
    event_hash TEXT UNIQUE,
    ingestion_timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

- `id` — autoincremental
- `payload` — el JSON completo de la API, almacenado como `JSONB` (formato binario optimizado de PostgreSQL)
- `event_hash` — identificador único para evitar duplicados
- `ingestion_timestamp` — fecha y hora automática de inserción

Un índice `UNIQUE` sobre `event_hash` impide que un mismo sismo se inserte dos veces:

```sql
CREATE UNIQUE INDEX unique_event_hash
ON earthquakes_raw (event_hash);
```

> **¿Qué es un índice?** Es como el índice de un libro: permite buscar más rápido, optimiza consultas y puede imponer reglas como `UNIQUE`.

---

## Paso 4 — Script Python de ingesta ([bronze.py](ingestion/bronze.py))

**Librerías utilizadas:**

- `requests` — realiza el `GET` a la API
- `psycopg2` — conecta y ejecuta queries en PostgreSQL
- `json` — serializa los eventos para almacenarlos y generar el hash
- `hashlib` — genera el hash SHA256
- `os` — lee las credenciales de la base de datos desde variables de entorno

**Lógica principal:**

El script expone tres funciones:

- `fetch_earthquakes()` — consulta la API y retorna la lista de eventos como JSON
- `generate_event_hash(event)` — construye el identificador único del sismo usando solo `Fecha`, `Magnitud` y `Profundidad`, excluyendo `FechaUpdate` que cambia en cada respuesta aunque el sismo sea el mismo
- `save_to_db(data)` — itera los eventos, genera el hash de cada uno e inserta en `earthquakes_raw` usando `ON CONFLICT (event_hash) DO NOTHING`, lo que delega el control de duplicados directamente a PostgreSQL sin necesidad de consultar antes

Al finalizar imprime un resumen con los registros insertados e ignorados.

<img width="889" height="242" alt="image" src="https://github.com/user-attachments/assets/6a5519a1-bfb8-4a7f-8cc9-8e33a27bf913" />

---

## Paso 5 — Capa Silver: datos estructurados y limpios ([02_silver_schema.sql](sql/02_silver_schema.sql))

La capa Silver contiene los datos extraídos, formateados y limpios, tomando como fuente la capa Bronze.

```sql
CREATE TABLE IF NOT EXISTS earthquakes_silver (
    event_hash            TEXT PRIMARY KEY,
    fecha                 TIMESTAMP,
    magnitud              NUMERIC,
    profundidad           NUMERIC,
    referencia_geografica TEXT,
    distancia_km          INTEGER,
    direccion_cardinal    VARCHAR(3),
    ciudad_referencia     TEXT,
    latitud_evento        NUMERIC,
    longitud_evento       NUMERIC,
    ingestion_timestamp   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

- `event_hash` — clave primaria heredada desde Bronze
- `fecha`, `magnitud`, `profundidad` — campos numéricos y temporales parseados desde el `payload`
- `referencia_geografica` — string original de referencia, ej: `"67 km al S de Camiña"`
- `distancia_km`, `direccion_cardinal`, `ciudad_referencia` — componentes extraídos de la referencia geográfica
- `latitud_evento`, `longitud_evento` — coordenadas calculadas a partir de `dim_localidades` y la distancia/dirección

---
## Paso 6 — Tabla de localidades con coordenadas ([Coordenadas_Chile.csv](data/Coordenadas_Chile.csv))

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

## Paso 7 — Script Python de transformación ([silver.py](transform/silver.py))

**Librerías utilizadas:**

- `psycopg2` — conecta y ejecuta queries en PostgreSQL
- `os` — lee las credenciales de la base de datos desde variables de entorno
- `re` — parsea la referencia geográfica con expresiones regulares
- `math` — calcula las coordenadas geográficas del sismo
- `datetime` — convierte el campo `Fecha` de texto a timestamp

**Lógica principal:**

El script expone cuatro funciones:

- `parse_referencia(ref)` — extrae con regex los tres componentes de un string tipo `"67 km al S de Camiña"`: distancia en km, dirección cardinal y ciudad de referencia
- `direccion_a_grados(direccion)` — convierte una dirección cardinal (`N`, `NE`, `SE`, etc.) a grados para el cálculo trigonométrico
- `calcular_nuevas_coordenadas(lat, lon, distancia_km, direccion)` — aplica la fórmula de navegación esférica usando el radio de la Tierra (6371 km) para obtener las coordenadas reales del sismo a partir de las coordenadas de la ciudad de referencia y la distancia/dirección
- `transform_and_load()` — lee todos los registros de `earthquakes_raw`, los transforma y los inserta en `earthquakes_silver` usando `ON CONFLICT (event_hash) DO NOTHING`

Para calcular las coordenadas del evento, el script consulta `dim_localidades` buscando la ciudad de referencia. Si la encuentra, calcula la posición real del sismo desplazando desde esa ciudad según distancia y dirección. Si no la encuentra, inserta el registro igualmente con `latitud_evento` y `longitud_evento` en `NULL`.

Al finalizar imprime un resumen con los registros insertados, omitidos por duplicados y errores.Has dicho: ahora haz esto:

---

## Paso 8 — Capa Gold: agregaciones como VIEWs ([03_gold_views.sql](sql/03_gold_views.sql))

La capa Gold se crea directamente en PostgreSQL como **vistas SQL** (`VIEW`), ya que solo son agregaciones sobre Silver y es más performante que materializar otra tabla.

> **¿Qué es una VIEW?** Es una tabla virtual basada en un `SELECT`. No guarda datos físicamente; cada vez que la consultas, ejecuta la query y devuelve el resultado actualizado.

### Vista diaria

```sql
CREATE OR REPLACE VIEW earthquakes_gold_daily_stats AS
SELECT
    DATE(fecha) AS fecha,
    COUNT(*) AS total_sismos,
    COUNT(*) FILTER (WHERE magnitud >= 4.0) AS sismos_mayor_4,
    COUNT(*) FILTER (WHERE magnitud >= 5.0) AS sismos_mayor_5,
    ROUND(AVG(magnitud), 2) AS magnitud_promedio,
    MAX(magnitud) AS magnitud_maxima,
    ROUND(AVG(profundidad), 2) AS profundidad_promedio
FROM earthquakes_silver
GROUP BY DATE(fecha);
```

### Vista geográfica

Dataset principal para el mapa. Requiere que las coordenadas estén disponibles:

```sql
CREATE OR REPLACE VIEW earthquakes_gold_geographic AS
SELECT
    DATE(fecha) AS fecha,
    fecha::time AS hora,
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
    COUNT(*) AS total_sismos,
    ROUND(AVG(magnitud),2) AS magnitud_promedio,
    MAX(magnitud) AS magnitud_maxima
FROM earthquakes_silver
GROUP BY ciudad_referencia
ORDER BY total_sismos DESC;
```

---

## Paso 9 — Contenerizar los scripts Python

### `requirements.txt` ([ingestion/requirements.txt](ingestion/requirements.txt) - [transform/requirements.txt](transform/requirements.txt))

Crea un `requirements.txt` separado dentro de cada carpeta (`ingestion/` y `transform/`) con las librerías que necesita cada script.

### Dockerfile ([ingestion/Dockerfile](ingestion/Dockerfile) - [transform/Dockerfile](transform/Dockerfile))

Crea un `Dockerfile` por cada script, que define cómo se construye la imagen que lo ejecutará. Tendrás 2 imágenes: una para ingesta y otra para transformación.

### Actualizar `docker-compose.yml` ([docker-compose.yml](docker-compose.yml))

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

<img width="761" height="152" alt="image" src="https://github.com/user-attachments/assets/b41dea39-740e-49f6-bf4e-a584371dedb4" />

---

## Paso 10 — Orquestación con Apache Airflow

### Agregar Airflow al ([docker-compose.yml](docker-compose.yml))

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

<img width="763" height="139" alt="image" src="https://github.com/user-attachments/assets/279189ab-cf47-4d7c-a7e1-7271cf1702fe" />

---

## Paso 11 — Inicializar Airflow (solo una vez)

### Crear las tablas internas de Airflow

```bash
docker compose exec airflow-webserver airflow db init
```

### Crear el usuario administrador

```bash
docker compose exec airflow-webserver airflow users create \
  --username admin \
  --firstname YourName \
  --lastname YourLastName \
  --role Admin \
  --email admin@admin.com \
  --password admin
```

Accede a la UI en: `http://localhost:8080/login/`

- **Usuario:** `admin`
- **Contraseña:** `admin`

<img width="737" height="235" alt="image" src="https://github.com/user-attachments/assets/627acb8f-7506-4c77-9ede-632f27763fa1" />

<img width="761" height="211" alt="image" src="https://github.com/user-attachments/assets/44723e17-8a4f-4216-a587-bc1c6e48eccf" />

---

## Paso 12 — Configurar claves de seguridad en Airflow

### Generar Fernet Key

```bash
docker compose exec airflow-webserver python -c \
  "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Copia la clave generada y pégala en `AIRFLOW__CORE__FERNET_KEY` en [docker-compose.yml](docker-compose.yml).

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

## Paso 13 — Crear el primer DAG

Dentro de la carpeta `dags/` que creó Docker automáticamente, crea el archivo [earthquake_pipeline.py](dags/earthquake_pipeline.py):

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

<img width="769" height="480" alt="image" src="https://github.com/user-attachments/assets/3c16e2c6-87c6-49c2-9b67-14938e4fb161" />
<img width="643" height="148" alt="image" src="https://github.com/user-attachments/assets/a5453af1-a379-4061-b525-94309aac8aca" />

---

## Paso 14 — Agregar la capa Gold al DAG

### Crear conexión en la UI de Airflow

Dentro de la interfaz de Airflow, crea una nueva conexión con los datos de PostgreSQL.

<img width="767" height="507" alt="image" src="https://github.com/user-attachments/assets/e8f8001d-cfd0-4409-aae7-2e69dccc90bc" />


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

<img width="754" height="334" alt="image" src="https://github.com/user-attachments/assets/bc0e4ec7-e06d-4bd0-9e63-b87a4e1b6a55" />

---

## Paso 15 — Dashboard en Power BI

### Conectar Power BI a PostgreSQL

Abre Power BI Desktop y agrega una nueva fuente de datos PostgreSQL con los datos de conexión del contenedor.

<img width="769" height="388" alt="image" src="https://github.com/user-attachments/assets/765a25b1-d092-4cb4-99a3-ded7bcbc9c4d" />

### Modelo de datos

Importa las 3 tablas Gold. Las relaciones son:

- `gold_daily_stats` ↔ `gold_geographic` — por `fecha`
- `gold_geographic` ↔ `gold_city_stats` — por `fecha`

<img width="764" height="583" alt="image" src="https://github.com/user-attachments/assets/2b3a5236-f689-47a7-99ea-1bd5c92042fa" />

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

<img width="763" height="429" alt="image" src="https://github.com/user-attachments/assets/e54c35c7-5149-4517-ab6c-fee0195c8955" />
