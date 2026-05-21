import os
import psycopg2
import re
import math
from datetime import datetime

DB_CONFIG = {
    "host": os.getenv("DB_HOST"),
    "database": os.getenv("DB_NAME"),
    "user": os.getenv("DB_USER"),
    "password": os.getenv("DB_PASSWORD"),
    "port": os.getenv("DB_PORT")
}


# -------------------------------------------------
# Parsear referencia tipo: "67 km al S de Camiña"
# -------------------------------------------------
def parse_referencia(ref):
    if not ref:
        return None, None, None

    pattern = r"(\d+)\s*km\s+al\s+([a-zA-Z]+)\s+de\s+(.+)"
    match = re.match(pattern, ref.strip(), re.IGNORECASE)

    if match:
        distancia = int(match.group(1))
        direccion = match.group(2).upper()
        ciudad = match.group(3).strip()
        return distancia, direccion, ciudad

    return None, None, None


# -------------------------------------------------
# Convertir dirección cardinal a grados
# -------------------------------------------------
def direccion_a_grados(direccion):
    mapping = {
        "N": 0,
        "NE": 45,
        "E": 90,
        "SE": 135,
        "S": 180,
        "SO": 225,
        "O": 270,
        "NO": 315
    }
    return mapping.get(direccion)


# -------------------------------------------------
# Calcular nuevas coordenadas geográficas
# -------------------------------------------------
def calcular_nuevas_coordenadas(lat, lon, distancia_km, direccion):
    R = 6371  # Radio de la Tierra en km

    bearing = direccion_a_grados(direccion)
    if bearing is None:
        return None, None

    lat1 = math.radians(lat)
    lon1 = math.radians(lon)
    bearing = math.radians(bearing)

    lat2 = math.asin(
        math.sin(lat1) * math.cos(distancia_km / R) +
        math.cos(lat1) * math.sin(distancia_km / R) * math.cos(bearing)
    )

    lon2 = lon1 + math.atan2(
        math.sin(bearing) * math.sin(distancia_km / R) * math.cos(lat1),
        math.cos(distancia_km / R) - math.sin(lat1) * math.sin(lat2)
    )

    return math.degrees(lat2), math.degrees(lon2)


# -------------------------------------------------
# Transformar Bronze → Silver
# -------------------------------------------------
def transform_and_load():
    conn = psycopg2.connect(**DB_CONFIG)
    cur = conn.cursor()

    inserted = 0
    skipped = 0
    errors = 0

    cur.execute("""
        SELECT event_hash, payload
        FROM earthquakes_raw
    """)

    rows = cur.fetchall()

    for event_hash, payload in rows:
        try:
            fecha = datetime.strptime(payload["Fecha"], "%Y-%m-%d %H:%M:%S")
            magnitud = float(payload["Magnitud"])
            profundidad = float(payload["Profundidad"])
            referencia = payload["RefGeografica"]

            distancia_km, direccion_cardinal, ciudad_referencia = parse_referencia(referencia)

            lat_evento = None
            lon_evento = None

            # Validar contra None (permite 0 km)
            if None not in (ciudad_referencia, distancia_km, direccion_cardinal):

                cur.execute("""
                    SELECT latitud, longitud
                    FROM dim_localidades
                    WHERE LOWER(comuna) = LOWER(%s)
                    LIMIT 1
                """, (ciudad_referencia,))

                result = cur.fetchone()

                if result:
                    lat_base, lon_base = result
                    lat_evento, lon_evento = calcular_nuevas_coordenadas(
                        float(lat_base),
                        float(lon_base),
                        distancia_km,
                        direccion_cardinal
                    )

            # Insertar en Silver
            cur.execute("""
                INSERT INTO earthquakes_silver (
                    event_hash,
                    fecha,
                    magnitud,
                    profundidad,
                    referencia_geografica,
                    distancia_km,
                    direccion_cardinal,
                    ciudad_referencia,
                    latitud_evento,
                    longitud_evento
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (event_hash) DO NOTHING
            """, (
                event_hash,
                fecha,
                magnitud,
                profundidad,
                referencia,
                distancia_km,
                direccion_cardinal,
                ciudad_referencia,
                lat_evento,
                lon_evento
            ))

            if cur.rowcount == 1:
                inserted += 1
            else:
                skipped += 1

        except Exception as e:
            errors += 1
            print(f"Error procesando evento {event_hash}: {e}")

    conn.commit()
    cur.close()
    conn.close()

    print("----- RESUMEN PROCESO SILVER -----")
    print(f"Insertados: {inserted}")
    print(f"Omitidos (ya existentes): {skipped}")
    print(f"Errores: {errors}")


if __name__ == "__main__":
    transform_and_load()