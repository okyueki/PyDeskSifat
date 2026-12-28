"""Helper bersama untuk membaca file parquet opsional dan membuat kunci cache berbasis mtime+size."""
import polars as pl


def file_sig(path):
    if not path.exists():
        return None
    st = path.stat()
    return (st.st_mtime_ns, st.st_size)


def cache_key(folder, names, extra_paths=()):
    return tuple(file_sig(folder / f"{n}.parquet") for n in names) + tuple(
        file_sig(p) for p in extra_paths
    )


def read_opsional(path):
    return pl.read_parquet(path).to_dicts() if path.exists() else []
