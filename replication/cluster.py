"""Start only a private, disposable PostgreSQL cluster. No user DSN is used."""

from contextlib import contextmanager
from pathlib import Path
from importlib.util import find_spec
import os, tempfile, subprocess, secrets, socket, psycopg


@contextmanager
def cluster():
    package = find_spec("pgserver")
    binpath = (
        Path(os.environ["BENCH_PGBIN"])
        if "BENCH_PGBIN" in os.environ
        else Path(package.origin).parent / "pginstall" / "bin"
    )

    def call(exe, *args):
        with (root / "ctl.log").open("ab") as stream:
            proc = subprocess.run(
                [str(binpath / (exe + (".exe" if os.name == "nt" else ""))), *map(str, args)],
                stdin=subprocess.DEVNULL,
                stdout=stream,
                stderr=subprocess.STDOUT,
            )
        if proc.returncode:
            raise RuntimeError((root / "ctl.log").read_text(encoding="utf8", errors="replace"))

    with tempfile.TemporaryDirectory(dir=os.environ.get("BENCH_TMP"), prefix="reservations-") as t:
        root = Path(t).resolve()
        data = root / "db"
        pw = root / "secret"
        log = root / "postgres.log"
        password = secrets.token_hex(24)
        pw.write_text(password, encoding="ascii")
        call(
            "initdb",
            "-D",
            data,
            "-U",
            "bench",
            "--no-locale",
            "-E",
            "UTF8",
            "--auth=scram-sha-256",
            "--pwfile",
            pw,
            "--no-sync",
        )
        pw.unlink()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        opts = f"-h 127.0.0.1 -p {port} -c shared_buffers=128MB -c jit=off -c max_parallel_workers_per_gather=0 -c autovacuum=off"
        try:
            call("pg_ctl", "-D", data, "-w", "-t", "30", "-o", opts, "-l", log, "start")
            cfg = dict(
                host="127.0.0.1",
                port=port,
                user="bench",
                password=password,
                dbname="postgres",
                sslmode="disable",
            )
            with psycopg.connect(**cfg, autocommit=True, prepare_threshold=None) as db:
                assert Path(db.execute("show data_directory").fetchone()[0]).samefile(data)
                yield db, cfg
        finally:
            if (data / "postmaster.pid").exists():
                call("pg_ctl", "-D", data, "-w", "-m", "fast", "stop")


if __name__ == "__main__":
    with cluster() as (db, cfg):
        print(db.execute("select version()").fetchone())
        print(
            db.execute(
                "select daterange(current_date,current_date,'[]') && %s::datemultirange",
                ("{[2026-01-01,2026-12-31]}",),
            ).fetchone()
        )
