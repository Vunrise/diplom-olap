-- Одна структура цепочки для всех лет набора.
CREATE TABLE dataset (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL CHECK (btrim(name) <> ''),
    industry TEXT NOT NULL,
    process TEXT NOT NULL
);

CREATE TABLE dim_stage (
    id BIGSERIAL PRIMARY KEY,
    dataset_id BIGINT NOT NULL REFERENCES dataset(id),
    name TEXT NOT NULL,
    sort_order INTEGER NOT NULL CHECK (sort_order > 0),
    UNIQUE (dataset_id, name),
    UNIQUE (dataset_id, sort_order),
    UNIQUE (dataset_id, id)
);

CREATE TABLE dim_element (
    id BIGSERIAL PRIMARY KEY,
    dataset_id BIGINT NOT NULL,
    stage_id BIGINT NOT NULL,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL,
    sort_order INTEGER NOT NULL CHECK (sort_order > 0),
    FOREIGN KEY (dataset_id, stage_id) REFERENCES dim_stage(dataset_id, id),
    UNIQUE (dataset_id, name_key),
    UNIQUE (stage_id, sort_order),
    UNIQUE (dataset_id, id)
);

CREATE TABLE dim_metric (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    unit TEXT NOT NULL
);

INSERT INTO dim_metric VALUES
    ('threat_level', 'Оценка уровня угрозы', 'Исходная шкала'),
    ('threat_change', 'Изменение угрозы, %', '%'),
    ('counter_threat_capacity', 'Возможность контругроз', 'Исходная шкала');

CREATE TABLE dim_time (
    year INTEGER PRIMARY KEY CHECK (year BETWEEN 1 AND 9999)
);

-- Для набора и года хранится только один актуальный файл.
CREATE TABLE import_batch (
    id BIGSERIAL PRIMARY KEY,
    dataset_id BIGINT NOT NULL REFERENCES dataset(id),
    year INTEGER NOT NULL REFERENCES dim_time(year),
    file_name TEXT NOT NULL,
    source_title TEXT NOT NULL CHECK (btrim(source_title) <> ''),
    imported_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (dataset_id, year)
);

CREATE TABLE fact_threat (
    dataset_id BIGINT NOT NULL,
    element_id BIGINT NOT NULL,
    metric_code TEXT NOT NULL REFERENCES dim_metric(code),
    year INTEGER NOT NULL REFERENCES dim_time(year),
    value NUMERIC NOT NULL CHECK (value::text NOT IN ('NaN','Infinity','-Infinity')),
    PRIMARY KEY (dataset_id, year, element_id, metric_code),
    FOREIGN KEY (dataset_id, element_id) REFERENCES dim_element(dataset_id, id),
    FOREIGN KEY (dataset_id, year) REFERENCES import_batch(dataset_id, year) ON DELETE CASCADE,
    CHECK (metric_code <> 'threat_level' OR value BETWEEN -1 AND 0),
    CHECK (metric_code <> 'counter_threat_capacity' OR value BETWEEN 0 AND 1)
);

-- Включаем ожидаемые сочетания, чтобы отличать пропуски от нулевых значений.
CREATE VIEW v_cube AS
SELECT e.dataset_id, s.id AS stage_id, s.name AS stage_name, s.sort_order AS stage_order,
       e.id AS element_id, e.name AS element_name, e.sort_order AS element_order,
       m.code AS metric_code, m.name AS metric_name, t.year, f.value,
       CASE WHEN m.code = 'threat_change' THEN f.value * 100 ELSE f.value END AS display_value,
       b.file_name, b.source_title
FROM dim_element e
JOIN dim_stage s ON s.id = e.stage_id
JOIN import_batch b ON b.dataset_id = e.dataset_id
JOIN dim_time t ON t.year = b.year
CROSS JOIN dim_metric m
LEFT JOIN fact_threat f ON f.dataset_id = b.dataset_id AND f.year = t.year
    AND f.element_id = e.id AND f.metric_code = m.code;
