-- pc-config-helper 硬件数据库 V1
-- 目标：规格与性能成绩分离；类别可扩展；来源逐条可追溯。
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_version (
  version INTEGER PRIMARY KEY,
  applied_at TEXT NOT NULL,
  description TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sources (
  source_id TEXT PRIMARY KEY,
  source_type TEXT NOT NULL CHECK (source_type IN
    ('official','public_benchmark','independent_review','local','estimate')),
  name TEXT NOT NULL,
  url TEXT,
  accessed_at TEXT NOT NULL,
  license_note TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vendors (
  vendor_id TEXT PRIMARY KEY,
  name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS hardware (
  hardware_id TEXT PRIMARY KEY,
  category TEXT NOT NULL CHECK (category IN
    ('cpu','gpu','motherboard','ram','storage','psu','cooler','case')),
  vendor_id TEXT NOT NULL REFERENCES vendors(vendor_id),
  model TEXT NOT NULL COLLATE NOCASE,
  series TEXT,
  generation TEXT,
  release_date TEXT,
  source_id TEXT NOT NULL REFERENCES sources(source_id),
  confidence TEXT NOT NULL CHECK (confidence IN ('high','medium','low')),
  updated_at TEXT NOT NULL,
  notes TEXT,
  UNIQUE (category, vendor_id, model)
);

CREATE TABLE IF NOT EXISTS cpu_specs (
  hardware_id TEXT PRIMARY KEY REFERENCES hardware(hardware_id) ON DELETE CASCADE,
  socket TEXT NOT NULL,
  platform TEXT,
  process_nm REAL,
  cores_total INTEGER NOT NULL CHECK (cores_total > 0),
  p_cores INTEGER,
  e_cores INTEGER,
  threads INTEGER NOT NULL CHECK (threads > 0),
  base_clock_ghz REAL NOT NULL CHECK (base_clock_ghz > 0),
  boost_clock_ghz REAL CHECK (boost_clock_ghz > 0),
  l2_cache_mb REAL,
  l3_cache_mb REAL,
  tdp_w INTEGER NOT NULL CHECK (tdp_w > 0),
  max_power_w INTEGER,
  memory_types TEXT,
  memory_channels INTEGER,
  memory_speed_mt_s INTEGER,
  igpu_model TEXT
);

CREATE TABLE IF NOT EXISTS gpu_specs (
  hardware_id TEXT PRIMARY KEY REFERENCES hardware(hardware_id) ON DELETE CASCADE,
  architecture TEXT,
  process_nm REAL,
  die TEXT,
  shader_units INTEGER CHECK (shader_units > 0),
  rt_cores INTEGER,
  tensor_cores INTEGER,
  base_clock_mhz INTEGER,
  boost_clock_mhz INTEGER,
  memory_gb REAL NOT NULL CHECK (memory_gb > 0),
  memory_type TEXT NOT NULL,
  memory_bus_bit INTEGER NOT NULL CHECK (memory_bus_bit > 0),
  memory_bandwidth_gbps REAL,
  tdp_w INTEGER NOT NULL CHECK (tdp_w > 0),
  recommended_psu_w INTEGER,
  power_connectors TEXT,
  pcie_interface TEXT,
  outputs TEXT,
  length_mm INTEGER,
  slots REAL
);

-- 未来主板/内存/硬盘/电源/散热/机箱可使用通用属性表，避免改死主表。
CREATE TABLE IF NOT EXISTS hardware_attributes (
  hardware_id TEXT NOT NULL REFERENCES hardware(hardware_id) ON DELETE CASCADE,
  attr_key TEXT NOT NULL,
  attr_value TEXT NOT NULL,
  unit TEXT,
  source_id TEXT REFERENCES sources(source_id),
  PRIMARY KEY (hardware_id, attr_key)
);

CREATE TABLE IF NOT EXISTS benchmark_definitions (
  benchmark_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  test_item TEXT NOT NULL,
  metric TEXT NOT NULL,
  unit TEXT NOT NULL,
  test_version TEXT,
  score_direction TEXT NOT NULL DEFAULT 'higher'
    CHECK (score_direction IN ('higher','lower')),
  test_conditions TEXT,
  description TEXT,
  source_id TEXT REFERENCES sources(source_id)
);

CREATE TABLE IF NOT EXISTS benchmark_results (
  result_id INTEGER PRIMARY KEY AUTOINCREMENT,
  hardware_id TEXT NOT NULL REFERENCES hardware(hardware_id) ON DELETE CASCADE,
  benchmark_id TEXT NOT NULL REFERENCES benchmark_definitions(benchmark_id),
  score REAL NOT NULL,
  test_version TEXT NOT NULL,
  test_platform TEXT,
  conditions TEXT,
  source_id TEXT NOT NULL REFERENCES sources(source_id),
  collected_at TEXT NOT NULL,
  published_at TEXT,
  confidence TEXT NOT NULL CHECK (confidence IN ('high','medium','low')),
  result_type TEXT NOT NULL CHECK (result_type IN
    ('measured','public_benchmark','estimated','calculated')),
  is_test INTEGER NOT NULL DEFAULT 0 CHECK (is_test IN (0,1)),
  notes TEXT,
  UNIQUE (hardware_id, benchmark_id, test_version, test_platform, source_id)
);

CREATE INDEX IF NOT EXISTS idx_hardware_category ON hardware(category);
CREATE INDEX IF NOT EXISTS idx_hardware_model ON hardware(model);
CREATE INDEX IF NOT EXISTS idx_bench_hardware ON benchmark_results(hardware_id);
CREATE INDEX IF NOT EXISTS idx_bench_benchmark ON benchmark_results(benchmark_id);
CREATE INDEX IF NOT EXISTS idx_bench_version ON benchmark_results(benchmark_id, test_version);
