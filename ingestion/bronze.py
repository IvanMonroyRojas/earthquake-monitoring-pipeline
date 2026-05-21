import requests
import psycopg2
import json
import hashlib
import os

API_URL = "https://api.gael.cloud/general/public/sismos"

DB_CONFIG = {
    "host": os.getenv("DB_HOST"),
    "database": os.getenv("DB_NAME"),
    "user": os.getenv("DB_USER"),
    "password": os.getenv("DB_PASSWORD"),
    "port": os.getenv("DB_PORT")
}


def fetch_earthquakes():
    response = requests.get(API_URL)
    response.raise_for_status()
    return response.json()


def generate_event_hash(event):
    """
    Genera un hash único basado en los campos
    que realmente identifican al sismo.
    Excluye FechaUpdate.
    """

    unique_fields = {
        "Fecha": event.get("Fecha"),
        "Magnitud": float(event.get("Magnitud")),
        "Profundidad": int(event.get("Profundidad"))
    }

    event_string = json.dumps(unique_fields, sort_keys=True)
    return hashlib.sha256(event_string.encode("utf-8")).hexdigest()


def save_to_db(data):
    conn = psycopg2.connect(**DB_CONFIG)
    cur = conn.cursor()

    inserted = 0
    duplicates = 0

    for event in data:
        event_hash = generate_event_hash(event)

        cur.execute("""
            INSERT INTO earthquakes_raw (payload, event_hash)
            VALUES (%s, %s)
            ON CONFLICT (event_hash) DO NOTHING
        """, [json.dumps(event), event_hash])

        if cur.rowcount == 1:
            inserted += 1
        else:
            duplicates += 1

    conn.commit()
    cur.close()
    conn.close()

    print("-------- INGEST SUMMARY --------")
    print(f"Nuevos registros insertados: {inserted}")
    print(f"Registros duplicados ignorados: {duplicates}")
    print("--------------------------------")

    return inserted

def main():
    earthquakes = fetch_earthquakes()
    inserted = save_to_db(earthquakes)
    print("Data successfully ingested.")
    return inserted

if __name__ == "__main__":
    main()