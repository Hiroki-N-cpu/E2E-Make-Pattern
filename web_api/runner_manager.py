"""Subprocess execution manager for launching and cancelling main_routine.py runs."""

import os
from pathlib import Path
import subprocess
import sys
import threading
from typing import Dict, List, Optional

import db


class RunConflictError(Exception):
    """Raised when attempting to start a run while another run is active."""

    def __init__(self, active_run_id: int):
        self.active_run_id = active_run_id
        super().__init__(f"Run #{active_run_id} is already running")


class RunnerManager:
    """Manages a single active main_routine.py subprocess without shell=True."""

    def __init__(
        self,
        workspace_root: Optional[Path] = None,
        artifacts_dir: Optional[Path] = None,
    ):
        self.workspace_root = Path(workspace_root) if workspace_root else db.WORKSPACE_ROOT
        self.artifacts_dir = Path(artifacts_dir) if artifacts_dir else db.ARTIFACTS_DIR
        self._lock = threading.Lock()
        self._active_run_id: Optional[int] = None
        self._active_proc: Optional[subprocess.Popen] = None
        self._cancel_requested: bool = False

    @property
    def active_run_id(self) -> Optional[int]:
        with self._lock:
            if self._active_proc is not None and self._active_proc.poll() is None:
                return self._active_run_id
            return None

    def start_run(
        self,
        run_id: int,
        scenario_path: Path,
        *,
        case_ids: Optional[List[str]] = None,
        only: Optional[Dict[str, str]] = None,
        db_url: Optional[str] = None,
    ) -> None:
        argv = [
            sys.executable,
            str(self.workspace_root / "main_routine.py"),
            str(scenario_path),
            "--run-id",
            str(run_id),
        ]
        for cid in case_ids or []:
            argv.extend(["--case", str(cid)])
        for key, val in (only or {}).items():
            argv.extend(["--only", f"{key}={val}"])
        if db_url:
            argv.extend(["--db-url", db_url])

        log_path = db.get_run_log_path(run_id, artifacts_dir=self.artifacts_dir)
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"

        with self._lock:
            if self._active_proc is not None and self._active_proc.poll() is None:
                raise RunConflictError(self._active_run_id or 0)

            log_file = open(log_path, "w", encoding="utf-8")
            try:
                proc = subprocess.Popen(
                    argv,
                    cwd=str(self.workspace_root),
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                    env=env,
                )
            except Exception:
                log_file.close()
                raise

            self._active_run_id = run_id
            self._active_proc = proc
            self._cancel_requested = False

        watcher = threading.Thread(
            target=self._watch_process,
            args=(run_id, proc, log_file, db_url),
            daemon=True,
        )
        watcher.start()

    def _watch_process(
        self,
        run_id: int,
        proc: subprocess.Popen,
        log_file,
        db_url: Optional[str],
    ) -> None:
        rc = -1
        try:
            rc = proc.wait()
        finally:
            try:
                log_file.close()
            except Exception:
                pass

            with self._lock:
                cancelled = self._cancel_requested
                if self._active_proc is proc:
                    self._active_run_id = None
                    self._active_proc = None
                    self._cancel_requested = False

            try:
                _, session_factory = db.init_db(db_url)
                with session_factory() as session:
                    run_row = session.get(db.TestRun, run_id)
                    if run_row is not None and run_row.status in ("running", "pending"):
                        run_row.status = "cancelled" if cancelled else "error"
                        if not cancelled:
                            run_row.error_message = (
                                run_row.error_message
                                or f"Runner process exited unexpectedly with code {rc}"
                            )
                        run_row.finished_at = db.utc_now()
                        if run_row.started_at and run_row.finished_at:
                            run_row.duration_ms = int(
                                (run_row.finished_at - run_row.started_at).total_seconds() * 1000
                            )
                        for cr in run_row.cases:
                            if cr.status in ("pending", "running"):
                                cr.status = "skipped"
                        session.commit()
            except Exception:
                pass

    def cancel_run(self, run_id: int, db_url: Optional[str] = None) -> bool:
        with self._lock:
            if (
                run_id != self._active_run_id
                or self._active_proc is None
                or self._active_proc.poll() is not None
            ):
                return False
            self._cancel_requested = True
            proc = self._active_proc

        try:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
        except Exception:
            pass

        _, session_factory = db.init_db(db_url)
        with session_factory() as session:
            run_row = session.get(db.TestRun, run_id)
            if run_row is not None and run_row.status in ("running", "pending"):
                run_row.status = "cancelled"
                run_row.finished_at = db.utc_now()
                if run_row.started_at and run_row.finished_at:
                    run_row.duration_ms = int(
                        (run_row.finished_at - run_row.started_at).total_seconds() * 1000
                    )
                for cr in run_row.cases:
                    if cr.status in ("pending", "running"):
                        cr.status = "skipped"
                session.commit()
        return True
