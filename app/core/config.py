import importlib.util, os, pkgutil
from pathlib import Path
from app import modules

DATA = Path(os.getenv("DATA_DIR", "data"))

def load(part):
    """Ambil app.modules.<nama>.<part> dari setiap modul."""
    for m in pkgutil.iter_modules(modules.__path__):
        path = f"app.modules.{m.name}.{part}"
        # Modul seperti SDM membaca hasil integrasi dan tidak punya ekstraktor sendiri.
        if part == "etl" and importlib.util.find_spec(path) is None:
            continue
        yield m.name, importlib.import_module(path)
