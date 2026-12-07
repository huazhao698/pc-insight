# -*- coding: utf-8 -*-
"""SQLite 初始化、版本管理与迁移（硬件数据库 V2）。

V2 在 V1 基础上增加：
- benchmark_definitions.test_version / score_direction / test_conditions
- benchmark_results.test_version
- 唯一键加入 test_version，允许同一基准的不同版本分别保存，不跨版本覆盖
"""
import os
import sqlite3
from datetime import datetime

SCHEMA_VERSION = 2
SCHEMA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")


def _schema_sql():
    with open(SCHEMA_FILE, "r", encoding="utf-8") as f:
        return f.read()


def connect(path, readonly=False):
    """打开数据库；readonly 使用 URI 只读模式，避免误写。"""
    if not os.path.exists(path):
        raise FileNotFoundError("硬件数据库不存在: %s" % path)
    if readonly:
        uri = "file:%s?mode=ro" % path.replace("\\", "/")
        conn = sqlite3.connect(uri, uri=True)
    else:
        conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _new_database(path):
    conn = sqlite3.connect(path)
    try:
        conn.executescript(_schema_sql())
        conn.execute(
            "INSERT OR REPLACE INTO schema_version(version, applied_at, description) VALUES(?,?,?)",
            (SCHEMA_VERSION, datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
             "V2 基准版本化 schema：测试版本、分数方向、测试条件、导入隔离"))
        conn.commit()
        return SCHEMA_VERSION
    finally:
        conn.close()


def init_db(path, reset=False):
    """幂等初始化；已有旧版时调用迁移，不丢数据。"""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    if reset and os.path.exists(path):
        os.remove(path)
    if os.path.exists(path) and schema_version(path) > 0:
        return migrate(path)
    return _new_database(path)


def schema_version(path):
    """返回版本号；无版本表返回 0。"""
    if not os.path.exists(path):
        return 0
    conn = sqlite3.connect(path)
    try:
        row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
        return int(row[0] or 0)
    except sqlite3.OperationalError:
        return 0
    finally:
        conn.close()


def _migrate_v1_to_v2(path):
    """V1 → V2：补基准版本字段并重建成绩表唯一键。"""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("BEGIN")
        cols = {r[1] for r in conn.execute("PRAGMA table_info(benchmark_definitions)")}
        if "test_version" not in cols:
            conn.execute("ALTER TABLE benchmark_definitions ADD COLUMN test_version TEXT")
        if "score_direction" not in cols:
            conn.execute("ALTER TABLE benchmark_definitions ADD COLUMN score_direction "
                         "TEXT NOT NULL DEFAULT 'higher'")
        if "test_conditions" not in cols:
            conn.execute("ALTER TABLE benchmark_definitions ADD COLUMN test_conditions TEXT")

        # 已有定义补上已知版本；无法确认的明确标为未固定，不猜具体版本号。
        conn.execute("UPDATE benchmark_definitions SET test_version='R23' "
                     "WHERE benchmark_id IN ('cb-r23-single','cb-r23-multi')")
        conn.execute("UPDATE benchmark_definitions SET test_version='6.x（未固定具体构建）' "
                     "WHERE benchmark_id IN ('gb6-single','gb6-multi')")
        conn.execute("UPDATE benchmark_definitions SET test_version='未固定（无正式成绩）' "
                     "WHERE test_version IS NULL AND benchmark_id IN "
                     "('3dmark-timespy-graphics','3dmark-steel-nomad')")

        conn.execute("ALTER TABLE benchmark_results RENAME TO benchmark_results_v1")
        conn.execute("""
        CREATE TABLE benchmark_results (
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
        )
        """)
        conn.execute("""
        INSERT INTO benchmark_results(result_id,hardware_id,benchmark_id,score,test_version,
          test_platform,conditions,source_id,collected_at,published_at,confidence,
          result_type,is_test,notes)
        SELECT result_id,hardware_id,benchmark_id,score,'not_recorded',test_platform,
          conditions,source_id,collected_at,published_at,confidence,result_type,is_test,notes
        FROM benchmark_results_v1
        """)
        conn.execute("DROP TABLE benchmark_results_v1")
        conn.execute("CREATE INDEX idx_bench_hardware ON benchmark_results(hardware_id)")
        conn.execute("CREATE INDEX idx_bench_benchmark ON benchmark_results(benchmark_id)")
        conn.execute("CREATE INDEX idx_bench_version ON benchmark_results(benchmark_id,test_version)")
        conn.execute(
            "INSERT OR REPLACE INTO schema_version(version,applied_at,description) VALUES(?,?,?)",
            (2, datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
             "V2 迁移：基准版本/方向/条件；成绩唯一键加入 test_version"))
        conn.execute("PRAGMA foreign_keys = ON")
        conn.commit()
        return 2
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def migrate(path):
    """把旧库升级到当前版本；版本过高拒绝打开。"""
    if not os.path.exists(path) or schema_version(path) == 0:
        return init_db(path)
    current = schema_version(path)
    if current > SCHEMA_VERSION:
        raise RuntimeError("数据库版本 %s 高于程序支持版本 %s" % (current, SCHEMA_VERSION))
    if current == 1:
        return _migrate_v1_to_v2(path)
    return current


def db_status(path):
    """返回可直接展示的状态字典。"""
    if not os.path.exists(path):
        return {"exists": False, "version": 0, "ok": False, "message": "数据库文件缺失"}
    try:
        ver = schema_version(path)
        conn = connect(path, readonly=True)
        try:
            n = conn.execute("SELECT COUNT(*) FROM hardware").fetchone()[0]
            b = conn.execute(
                "SELECT COUNT(*) FROM benchmark_results WHERE is_test=0").fetchone()[0]
        finally:
            conn.close()
        return {"exists": True, "version": ver, "ok": ver == SCHEMA_VERSION,
                "records": n, "benchmark_results": b,
                "message": "数据库正常" if ver == SCHEMA_VERSION else "版本不匹配"}
    except Exception as e:
        return {"exists": True, "version": 0, "ok": False, "message": "数据库打开失败: %s" % e}
