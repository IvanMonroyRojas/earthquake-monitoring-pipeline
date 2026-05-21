# Pipeline ELT de Monitoreo Sísmico

Proyecto de Ingeniería de Datos que extrae información sísmica desde una API pública, procesa los datos mediante una arquitectura Bronze/Silver/Gold utilizando Apache Airflow y PostgreSQL, ejecutándose en un entorno completamente dockerizado y visualiza información analítica en Power BI.

# Descripción del Proyecto

Este proyecto implementa un pipeline ELT automatizado para el monitoreo de sismos en Chile.

El pipeline extrae datos sísmicos desde una API externa, almacena los datos crudos en PostgreSQL, transforma y enriquece la información utilizando Python y genera vistas analíticas para su visualización en Power BI.

Toda la solución se ejecuta mediante contenedores Docker, permitiendo levantar de forma sencilla servicios como Airflow y PostgreSQL en un entorno reproducible y portable.

El proyecto sigue el enfoque de arquitectura Medallion:

- Bronze → Capa de ingestión de datos crudos
- Silver → Capa de transformación y enriquecimiento
- Gold → Capa analítica para reporting y visualización

# Arquitectura

![Diagrama Arquitectura](images/pipeline_architecture.png)

## Flujo del Pipeline

1. Extracción de datos sísmicos desde API externa
2. Orquestación automatizada mediante Apache Airflow
3. Almacenamiento de payloads JSON crudos en PostgreSQL (Bronze)
4. Transformación y enriquecimiento de datos en capa Silver
5. Generación de vistas analíticas Gold
6. Visualización en dashboard Power BI

Toda la infraestructura del pipeline se ejecuta sobre contenedores Docker.

# Tecnologías Utilizadas

- Python
- PostgreSQL
- DBeaver
- Apache Airflow
- Docker
- Power BI
- SQL

# Dashboard Power BI

![Screenshot Dashboard](images/Screenshot_Power_BI.png)

El dashboard incluye:

- Mapa interactivo de sismos
- Top de magnitudes sísmicas
- Top ciudades con mayor actividad sísmica
- Filtros por fecha
- Filtros por ciudad
- KPIs dinámicos

## Contenido

- [dags/](dags/) – Carpeta que contiene los DAGs de Apache Airflow encargados de la orquestación del pipeline.
  - [earthquake_pipeline.py](dags/earthquake_pipeline.py) – DAG principal que ejecuta las etapas Bronze, Silver y Gold del pipeline ELT.

- [ingestion/](ingestion/) – Scripts y configuración asociados a la capa Bronze del pipeline.
  - [bronze.py](ingestion/bronze.py) – Script encargado de extraer datos sísmicos desde la API y almacenarlos en PostgreSQL.
  - [Dockerfile](ingestion/Dockerfile) – Configuración Docker original utilizada para contenerizar el proceso de ingestión antes de incorporar Airflow.
  - [requirements.txt](ingestion/requirements.txt) – Dependencias Python necesarias para el proceso de ingestión.

- [transform/](transform/) – Scripts y configuración asociados a la capa Silver del pipeline.
  - [silver.py](transform/silver.py) – Script encargado de transformar, limpiar y enriquecer los datos sísmicos.
  - [Dockerfile](transform/Dockerfile) – Configuración Docker original utilizada para contenerizar el proceso de transformación antes de incorporar Airflow.
  - [requirements.txt](transform/requirements.txt) – Dependencias Python necesarias para el proceso de transformación.

- [sql/](sql/) – Scripts SQL para creación de tablas y vistas analíticas.
  - [01_bronze_schema.sql](sql/01_bronze_schema.sql) – Script de creación de tabla Bronze en PostgreSQL.
  - [02_silver_schema.sql](sql/02_silver_schema.sql) – Script de creación de tabla Silver en PostgreSQL.
  - [03_gold_views.sql](sql/03_gold_views.sql) – Script de creación de vistas Gold en PostgreSQL.
  - [dim_localidades.sql](sql/dim_localidades.sql) – Script de creación de tabla dimensional de localidades y coordenadas geográficas.

- [data/](data/) – Archivos de datos auxiliares utilizados por el pipeline.
  - [Coordenadas_Chile.csv](data/Coordenadas_Chile.csv) – Dataset con coordenadas geográficas de localidades utilizadas para calcular posiciones aproximadas de eventos sísmicos.

- [powerbi/](powerbi/) – Archivos relacionados al dashboard analítico.
  - [Sismos.pbix](powerbi/Sismos.pbix) – Dashboard interactivo desarrollado en Power BI.

- [images/](images/) – Imágenes utilizadas en la documentación del proyecto.

- [docker-compose.yml](docker-compose.yml) – Configuración principal de servicios Docker para levantar Airflow y PostgreSQL.

- [README.md](README.md) – Documentación principal del proyecto.

