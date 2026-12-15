import subprocess
import sys
from pathlib import Path


def test_app_import_registers_every_model():
    backend = Path(__file__).resolve().parents[1]
    code = (
        "import induhub.main;"
        "from induhub.core.db import Base;"
        "tables=set(Base.metadata.tables);"
        "missing={'tenant','site','asset','product','device','point','reading','audit_event'}-tables;"
        "assert not missing, missing"
    )
    subprocess.run([sys.executable, "-c", code], cwd=backend, check=True)
