CREATE TABLE IF NOT EXISTS earthquakes_raw (
    id SERIAL PRIMARY KEY,
    payload JSONB NOT NULL,
    event_hash TEXT UNIQUE,
    ingestion_timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);