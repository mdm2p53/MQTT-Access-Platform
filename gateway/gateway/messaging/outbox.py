"""SQLite 可靠发送队列和远程命令重放记录。"""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
from pathlib import Path
from typing import Iterable

from gateway.domain import OutboxMessage, OutboxRecord


LOGGER = logging.getLogger(__name__)


class OutboxStore:
    """用一个加锁连接保存待发消息；数据库文件始终位于新项目 runtime。"""

    def __init__(self, database_path: Path | str) -> None:
        self._database_path = database_path
        if str(database_path) != ":memory:":
            Path(database_path).parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(
            str(database_path),
            timeout=5,
            check_same_thread=False,
        )
        self._connection.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._create_schema()

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def enqueue(self, message: OutboxMessage) -> bool:
        return self.enqueue_many((message,)) > 0

    def enqueue_many(self, messages: Iterable[OutboxMessage]) -> int:
        rows = tuple(messages)
        if not rows:
            return 0
        with self._lock, self._connection:
            before = self._connection.total_changes
            self._connection.executemany(
                """
                INSERT OR IGNORE INTO outbox
                    (topic, payload, message_key, created_at, state, attempts, available_at)
                VALUES (?, ?, ?, ?, 'pending', 0, ?)
                """,
                [
                    (
                        item.topic,
                        item.payload,
                        item.message_key,
                        time.time(),
                        time.time(),
                    )
                    for item in rows
                ],
            )
            return self._connection.total_changes - before

    def next_pending(self) -> OutboxRecord | None:
        with self._lock:
            row = self._connection.execute(
                """
                SELECT id, topic, payload, message_key, attempts
                FROM outbox
                WHERE state = 'pending' AND available_at <= ?
                ORDER BY id
                LIMIT 1
                """,
                (time.time(),),
            ).fetchone()
        if row is None:
            return None
        return OutboxRecord(
            record_id=int(row["id"]),
            topic=str(row["topic"]),
            payload=bytes(row["payload"]),
            message_key=str(row["message_key"]),
            attempts=int(row["attempts"]),
        )

    def mark_sent(self, record_id: int) -> None:
        with self._lock, self._connection:
            self._connection.execute(
                "UPDATE outbox SET state='sent', sent_at=? WHERE id=?",
                (time.time(), record_id),
            )

    def mark_retry(self, record: OutboxRecord, error: str) -> None:
        delay = min(60.0, float(2 ** min(record.attempts, 6)))
        with self._lock, self._connection:
            self._connection.execute(
                """
                UPDATE outbox
                SET attempts=attempts+1, last_error=?, available_at=?
                WHERE id=?
                """,
                (error[:500], time.time() + delay, record.record_id),
            )

    def pending_count(self) -> int:
        with self._lock:
            row = self._connection.execute(
                "SELECT COUNT(*) AS count FROM outbox WHERE state='pending'"
            ).fetchone()
        return int(row["count"])

    def command_result(self, command_id: str) -> bytes | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT result_payload FROM processed_command WHERE command_id=?",
                (command_id,),
            ).fetchone()
        return None if row is None else bytes(row["result_payload"])

    def remember_command(self, command_id: str, result_payload: bytes) -> None:
        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT OR REPLACE INTO processed_command
                    (command_id, processed_at, result_payload)
                VALUES (?, ?, ?)
                """,
                (command_id, time.time(), result_payload),
            )

    def purge(self) -> None:
        now = time.time()
        with self._lock, self._connection:
            self._connection.execute(
                "DELETE FROM outbox WHERE state='sent' AND sent_at < ?",
                (now - 24 * 3600,),
            )
            self._connection.execute(
                "DELETE FROM processed_command WHERE processed_at < ?",
                (now - 7 * 24 * 3600,),
            )

    def _create_schema(self) -> None:
        with self._lock, self._connection:
            self._connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS outbox (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    topic TEXT NOT NULL,
                    payload BLOB NOT NULL,
                    message_key TEXT NOT NULL UNIQUE,
                    created_at REAL NOT NULL,
                    state TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT,
                    available_at REAL NOT NULL,
                    sent_at REAL
                );
                CREATE INDEX IF NOT EXISTS idx_outbox_pending
                    ON outbox(state, available_at, id);
                CREATE TABLE IF NOT EXISTS processed_command (
                    command_id TEXT PRIMARY KEY,
                    processed_at REAL NOT NULL,
                    result_payload BLOB NOT NULL
                );
                """
            )


class OutboxPublisher:
    """以最多每秒十条的速度把 Outbox 交给 Paho 网络循环。"""

    def __init__(self, store: OutboxStore, mqtt_gateway: object) -> None:
        self._store = store
        self._mqtt_gateway = mqtt_gateway
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="mqtt-outbox",
            daemon=True,
        )
        self._thread.start()

    def stop(self, drain_seconds: float = 2.0) -> None:
        deadline = time.monotonic() + drain_seconds
        while (
            self._store.pending_count() > 0
            and time.monotonic() < deadline
            and self._mqtt_gateway.connected
        ):
            time.sleep(0.05)
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=3)

    def _run(self) -> None:
        last_publish = 0.0
        while not self._stop_event.is_set():
            if not self._mqtt_gateway.connected:
                self._stop_event.wait(0.5)
                continue
            record = self._store.next_pending()
            if record is None:
                self._stop_event.wait(0.2)
                continue
            interval_remaining = 0.1 - (time.monotonic() - last_publish)
            if interval_remaining > 0:
                self._stop_event.wait(interval_remaining)
            try:
                self._mqtt_gateway.publish(record.topic, record.payload)
                self._store.mark_sent(record.record_id)
                last_publish = time.monotonic()
            except Exception as exception:
                LOGGER.warning(
                    "Outbox 发布失败，messageKey=%s，原因=%s",
                    record.message_key,
                    exception,
                )
                self._store.mark_retry(record, str(exception))
                self._stop_event.wait(0.5)
