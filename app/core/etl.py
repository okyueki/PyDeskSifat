import json, logging, os, time
from datetime import date, datetime
import polars as pl
import pymysql
from app.core.config import DATA, load

def connect(user=None, password=None):
    return pymysql.connect(
        host=os.environ["DB_HOST"], port=int(os.getenv("DB_PORT", "3306")),
        user=user or os.environ["DB_USER"], password=password or os.environ["DB_PASS"],
        database=os.environ["DB_NAME"], cursorclass=pymysql.cursors.DictCursor)

def query(conn, sql, args=None):
    with conn.cursor() as c:
        c.execute(sql, args)
        return c.fetchall()

def safe_query(conn, sql, args=None, status=None, label=""):
    """SELECT aman yang mencatat status/error per tabel agar kegagalan SQL tidak diam-diam jadi 0."""
    try:
        rows = query(conn, sql, args)
        if status is not None and label:
            status[label] = {"ok": True, "rows": len(rows)}
        return rows
    except Exception as exc:
        logging.warning("ETL query %s gagal: %s", label or "unknown", exc)
        if status is not None and label:
            status[label] = {"ok": False, "rows": 0, "error": str(exc)[:200]}
        return []

def save_status(folder, status):
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / "etl_status.tmp"
    payload = {"updated": datetime.now().isoformat(timespec="seconds"), "tables": status}
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, folder / "etl_status.json")

def read_etl_errors(folder):
    path = folder / "etl_status.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [
            {"table": k, "error": v.get("error", "Gagal query")}
            for k, v in (data.get("tables") or {}).items()
            if not v.get("ok", True)
        ]
    except Exception:
        return []

def tanggal_khanza(value):
    """PyMySQL mengembalikan tanggal nol MySQL sebagai teks."""
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.split(" ", 1)[0])
        except ValueError:
            return None
    return value


def save(folder, name, rows, schema):
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f"{name}.tmp"
    pl.DataFrame(rows, schema=schema, orient="row").write_parquet(tmp)
    os.replace(tmp, folder / f"{name}.parquet")

def run():
    days = int(os.getenv("ETL_DAYS", "35"))
    for name, mod in load("etl"):
        try:
            conn = connect()
            try:
                mod.extract(conn, DATA / name, days)
            finally:
                conn.close()
            logging.info("ETL %s selesai", name)
        except Exception:
            logging.exception("ETL %s gagal, data lama tetap dipakai", name)

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    while True:
        run()
        time.sleep(int(os.getenv("ETL_MINUTES", "60")) * 60)
