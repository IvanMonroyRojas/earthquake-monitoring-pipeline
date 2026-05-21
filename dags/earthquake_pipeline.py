from airflow import DAG
from airflow.operators.bash import BashOperator
from datetime import datetime
from airflow.providers.postgres.operators.postgres import PostgresOperator

with DAG(
    dag_id="earthquake_pipeline",
    start_date=datetime(2026, 1, 1),
    schedule_interval="@hourly",
    catchup=False,
    description="Pipeline de sismos Bronze -> Silver -> Gold"
) as dag:

    # -------------------
    # BRONZE
    # -------------------
    bronze_task = BashOperator(
        task_id="bronze_ingestion",
        bash_command="python /opt/pipeline/ingestion/bronze.py"
    )

    # -------------------
    # SILVER
    # -------------------
    silver_task = BashOperator(
        task_id="silver_transform",
        bash_command="python /opt/pipeline/transform/silver.py"
    )

    # -------------------
    # GOLD 1 - Estadísticas Diarias
    # -------------------
    gold_daily_stats = PostgresOperator(
        task_id="gold_daily_stats",
        postgres_conn_id="earthquakes_postgres",
        sql="""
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
        """
    )

    # -------------------
    # GOLD 2 - Vista geográfica
    # -------------------
    gold_geographic = PostgresOperator(
        task_id="gold_geographic",
        postgres_conn_id="earthquakes_postgres",
        sql="""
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
        """
    )

    # -------------------
    # GOLD 3 - Distribución por ciudad
    # -------------------
    gold_city_stats = PostgresOperator(
        task_id="gold_city_stats",
        postgres_conn_id="earthquakes_postgres",
        sql="""
            CREATE OR REPLACE VIEW earthquakes_gold_city_stats AS
            SELECT
                ciudad_referencia,
                COUNT(*) AS total_sismos,
                ROUND(AVG(magnitud),2) AS magnitud_promedio,
                MAX(magnitud) AS magnitud_maxima
            FROM earthquakes_silver
            GROUP BY ciudad_referencia
            ORDER BY total_sismos DESC;
        """
    )

    # Dependencias
    bronze_task >> silver_task
    silver_task >> [gold_daily_stats, gold_geographic, gold_city_stats]