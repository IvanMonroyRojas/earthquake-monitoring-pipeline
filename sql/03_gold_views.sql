# GOLD 1 - Estadísticas Diarias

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

# GOLD 2 - Vista geográfica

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

# GOLD 3 - Distribución por ciudad

CREATE OR REPLACE VIEW earthquakes_gold_city_stats AS
SELECT
    ciudad_referencia,
    COUNT(*) AS total_sismos,
    ROUND(AVG(magnitud),2) AS magnitud_promedio,
    MAX(magnitud) AS magnitud_maxima
FROM earthquakes_silver
GROUP BY ciudad_referencia
ORDER BY total_sismos DESC;