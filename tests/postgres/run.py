"""Run from the repository root with Python 3.12, requirements.txt and local Docker.

    python tests/postgres/run.py

The runner owns a fresh postgres:18.6-alpine container, a random database and
a loopback-only port. No existing database URL, Compose volumes or .env files
are used. Cleanup removes the container and its anonymous volumes, including
on test failure. After a forced kill, remove the printed container name with
docker rm -fv. The ordinary SQLite test discovery excludes this suite.
"""
import os
import secrets
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import psycopg2


def run():
    name = "mm12-" + secrets.token_hex(8)
    database = name.replace("-", "_")
    password = secrets.token_hex(24)
    print("Disposable PostgreSQL container", name, flush=True)
    subprocess.run(
        ["docker", "run", "--rm", "-d", "--name", name, "-p", "127.0.0.1::5432",
         "-e", "POSTGRES_PASSWORD", "-e", "POSTGRES_DB", "postgres:18.6-alpine"],
        env={**os.environ, "POSTGRES_PASSWORD": password, "POSTGRES_DB": database},
        check=True, stdout=subprocess.DEVNULL,
    )
    try:
        address = subprocess.check_output(["docker", "port", name, "5432/tcp"], text=True).strip()
        host, port = address.split(":")
        if host != "127.0.0.1" or not port.isdigit():
            raise RuntimeError("Expected a private loopback port")
        url = f"postgresql+psycopg2://postgres:{password}@{address}/{database}"
        deadline = time.monotonic() + 45
        while True:
            try:
                connection = psycopg2.connect(host=host, port=port, dbname=database,
                                              user="postgres", password=password, connect_timeout=2)
                break
            except psycopg2.OperationalError:
                if time.monotonic() >= deadline:
                    raise RuntimeError("Disposable database did not start") from None
                time.sleep(0.25)
        try:
            if connection.server_version != 180006:
                raise RuntimeError("Expected PostgreSQL 18.6")
        finally:
            connection.close()
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        with patch.dict(os.environ, {"DATABASE_URL": url, "APP_ENV": "testing",
                                    "JWT_SECRET": "mm12-disposable-only"}, clear=True):
            with patch("dotenv.load_dotenv", return_value=False):
                import checks
                return unittest.main(module=checks, verbosity=2, exit=False).result.wasSuccessful()
    finally:
        subprocess.run(["docker", "rm", "-fv", name], check=True, stdout=subprocess.DEVNULL)
        print("Removed", name, flush=True)


if __name__ == "__main__":
    sys.exit(0 if run() else 1)
