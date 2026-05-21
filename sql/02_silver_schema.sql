CREATE TABLE IF NOT EXISTS earthquakes_silver (
    event_hash TEXT PRIMARY KEY,
    fecha TIMESTAMP,
    magnitud NUMERIC,
    profundidad NUMERIC,
    referencia_geografica TEXT,

    distancia_km INTEGER,
    direccion_cardinal VARCHAR(3),
    ciudad_referencia TEXT,

    latitud_evento DOUBLE PRECISION,
    longitud_evento DOUBLE PRECISION,

    ingestion_timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);