"""Test fixtures: each test gets a throwaway copy of the dbt project.

The tests drive the real pipeline - the loader, `dbt build`, the snapshot - in a
temporary directory with its own DuckDB file. Nothing is mocked, because the
things worth testing here (snapshot windows, point-in-time joins, rebuild
equivalence) only exist inside dbt.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[1]
DBT = shutil.which("dbt") or str(Path.home() / ".local" / "bin" / "dbt")
BATCH_TIMES = {1: "2026-11-02T02:00:00", 2: "2026-12-06T02:00:00", 3: "2026-12-16T02:00:00"}
IGNORE = shutil.ignore_patterns("warehouse", "target", "logs", "data", "__pycache__",
                                ".git", ".pytest_cache", "*.duckdb", "integration_tests")


class Project:
    def __init__(self, root: Path):
        self.root = root
        self.db = root / "warehouse" / "retail.duckdb"
        self.env = {
            **os.environ,
            "DBT_PROFILES_DIR": str(root),
            "DUCKDB_PATH": str(self.db),
        }

    def run(self, cmd: list[str], check: bool = True,
            env_extra: dict | None = None) -> subprocess.CompletedProcess:
        env = {**self.env, **(env_extra or {})}
        result = subprocess.run([str(c) for c in cmd], cwd=self.root, env=env,
                                capture_output=True, text=True)
        if check and result.returncode != 0:
            raise AssertionError(
                f"command failed ({result.returncode}): {' '.join(map(str, cmd))}\n"
                f"{result.stdout[-3000:]}\n{result.stderr[-3000:]}")
        return result

    def load(self, batch: int) -> None:
        self.run([sys.executable, "scripts/load_raw.py", "--batch", str(batch),
                  "--loaded-at", BATCH_TIMES[batch]])

    def dbt(self, *args: str, check: bool = True,
            env_extra: dict | None = None) -> subprocess.CompletedProcess:
        return self.run([DBT, *args], check=check, env_extra=env_extra)

    def build(self) -> subprocess.CompletedProcess:
        return self.dbt("build")

    def q(self, sql: str) -> list[tuple]:
        con = duckdb.connect(str(self.db), read_only=True)
        try:
            return con.execute(sql).fetchall()
        finally:
            con.close()

    def execute(self, sql: str) -> None:
        con = duckdb.connect(str(self.db))
        try:
            con.execute(sql)
        finally:
            con.close()

    def checksum(self, relation: str) -> tuple:
        con = duckdb.connect(str(self.db), read_only=True)
        try:
            cols = [r[0] for r in con.execute(
                "select column_name from information_schema.columns "
                "where table_schema || '.' || table_name = ? order by ordinal_position",
                [relation]).fetchall()]
            return con.execute(
                f"select count(*), sum(hash({', '.join(cols)})) from {relation}").fetchone()
        finally:
            con.close()


def _make_project(dest: Path) -> Project:
    shutil.copytree(ROOT, dest, ignore=IGNORE)
    project = Project(dest)
    project.run([sys.executable, "scripts/generate_data.py", "--out", "data/raw"])
    return project


@pytest.fixture(scope="session")
def built(tmp_path_factory) -> Project:
    """A project that has run all three load batches through the full build."""
    project = _make_project(tmp_path_factory.mktemp("built") / "proj")
    for batch in (1, 2, 3):
        project.load(batch)
        project.build()
    return project


@pytest.fixture
def fresh(tmp_path) -> Project:
    """An empty project: no loads applied yet."""
    return _make_project(tmp_path / "proj")
