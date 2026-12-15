import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import sqlalchemy as sa

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
SEED_SCRIPT = REPO_ROOT / "scripts" / "dev_seed.py"


def _run_seed(db_url: str, *args: str, env_extra: dict | None = None):
    env = {
        **os.environ,
        "INDUHUB_DATABASE_URL": db_url,
        "INDUHUB_ADMIN_PASSWORD": "admin-test-pass",
        **(env_extra or {}),
    }
    return subprocess.run(
        [sys.executable, str(SEED_SCRIPT), *args],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def test_seed_imports_without_touching_the_database():
    spec = importlib.util.spec_from_file_location("dev_seed_smoke", SEED_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert callable(module.main)
    assert module.DEFAULT_TENANT_CODE == "default"


def test_seed_creates_default_tenant_and_platform_admin(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'seed.db'}"

    result = _run_seed(
        db_url,
        "--platform-username",
        "root",
        "--platform-password",
        "platform-secret",
    )

    assert result.returncode == 0, result.stderr
    assert "platform-secret" not in result.stdout + result.stderr
    assert "admin-test-pass" not in result.stdout + result.stderr

    engine = sa.create_engine(db_url)
    with engine.connect() as conn:
        tenant_id, tenant_code = conn.execute(
            sa.text("SELECT id, code FROM tenant")
        ).one()
        assert tenant_code == "default"
        assert tenant_id == 1

        admin_tenant_id = conn.execute(
            sa.text("SELECT tenant_id FROM user WHERE username = 'admin'")
        ).scalar()
        assert admin_tenant_id == tenant_id

        platform_tenant_id = conn.execute(
            sa.text("SELECT tenant_id FROM user WHERE username = 'root'")
        ).scalar()
        assert platform_tenant_id is None

        platform_role = conn.execute(
            sa.text(
                "SELECT id, tenant_id FROM role WHERE code = 'platform_admin'"
            )
        ).one()
        assert platform_role.tenant_id is None

        platform_scope = conn.execute(
            sa.text(
                "SELECT scope_type, scope_id, tenant_id FROM user_role "
                "WHERE user_id = (SELECT id FROM user WHERE username = 'root')"
            )
        ).one()
        assert platform_scope.scope_type == "platform"
        assert platform_scope.scope_id is None
        assert platform_scope.tenant_id is None

        tenant_scope = conn.execute(
            sa.text(
                "SELECT scope_type, scope_id FROM user_role "
                "WHERE user_id = (SELECT id FROM user WHERE username = 'admin')"
            )
        ).one()
        assert tenant_scope.scope_type == "tenant"
        assert tenant_scope.scope_id == tenant_id


def test_seed_rejects_half_a_platform_credential(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'seed.db'}"

    result = _run_seed(db_url, "--platform-username", "root")

    assert result.returncode != 0
    assert "must be provided together" in result.stderr
