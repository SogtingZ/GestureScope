"""SQLite metadata and append-only compressed recordings."""

from __future__ import annotations

from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any, Iterable
import uuid


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _loads(value: Any, fallback: Any) -> Any:
    if value is None or value == "":
        return fallback
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return fallback


class Storage:
    def __init__(self, data_dir: str | Path) -> None:
        self.data_dir = Path(data_dir).expanduser().resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.recordings_dir = self.data_dir / "recordings"
        self.recordings_dir.mkdir(exist_ok=True)
        self.db_path = self.data_dir / "gesture_scope.sqlite3"
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                source TEXT NOT NULL,
                is_simulated INTEGER NOT NULL DEFAULT 0,
                scenario TEXT,
                port TEXT,
                status TEXT NOT NULL,
                protocol TEXT,
                firmware_version TEXT,
                build_id TEXT,
                config_json TEXT,
                notes TEXT,
                summary_json TEXT
            );
            CREATE TABLE IF NOT EXISTS trials (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                expected TEXT NOT NULL,
                start_ms REAL NOT NULL,
                end_ms REAL,
                material TEXT NOT NULL DEFAULT '',
                thickness_mm REAL,
                hand TEXT NOT NULL DEFAULT '',
                distance_cm REAL,
                region TEXT NOT NULL DEFAULT '',
                hid_result TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                revision INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_trials_session ON trials(session_id);
            CREATE TABLE IF NOT EXISTS trial_revisions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trial_id TEXT NOT NULL,
                revision INTEGER NOT NULL,
                snapshot_json TEXT NOT NULL,
                replaced_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ai_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                evidence_json TEXT,
                created_at TEXT NOT NULL
            );
            """
        )
        self._conn.commit()

    # ------------------------------ sessions ------------------------------
    def create_session(
        self,
        *,
        source: str,
        is_simulated: bool,
        scenario: str | None = None,
        port: str | None = None,
        protocol: str | None = None,
    ) -> dict[str, Any]:
        session_id = new_id("ses")
        started = utc_now()
        with self._lock:
            self._conn.execute(
                """INSERT INTO sessions
                (id, started_at, source, is_simulated, scenario, port, status, protocol)
                VALUES (?, ?, ?, ?, ?, ?, 'live', ?)""",
                (session_id, started, source, int(is_simulated), scenario, port, protocol),
            )
            self._conn.commit()
        recording = self.recordings_dir / session_id / "frames.jsonl.gz"
        recording.parent.mkdir(parents=True, exist_ok=True)
        return {
            "id": session_id,
            "started_at": started,
            "source": source,
            "is_simulated": is_simulated,
            "scenario": scenario,
            "port": port,
            "status": "live",
            "protocol": protocol,
            "recording_path": str(recording),
        }

    def update_session(self, session_id: str, **fields: Any) -> None:
        allowed = {
            "ended_at",
            "status",
            "protocol",
            "firmware_version",
            "build_id",
            "config_json",
            "notes",
            "summary_json",
        }
        assignments: list[str] = []
        values: list[Any] = []
        for key, value in fields.items():
            if key not in allowed:
                continue
            assignments.append(f"{key}=?")
            values.append(_dumps(value) if key in ("config_json", "summary_json") else value)
        if not assignments:
            return
        values.append(session_id)
        with self._lock:
            self._conn.execute(f"UPDATE sessions SET {', '.join(assignments)} WHERE id=?", values)
            self._conn.commit()

    def finish_session(self, session_id: str, summary: dict[str, Any], status: str = "finished") -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET ended_at=?, status=?, summary_json=? WHERE id=?",
                (utc_now(), status, _dumps(summary), session_id),
            )
            self._conn.commit()

    @staticmethod
    def _session_row(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["is_simulated"] = bool(item["is_simulated"])
        item["config"] = _loads(item.pop("config_json", None), {})
        item["summary"] = _loads(item.pop("summary_json", None), {})
        return item

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        return self._session_row(row) if row else None

    def list_sessions(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM sessions ORDER BY started_at DESC LIMIT ?", (max(1, min(limit, 500)),)
            ).fetchall()
        return [self._session_row(row) for row in rows]

    def mark_interrupted_sessions(self) -> None:
        with self._lock:
            rows = self._conn.execute("SELECT id FROM sessions WHERE status='live'").fetchall()
            for row in rows:
                self._conn.execute(
                    "UPDATE sessions SET status='interrupted', ended_at=? WHERE id=? AND status='live'",
                    (utc_now(), row["id"]),
                )
            self._conn.commit()

    def recording_path(self, session_id: str) -> Path:
        return self.recordings_dir / session_id / "frames.jsonl.gz"

    # ------------------------------- trials -------------------------------
    @staticmethod
    def _trial_row(row: sqlite3.Row) -> dict[str, Any]:
        return dict(row)

    def create_trial(
        self,
        *,
        session_id: str,
        expected: str,
        start_ms: float,
        end_ms: float | None = None,
        material: str = "",
        thickness_mm: float | None = None,
        hand: str = "",
        distance_cm: float | None = None,
        region: str = "",
        hid_result: str = "",
        notes: str = "",
        status: str | None = None,
    ) -> dict[str, Any]:
        trial_id = new_id("tr")
        now = utc_now()
        state = status or ("active" if end_ms is None else "completed")
        with self._lock:
            self._conn.execute(
                """INSERT INTO trials
                (id, session_id, expected, start_ms, end_ms, material, thickness_mm, hand,
                 distance_cm, region, hid_result, notes, status, revision, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)""",
                (
                    trial_id,
                    session_id,
                    expected,
                    start_ms,
                    end_ms,
                    material,
                    thickness_mm,
                    hand,
                    distance_cm,
                    region,
                    hid_result,
                    notes,
                    state,
                    now,
                    now,
                ),
            )
            self._conn.commit()
        return self.get_trial(trial_id)  # type: ignore[return-value]

    def get_trial(self, trial_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM trials WHERE id=?", (trial_id,)).fetchone()
        return self._trial_row(row) if row else None

    def list_trials(self, session_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM trials WHERE session_id=? ORDER BY start_ms ASC, created_at ASC",
                (session_id,),
            ).fetchall()
        return [self._trial_row(row) for row in rows]

    def update_trial(self, trial_id: str, changes: dict[str, Any], *, revise: bool = True) -> dict[str, Any] | None:
        allowed = {
            "expected",
            "start_ms",
            "end_ms",
            "material",
            "thickness_mm",
            "hand",
            "distance_cm",
            "region",
            "hid_result",
            "notes",
            "status",
        }
        clean = {key: value for key, value in changes.items() if key in allowed}
        if not clean:
            return self.get_trial(trial_id)
        with self._lock:
            old = self._conn.execute("SELECT * FROM trials WHERE id=?", (trial_id,)).fetchone()
            if not old:
                return None
            revision = int(old["revision"])
            if revise:
                revision += 1
                self._conn.execute(
                    "INSERT INTO trial_revisions(trial_id, revision, snapshot_json, replaced_at) VALUES (?, ?, ?, ?)",
                    (trial_id, int(old["revision"]), _dumps(dict(old)), utc_now()),
                )
                clean["revision"] = revision
            clean["updated_at"] = utc_now()
            assignments = [f"{key}=?" for key in clean]
            self._conn.execute(
                f"UPDATE trials SET {', '.join(assignments)} WHERE id=?",
                [*clean.values(), trial_id],
            )
            self._conn.commit()
        return self.get_trial(trial_id)

    def trial_revisions(self, trial_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT revision, snapshot_json, replaced_at FROM trial_revisions WHERE trial_id=? ORDER BY id",
                (trial_id,),
            ).fetchall()
        return [
            {
                "revision": row["revision"],
                "snapshot": _loads(row["snapshot_json"], {}),
                "replaced_at": row["replaced_at"],
            }
            for row in rows
        ]

    # ------------------------------ settings ------------------------------
    def set_setting(self, key: str, value: Any) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO settings(key, value_json) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json",
                (key, _dumps(value)),
            )
            self._conn.commit()

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self._lock:
            row = self._conn.execute("SELECT value_json FROM settings WHERE key=?", (key,)).fetchone()
        return _loads(row["value_json"], default) if row else default

    # ---------------------------- AI messages -----------------------------
    def add_ai_message(
        self,
        session_id: str | None,
        role: str,
        content: str,
        evidence: Any = None,
    ) -> dict[str, Any]:
        with self._lock:
            cursor = self._conn.execute(
                "INSERT INTO ai_messages(session_id, role, content, evidence_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (session_id, role, content, _dumps(evidence) if evidence is not None else None, utc_now()),
            )
            self._conn.commit()
            message_id = int(cursor.lastrowid)
        return {
            "id": message_id,
            "session_id": session_id,
            "role": role,
            "content": content,
            "evidence": evidence,
            "created_at": utc_now(),
        }

    def list_ai_messages(self, session_id: str | None, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            if session_id:
                rows = self._conn.execute(
                    "SELECT * FROM ai_messages WHERE session_id=? ORDER BY id DESC LIMIT ?",
                    (session_id, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM ai_messages ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
        output = []
        for row in reversed(rows):
            item = dict(row)
            item["evidence"] = _loads(item.pop("evidence_json", None), None)
            output.append(item)
        return output

    def clear_ai_messages(self, session_id: str | None = None) -> None:
        with self._lock:
            if session_id:
                self._conn.execute("DELETE FROM ai_messages WHERE session_id=?", (session_id,))
            else:
                self._conn.execute("DELETE FROM ai_messages")
            self._conn.commit()


class SessionRecorder:
    """Append-only gzip JSONL writer. One active session at a time."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._handle = gzip.open(self.path, "at", encoding="utf-8", newline="\n")
        self.closed = False

    def append(self, record: dict[str, Any]) -> None:
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            if self.closed:
                return
            self._handle.write(line + "\n")
            self._handle.flush()

    def close(self) -> None:
        with self._lock:
            if self.closed:
                return
            self.closed = True
            self._handle.close()


def load_recording(path: str | Path) -> tuple[list[dict[str, Any]], int]:
    """Read a recording, retaining every complete record before a damaged tail."""
    records: list[dict[str, Any]] = []
    skipped = 0
    target = Path(path)
    if not target.exists():
        return records, skipped
    try:
        with gzip.open(target, "rt", encoding="utf-8") as handle:
            for line in handle:
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    skipped += 1
                    continue
                if isinstance(item, dict):
                    records.append(item)
                else:
                    skipped += 1
    except (EOFError, OSError):
        skipped += 1
    return records, skipped

