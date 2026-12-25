from __future__ import annotations

import argparse
import asyncio
import hashlib
import html
import json
import os
import re
import shutil
import sqlite3
import tempfile
import time
import uuid
import zipfile
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import mineru
import psutil
import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from latex2mathml.converter import convert as latex_to_mathml
from markdown_it import MarkdownIt
from mineru.parser.api_client import MinerUApiParser
from PIL import Image


APP_ROOT = Path(__file__).resolve().parents[1]
STATIC_DIR = Path(__file__).resolve().parent / "static"
DATA_DIR = APP_ROOT / "data" / "task-center"
DB_PATH = DATA_DIR / "tasks.db"
OUTPUT_ROOT = APP_ROOT / "output"
SOURCE_ROOT = DATA_DIR / "sources"
IMAGE_UPLOAD_ROOT = DATA_DIR / "image-uploads"
LOG_PATH = APP_ROOT / "logs" / "webui.err.log"
WEBUI_URL_FILE = APP_ROOT / "run" / "mineru.url"
HARDWARE_STATUS_FILE = APP_ROOT / "run" / "hardware-status.json"

POLL_INTERVAL_SECONDS = 2.0
TERMINAL_STATUSES = {"completed", "partial", "failed", "canceled"}
ACTIVE_STATUSES = {"queued", "running"}
IMAGE_SUFFIXES = {".bmp", ".gif", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}
MAX_IMAGE_BYTES = 200 * 1024 * 1024

api_base: str | None = None
last_sync_error: str | None = None
last_sync_at: str | None = None
reader_cache: dict[str, tuple[int, str]] = {}


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def read_hardware_status() -> dict[str, Any]:
    """读取启动阶段写入的硬件配置与加速状态，不执行额外探测。"""
    if not HARDWARE_STATUS_FILE.is_file():
        return {"state": "unavailable", "message": "硬件状态尚未生成，请重新启动 MinerU。"}
    try:
        value = json.loads(HARDWARE_STATUS_FILE.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"state": "error", "message": f"硬件状态文件无法读取：{exc}"}
    return value if isinstance(value, dict) else {"state": "error", "message": "硬件状态格式无效"}


def connect() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA busy_timeout=15000")
    return connection


def init_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    with connect() as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                job_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                tier TEXT,
                created_at TEXT,
                started_at TEXT,
                finished_at TEXT,
                file_id TEXT,
                file_name TEXT,
                page_range TEXT,
                file_status TEXT,
                progress_completed INTEGER NOT NULL DEFAULT 0,
                progress_total INTEGER NOT NULL DEFAULT 0,
                error TEXT,
                current_window TEXT,
                current_activity TEXT,
                current_percent REAL,
                last_seen_at TEXT,
                output_dir TEXT,
                output_zip TEXT,
                downloaded_at TEXT,
                hidden INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        columns = {
            row["name"]
            for row in db.execute("PRAGMA table_info(tasks)").fetchall()
        }
        if "source_path" not in columns:
            db.execute("ALTER TABLE tasks ADD COLUMN source_path TEXT")
        if "gradio_run_id" not in columns:
            db.execute("ALTER TABLE tasks ADD COLUMN gradio_run_id TEXT")
        db.execute("CREATE INDEX IF NOT EXISTS idx_tasks_created_at ON tasks(created_at)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status)")


def discover_api_base() -> str | None:
    global api_base
    if api_base:
        try:
            response = httpx.get(f"{api_base}/v1/health", timeout=1.0, trust_env=False)
            if response.status_code == 200 and response.json().get("status") == "ok":
                return api_base
        except Exception:
            api_base = None

    project_root = str(APP_ROOT).lower()
    project_pids: set[int] = set()
    for process in psutil.process_iter(["pid", "exe"]):
        try:
            executable = (process.info.get("exe") or "").lower()
            if executable.startswith(project_root):
                project_pids.add(int(process.info["pid"]))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    try:
        listeners = {
            (int(connection.laddr.port), int(connection.pid))
            for connection in psutil.net_connections(kind="tcp")
            if connection.status == psutil.CONN_LISTEN
            and connection.pid
            and getattr(connection.laddr, "ip", None) == "127.0.0.1"
        }
    except (psutil.AccessDenied, OSError):
        return None

    for port, process_id in sorted(listeners):
        if process_id not in project_pids:
            continue
        if port == int(os.environ.get("TASK_CENTER_PORT", "0")):
            continue
        candidate = f"http://127.0.0.1:{port}"
        try:
            response = httpx.get(f"{candidate}/v1/health", timeout=0.8, trust_env=False)
            if response.status_code == 200 and response.json().get("status") == "ok":
                api_base = candidate
                return candidate
        except Exception:
            continue
    return None


def readable_error(value: Any) -> str | None:
    if not value:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return str(value.get("message") or value.get("code") or json.dumps(value, ensure_ascii=False))
    return str(value)


def upsert_job(job: dict[str, Any]) -> None:
    files = job.get("files") or []
    file = files[0] if files else {}
    progress = job.get("progress") or {}
    error = readable_error(file.get("error"))
    terminal_activity = {
        "completed": "已完成",
        "partial": "部分完成",
        "failed": "失败",
        "canceled": "已取消",
    }.get(job["status"])
    terminal_percent = 100 if job["status"] in {"completed", "partial"} else None
    with connect() as db:
        db.execute(
            """
            INSERT INTO tasks (
                job_id, status, tier, created_at, started_at, finished_at,
                file_id, file_name, page_range, file_status,
                progress_completed, progress_total, error, last_seen_at,
                current_activity, current_percent
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            ON CONFLICT(job_id) DO UPDATE SET
                status=excluded.status,
                tier=excluded.tier,
                created_at=excluded.created_at,
                started_at=excluded.started_at,
                finished_at=excluded.finished_at,
                file_id=excluded.file_id,
                file_name=excluded.file_name,
                page_range=excluded.page_range,
                file_status=excluded.file_status,
                progress_completed=excluded.progress_completed,
                progress_total=excluded.progress_total,
                error=excluded.error,
                last_seen_at=excluded.last_seen_at,
                current_window=CASE
                    WHEN excluded.status IN ('completed','failed','canceled') THEN NULL
                    ELSE current_window
                END,
                current_percent=CASE
                    WHEN excluded.status='completed' THEN 100
                    WHEN excluded.status IN ('failed','canceled') THEN current_percent
                    ELSE current_percent
                END,
                current_activity=CASE
                    WHEN excluded.status='completed' THEN '已完成'
                    WHEN excluded.status='failed' THEN '失败'
                    WHEN excluded.status='canceled' THEN '已取消'
                    ELSE current_activity
                END
            """,
            (
                job["job_id"],
                job["status"],
                job.get("tier"),
                job.get("created_at"),
                job.get("started_at"),
                job.get("finished_at"),
                file.get("file_id"),
                file.get("name"),
                file.get("page_range"),
                file.get("status"),
                int(progress.get("completed") or 0),
                int(progress.get("total") or len(files)),
                error,
                now_iso(),
                terminal_activity,
                terminal_percent,
            ),
        )


def update_running_progress(job_id: str, window: str, activity: str, percent: float) -> None:
    with connect() as db:
        db.execute(
            """
            UPDATE tasks
               SET current_window=?, current_activity=?, current_percent=?
             WHERE job_id=? AND status='running' AND hidden=0
            """,
            (window, activity, max(0.0, min(100.0, percent)), job_id),
        )


def read_log_progress() -> tuple[str | None, str | None, float | None]:
    if not LOG_PATH.exists():
        return None, None, None
    try:
        with LOG_PATH.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - 1_500_000))
            text = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return None, None, None

    window_matches = re.findall(
        r"Hybrid processing window\s+(\d+)/(\d+):\s+pages\s+(\d+)-(\d+)/(\d+)",
        text,
    )
    activity_matches = re.findall(
        r"(Layout Predict|Two Step Extraction|OCR-det|VLM Predict):.*?(\d+)%",
        text,
    )

    window = None
    percent = None
    if window_matches:
        window_index, window_total, page_start, page_end, page_total = map(int, window_matches[-1])
        window = f"处理窗口 {window_index}/{window_total} · 第 {page_start}-{page_end}/{page_total} 页"
        if page_total:
            percent = min(100.0, page_end / page_total * 100.0)

    activity = None
    activity_percent = None
    if activity_matches:
        stage, stage_percent = activity_matches[-1]
        label = {
            "Layout Predict": "版面分析",
            "Two Step Extraction": "内容解析",
            "OCR-det": "文字识别",
            "VLM Predict": "视觉模型解析",
        }.get(stage, stage)
        activity = f"{label} {stage_percent}%"
        activity_percent = float(stage_percent)
    if activity_percent is not None:
        percent = activity_percent
    return window, activity, percent


def safe_name(value: str, fallback: str = "task") -> str:
    raw = str(value).strip()
    stem, suffix = raw, ""
    if "." in raw:
        candidate_stem, candidate_suffix = raw.rsplit(".", 1)
        if candidate_stem and 0 < len(candidate_suffix) <= 12:
            stem = candidate_stem
            suffix = "." + re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", candidate_suffix)
    cleaned_stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", stem).strip(" .")
    cleaned_stem = re.sub(r"\s+", " ", cleaned_stem)
    max_stem = max(1, 80 - len(suffix))
    return ((cleaned_stem or fallback)[:max_stem].strip(" .") or fallback) + suffix


def find_existing_export(job_id: str) -> Path | None:
    if not OUTPUT_ROOT.exists():
        return None
    for manifest in OUTPUT_ROOT.glob("*/.task-center-task.json"):
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            if data.get("job_id") == job_id:
                return manifest.parent
        except (OSError, ValueError):
            continue
    return None


def update_source_path(job_id: str, source_path: Path) -> None:
    with connect() as db:
        db.execute("UPDATE tasks SET source_path=? WHERE job_id=?", (str(source_path), job_id))


def _task_output_dir(job_id: str) -> Path | None:
    task = get_task_from_db(job_id)
    if task and task.get("output_dir"):
        candidate = Path(task["output_dir"])
        if candidate.is_dir():
            return candidate
    return find_existing_export(job_id)


def _adopt_source_into_output(job_id: str, output_dir: Path) -> Path | None:
    task = get_task_from_db(job_id)
    if not task or not task.get("source_path"):
        return None
    current = Path(task["source_path"])
    if not current.is_file():
        return None
    output_dir = output_dir.resolve()
    if current.resolve().is_relative_to(output_dir):
        return current.resolve()
    target_dir = output_dir / "source"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{job_id[-8:]}_{safe_name(current.name)}"
    if not target.exists():
        shutil.copy2(current, target)
    update_source_path(job_id, target)
    try:
        current.unlink()
    except OSError:
        pass
    return target


def _gradio_safe_stem(value: str) -> str:
    normalized = re.sub(r"[^\w.-]+", "_", value, flags=re.UNICODE).strip("._")
    if not normalized:
        normalized = "document"
    truncated = normalized.encode("utf-8")[:120].decode("utf-8", errors="ignore")
    return truncated.strip("._") or "document"


def _find_gradio_directory(task: dict[str, Any]) -> Path | None:
    if not task.get("file_name"):
        return None
    gradio_root = OUTPUT_ROOT / "gradio"
    if not gradio_root.is_dir():
        return None
    prefix = _gradio_safe_stem(Path(task["file_name"]).stem) + "_"
    candidates = [
        directory
        for directory in gradio_root.iterdir()
        if directory.is_dir() and directory.name.startswith(prefix)
    ]
    if not candidates:
        return None
    finished = parse_datetime(task.get("finished_at") or task.get("created_at"))

    def score(directory: Path) -> float:
        if finished is None:
            return -directory.stat().st_mtime
        return abs(directory.stat().st_mtime - finished.timestamp())

    for directory in sorted(candidates, key=score):
        if any(
            path.is_file()
            for path in (
                directory / "middle_json.json",
                directory / "markdown.md",
                directory / "structured_content.json",
            )
        ):
            return directory
    return None


def _find_gradio_source(job_id: str, output_dir: Path | None) -> Path | None:
    task = get_task_from_db(job_id)
    if not task:
        return None
    directory = _find_gradio_directory(task)
    if directory:
        with connect() as db:
            db.execute("UPDATE tasks SET gradio_run_id=? WHERE job_id=?", (directory.name, job_id))
        source = next(
            (
                path
                for name in ("source.pdf", "source.png", "source.jpg", "source.jpeg")
                if (path := directory / name).is_file()
            ),
            None,
        )
        if source:
            if output_dir:
                target_dir = output_dir / "source"
                target_dir.mkdir(parents=True, exist_ok=True)
                target = target_dir / f"{job_id[-8:]}_{safe_name(source.name)}"
                if not target.exists():
                    shutil.copy2(source, target)
                update_source_path(job_id, target)
                return target
            source_root = SOURCE_ROOT
            source_root.mkdir(parents=True, exist_ok=True)
            target = source_root / f"{job_id[-8:]}_{safe_name(source.name)}"
            if not target.exists():
                shutil.copy2(source, target)
            update_source_path(job_id, target)
            return target
    return None


def parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def backfill_sources_from_gradio() -> None:
    with connect() as db:
        rows = db.execute(
            """
            SELECT job_id, output_dir
              FROM tasks
             WHERE hidden=0
               AND status IN ('completed','partial')
               AND (
                    source_path IS NULL
                    OR source_path=''
                    OR gradio_run_id IS NULL
                    OR gradio_run_id=''
               )
            """
        ).fetchall()
    for row in rows:
        output_dir = Path(row["output_dir"]) if row["output_dir"] else None
        _find_gradio_source(row["job_id"], output_dir)


def _format_page_range(page_indices: list[int]) -> str:
    """把页号列表压缩为任务列表使用的页码范围文本。"""
    if not page_indices:
        return "all"
    indices = sorted(set(page_indices))
    ranges: list[str] = []
    start = previous = indices[0] + 1
    for page_idx in indices[1:]:
        current = page_idx + 1
        if current == previous + 1:
            previous = current
            continue
        ranges.append(str(start) if start == previous else f"{start}-{previous}")
        start = previous = current
    ranges.append(str(start) if start == previous else f"{start}-{previous}")
    return ",".join(ranges)


def recover_orphaned_gradio_runs() -> int:
    """把 API 已遗忘但本地结果完整的 Gradio 运行补录为完成任务。"""
    gradio_root = OUTPUT_ROOT / "gradio"
    if not gradio_root.is_dir():
        return 0
    with connect() as db:
        rows = db.execute("SELECT job_id, gradio_run_id FROM tasks WHERE gradio_run_id IS NOT NULL").fetchall()
    known_runs = {str(row["gradio_run_id"]) for row in rows if row["gradio_run_id"]}
    recovered = 0
    for run_dir in sorted((path for path in gradio_root.iterdir() if path.is_dir()), key=lambda path: path.name):
        if run_dir.name in known_runs:
            continue
        source_files = sorted(run_dir.glob("source.*"))
        required = (
            run_dir / "middle_json.json",
            run_dir / "markdown.md",
            run_dir / "structured_content.json",
        )
        if not source_files or any(not path.is_file() for path in required):
            continue
        source = source_files[0]
        try:
            middle = json.loads(required[0].read_text(encoding="utf-8"))
            page_indices = [int(page["page_idx"]) for page in middle.get("pages") or []]
        except (OSError, ValueError, TypeError, KeyError):
            continue
        job_id = "job_local_" + hashlib.sha256(run_dir.name.encode("utf-8")).hexdigest()[:20]
        stem = re.sub(r"_[0-9a-f]{12}$", "", run_dir.name) or source.stem
        finished_at = datetime.fromtimestamp(max(path.stat().st_mtime for path in required)).astimezone()
        created_at = datetime.fromtimestamp(run_dir.stat().st_ctime).astimezone()
        with connect() as db:
            db.execute(
                """
                INSERT INTO tasks (
                    job_id, status, tier, created_at, started_at, finished_at,
                    file_id, file_name, page_range, file_status,
                    progress_completed, progress_total, error, last_seen_at,
                    current_activity, current_percent, output_dir, source_path,
                    gradio_run_id, hidden
                ) VALUES (
                    ?, 'completed', 'standard', ?, ?, ?, '',
                    ?, ?, 'completed', 1, 1, NULL, ?,
                    '已从本地结果恢复', 100, ?, ?, ?, 0
                )
                ON CONFLICT(job_id) DO NOTHING
                """,
                (
                    job_id,
                    created_at.isoformat(timespec="seconds"),
                    created_at.isoformat(timespec="seconds"),
                    finished_at.isoformat(timespec="seconds"),
                    f"{stem}{source.suffix.lower()}",
                    _format_page_range(page_indices),
                    now_iso(),
                    str(run_dir),
                    str(source),
                    run_dir.name,
                ),
            )
        recovered += 1
        known_runs.add(run_dir.name)
    return recovered


async def ensure_source_saved(job: dict[str, Any], base: str) -> Path | None:
    job_id = job["job_id"]
    task = get_task_from_db(job_id)
    existing = Path(task["source_path"]) if task and task.get("source_path") else None
    if existing and existing.is_file():
        output_dir = _task_output_dir(job_id)
        if output_dir and not existing.resolve().is_relative_to(output_dir.resolve()):
            return _adopt_source_into_output(job_id, output_dir)
        return existing

    files = job.get("files") or []
    if not files:
        return None
    file = files[0]
    file_id = file.get("file_id")
    output_dir = _task_output_dir(job_id)
    if not file_id:
        return _find_gradio_source(job_id, output_dir)

    SOURCE_ROOT.mkdir(parents=True, exist_ok=True)
    source_name = safe_name(file.get("name") or f"{job_id}.pdf")
    if output_dir:
        directory = output_dir / "source"
    else:
        directory = SOURCE_ROOT
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{job_id[-8:]}_{source_name}"
    if target.exists() and target.stat().st_size > 0:
        update_source_path(job_id, target)
        return target

    temporary = directory / f".{uuid.uuid4().hex}.part"
    try:
        async with httpx.AsyncClient(timeout=None, trust_env=False) as client:
            async with client.stream("GET", f"{base}/v1/files/{file_id}/content") as response:
                if response.status_code == 404:
                    return _find_gradio_source(job_id, output_dir)
                response.raise_for_status()
                with temporary.open("wb") as output:
                    async for chunk in response.aiter_bytes():
                        output.write(chunk)
        os.replace(temporary, target)
        update_source_path(job_id, target)
        return target
    finally:
        if temporary.exists():
            temporary.unlink()


def extract_zip_safely(archive: Path, destination: Path) -> None:
    destination_root = destination.resolve()
    with zipfile.ZipFile(archive) as bundle:
        for member in bundle.infolist():
            target = (destination / member.filename).resolve()
            if not target.is_relative_to(destination_root):
                raise ValueError(f"Unsafe archive member: {member.filename}")
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(member) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)


async def export_completed_job(job: dict[str, Any], base: str) -> None:
    files = job.get("files") or []
    if not files:
        return
    file = files[0]
    output_files = file.get("output_files") or {}
    if not output_files.get("zip"):
        return

    job_id = job["job_id"]
    existing = find_existing_export(job_id)
    if existing:
        _adopt_source_into_output(job_id, existing)
        with connect() as db:
            db.execute(
                "UPDATE tasks SET output_dir=?, downloaded_at=COALESCE(downloaded_at, ?) WHERE job_id=?",
                (str(existing), now_iso(), job_id),
            )
        return

    finished = job.get("finished_at") or job.get("created_at")
    try:
        parsed = datetime.fromisoformat(str(finished).replace("Z", "+00:00"))
        stamp = parsed.astimezone().strftime("%Y%m%d-%H%M%S")
    except ValueError:
        stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")

    title = safe_name(Path(file.get("name") or "document").stem, "document")[:36]
    pages = safe_name(file.get("page_range") or "all", "all")
    folder_name = f"{stamp}_{title}_{pages}"
    final_dir = OUTPUT_ROOT / folder_name
    final_zip = OUTPUT_ROOT / f"{folder_name}.zip"

    if final_dir.exists() and (final_dir / "markdown.md").exists():
        _adopt_source_into_output(job_id, final_dir)
        with connect() as db:
            db.execute(
                "UPDATE tasks SET output_dir=?, downloaded_at=? WHERE job_id=?",
                (str(final_dir), now_iso(), job_id),
            )
        return

    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    temporary_zip = OUTPUT_ROOT / f".task-center-{uuid.uuid4().hex}.zip"
    temporary_dir = OUTPUT_ROOT / f".task-center-{uuid.uuid4().hex}"
    try:
        async with httpx.AsyncClient(timeout=None, trust_env=False) as client:
            async with client.stream(
                "GET",
                f"{base}/v1/tasks/{job_id}/result",
                params={"response_format": "zip"},
            ) as response:
                response.raise_for_status()
                with temporary_zip.open("wb") as output:
                    async for chunk in response.aiter_bytes():
                        output.write(chunk)

        temporary_dir.mkdir(parents=True, exist_ok=False)
        await asyncio.to_thread(extract_zip_safely, temporary_zip, temporary_dir)
        manifest = {
            "job_id": job_id,
            "file_name": file.get("name"),
            "page_range": file.get("page_range"),
            "tier": job.get("tier"),
            "created_at": job.get("created_at"),
            "finished_at": job.get("finished_at"),
        }
        (temporary_dir / ".task-center-task.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        if final_dir.exists():
            final_dir = OUTPUT_ROOT / f"{folder_name}_{job_id[-8:]}"
            final_zip = OUTPUT_ROOT / f"{final_dir.name}.zip"
        os.replace(temporary_dir, final_dir)
        os.replace(temporary_zip, final_zip)
        _adopt_source_into_output(job_id, final_dir)
        with connect() as db:
            db.execute(
                "UPDATE tasks SET output_dir=?, output_zip=?, downloaded_at=? WHERE job_id=?",
                (str(final_dir), str(final_zip), now_iso(), job_id),
            )
    finally:
        if temporary_zip.exists():
            temporary_zip.unlink()
        if temporary_dir.exists():
            shutil.rmtree(temporary_dir)


async def sync_once() -> None:
    global last_sync_error, last_sync_at
    base = await asyncio.to_thread(discover_api_base)
    if not base:
        raise RuntimeError("MinerU 本地 API 尚未启动")

    async with httpx.AsyncClient(timeout=15, trust_env=False) as client:
        listing = await client.get(
            f"{base}/v1/parse/jobs",
            params={"limit": 100, "order": "asc"},
        )
        listing.raise_for_status()
        items = listing.json().get("data") or []

        jobs: list[dict[str, Any]] = []
        for item in items:
            response = await client.get(f"{base}/v1/parse/jobs/{item['job_id']}")
            if response.status_code == 404:
                continue
            response.raise_for_status()
            jobs.append(response.json())

    for job in jobs:
        upsert_job(job)
        await ensure_source_saved(job, base)
    await asyncio.to_thread(backfill_sources_from_gradio)
    await asyncio.to_thread(recover_orphaned_gradio_runs)

    running = [job for job in jobs if job.get("status") == "running"]
    if len(running) == 1:
        window, activity, percent = await asyncio.to_thread(read_log_progress)
        if percent is not None:
            update_running_progress(running[0]["job_id"], window or "", activity or "", percent)

    for job in jobs:
        if job.get("status") in {"completed", "partial"}:
            await export_completed_job(job, base)

    last_sync_error = None
    last_sync_at = now_iso()


async def monitor_loop() -> None:
    global last_sync_error
    while True:
        try:
            await sync_once()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            last_sync_error = str(exc)
        await asyncio.sleep(POLL_INTERVAL_SECONDS)


def task_row_to_dict(row: sqlite3.Row, queue_position: int | None = None) -> dict[str, Any]:
    task = dict(row)
    task["hidden"] = bool(task.get("hidden"))
    task["queue_position"] = queue_position
    run_id = task.get("gradio_run_id")
    task["original_workspace_url"] = (
        f"{webui_url()}/?restore={quote(str(run_id))}"
        if run_id
        else None
    )
    for key in ("output_dir", "output_zip"):
        if task.get(key):
            task[key] = str(Path(task[key]))
    return task


def list_tasks_from_db() -> list[dict[str, Any]]:
    with connect() as db:
        rows = db.execute(
            "SELECT * FROM tasks WHERE hidden=0 ORDER BY created_at ASC"
        ).fetchall()
    queued = [row for row in rows if row["status"] == "queued"]
    positions = {row["job_id"]: index + 1 for index, row in enumerate(queued)}
    tasks = [task_row_to_dict(row, positions.get(row["job_id"])) for row in rows]
    tasks.sort(
        key=lambda task: (
            task["status"] not in ACTIVE_STATUSES,
            task["status"] != "running",
            task.get("created_at") or "",
        )
    )
    return tasks


def get_task_from_db(job_id: str) -> dict[str, Any] | None:
    with connect() as db:
        row = db.execute("SELECT * FROM tasks WHERE job_id=? AND hidden=0", (job_id,)).fetchone()
    return task_row_to_dict(row) if row else None


def webui_url() -> str:
    try:
        value = WEBUI_URL_FILE.read_text(encoding="ascii").strip()
        if value:
            return value
    except OSError:
        pass
    return "http://127.0.0.1:7860"


def output_files_for(task: dict[str, Any]) -> list[dict[str, Any]]:
    output_dir = task.get("output_dir")
    if not output_dir:
        return []
    root = Path(output_dir)
    if not root.is_dir():
        return []
    files: list[dict[str, Any]] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name == ".task-center-task.json":
            continue
        relative = path.relative_to(root).as_posix()
        stat = path.stat()
        files.append(
            {
                "name": path.name,
                "path": relative,
                "bytes": stat.st_size,
                "primary": path.suffix.lower() in {".md", ".json", ".docx", ".pdf", ".html"},
                "download_url": f"/api/tasks/{task['job_id']}/file?path={relative}",
            }
        )
    files.sort(key=lambda item: (not item["primary"], item["path"]))
    return files


def extract_image_text_boxes(task: dict[str, Any]) -> dict[str, Any]:
    if not task.get("source_path"):
        raise FileNotFoundError("图片源文件尚未保存")
    source = Path(task["source_path"])
    if not source.is_file():
        raise FileNotFoundError("图片源文件不存在")
    if not task.get("output_dir"):
        raise FileNotFoundError("OCR 结果尚未生成")
    middle_path = Path(task["output_dir"]) / "middle_json.json"
    if not middle_path.is_file():
        raise FileNotFoundError("OCR 中间结果尚未生成")
    payload = json.loads(middle_path.read_text(encoding="utf-8"))
    pages = payload.get("pages") or []
    if not pages:
        raise FileNotFoundError("OCR 结果中没有页面信息")
    blocks = pages[0].get("blocks") or []
    boxes: list[dict[str, Any]] = []
    for index, block in enumerate(blocks):
        bbox = block.get("bbox")
        if not isinstance(bbox, list) or len(bbox) != 4:
            continue
        content = block.get("content")
        text_parts: list[str] = []
        if isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text" and item.get("content"):
                    text_parts.append(str(item["content"]))
        elif isinstance(content, str):
            text_parts.append(content)
        text = "\n".join(part.strip() for part in text_parts if part.strip()).strip()
        if not text:
            continue
        boxes.append(
            {
                "id": f"box-{index}",
                "text": text,
                "bbox": [max(0.0, min(1.0, float(value))) for value in bbox],
                "type": block.get("type"),
            }
        )
    with Image.open(source) as image:
        width, height = image.size
    return {
        "job_id": task["job_id"],
        "image_url": task.get("source_url"),
        "image_width": width,
        "image_height": height,
        "boxes": boxes,
        "full_text": "\n\n".join(box["text"] for box in boxes),
    }


def _mathml_html(latex: str, *, display: str) -> str:
    try:
        return latex_to_mathml(latex.strip(), display=display)
    except Exception:
        mode = "block" if display == "block" else "inline"
        return f'<code class="math-fallback {mode}">{html.escape(latex.strip())}</code>'


def render_markdown_reader(task: dict[str, Any]) -> str:
    output_dir = task.get("output_dir")
    if not output_dir:
        raise FileNotFoundError("任务尚未生成输出")
    root = Path(output_dir).resolve()
    markdown_path = root / "markdown.md"
    if not markdown_path.is_file():
        raise FileNotFoundError("markdown.md 不存在")
    stat = markdown_path.stat()
    cache_key = str(markdown_path)
    cached = reader_cache.get(cache_key)
    if cached and cached[0] == stat.st_mtime_ns:
        return cached[1]

    text = markdown_path.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"</?(?:details|summary)[^>]*>", "", text, flags=re.IGNORECASE)

    math_values: dict[str, str] = {}

    def protect_block(match: re.Match[str]) -> str:
        token = f"MINERUMATHBLOCK{len(math_values)}TOKEN"
        math_values[token] = (
            f'<div class="math-display">{_mathml_html(match.group(1), display="block")}</div>'
        )
        return f"\n\n{token}\n\n"

    def protect_inline(match: re.Match[str]) -> str:
        token = f"MINERUINLINEMATH{len(math_values)}TOKEN"
        math_values[token] = _mathml_html(match.group(1), display="inline")
        return token

    text = re.sub(r"\$\$(.+?)\$\$", protect_block, text, flags=re.DOTALL)
    text = re.sub(r"(?<!\$)\$(?!\$)(.+?)(?<!\$)\$(?!\$)", protect_inline, text, flags=re.DOTALL)

    def rewrite_image(match: re.Match[str]) -> str:
        alt, raw_target = match.group(1), match.group(2).strip()
        target = raw_target.split(" ", 1)[0].strip("<>")
        if target.startswith(("http://", "https://", "data:", "/api/")):
            return match.group(0)
        candidate = (root / target).resolve()
        if not candidate.is_relative_to(root) or not candidate.is_file():
            return match.group(0)
        relative = candidate.relative_to(root).as_posix()
        url = f"/api/tasks/{quote(task['job_id'])}/file?path={quote(relative, safe='/')}"
        return f"![{alt}]({url})"

    text = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", rewrite_image, text)
    renderer = MarkdownIt("commonmark", {"html": False, "linkify": False}).enable("table")
    rendered = renderer.render(text)
    for token, value in math_values.items():
        rendered = rendered.replace(f"<p>{token}</p>", value)
        rendered = rendered.replace(token, value)
    reader_cache[cache_key] = (stat.st_mtime_ns, rendered)
    return rendered


def ensure_render_ready(task: dict[str, Any]) -> tuple[Path, Path]:
    output_dir = task.get("output_dir")
    if not output_dir:
        raise FileNotFoundError("任务尚未生成输出")
    root = Path(output_dir).resolve()
    source = Path(task["source_path"]).resolve() if task.get("source_path") else None
    if not source or not source.is_file():
        raise FileNotFoundError("源文件尚未保存")
    if not source.is_relative_to(root):
        source = _adopt_source_into_output(task["job_id"], root)
    if not source or not source.is_file():
        raise FileNotFoundError("源文件无法恢复到任务目录")
    required = [
        root / "middle_json.json",
        root / "markdown.md",
        root / "structured_content.json",
    ]
    if any(not path.is_file() for path in required):
        raise FileNotFoundError("任务结果文件不完整")
    return root, source


def render_task_pdf(task: dict[str, Any], *, page_limit: int | None = None) -> Path:
    root, source = ensure_render_ready(task)
    downloads = root / "downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    suffix = f"_smoke_{page_limit}" if page_limit else ""
    target = downloads / f"task_{task['job_id'][-8:]}_clear_layout_v5{suffix}.pdf"
    if target.is_file() and target.stat().st_size > 0:
        return target

    if source.suffix.lower() != ".pdf":
        return _render_reflow_pdf(task, root, source, downloads)

    try:
        from mineru.kit.gradio.artifacts import _asset_resolver
        from mineru.kit.gradio.artifacts import normalize_pdf_page_geometry
        from mineru.parser.base import ParseResult
        from mineru.render import PdfLayout, PdfRenderOptions, RenderFormat, render

        result = ParseResult.from_json((root / "middle_json.json").read_text(encoding="utf-8"))
        middle = result.middle_json
        if page_limit:
            middle.pages[:] = middle.pages[:page_limit]
        normalize_pdf_page_geometry(middle)
        rendered = render(
            middle,
            RenderFormat.PDF,
            options=PdfRenderOptions(
                asset_resolver=_asset_resolver(root),
                document_title=Path(task.get("file_name") or "document").stem,
                layout=PdfLayout.ORIGINAL,
            ),
        )
        temporary = downloads / f".{uuid.uuid4().hex}.pdf"
        try:
            temporary.write_bytes(bytes(rendered))
            os.replace(temporary, target)
        finally:
            if temporary.exists():
                temporary.unlink()
        return target
    except Exception as exc:
        raise RuntimeError(f"保持原版面导出失败：{exc}") from exc


def _render_reflow_pdf(task: dict[str, Any], root: Path, source: Path, downloads: Path) -> Path:
    """非 PDF 源文件继续使用 MinerU 的重排渲染器。"""
    from mineru.kit.gradio.artifacts import render_download

    stem = f"task_{task['job_id'][-8:]}"
    state = {
        "root": str(root),
        "stem": stem,
        "source_path": str(source),
        "middle_json_path": str(root / "middle_json.json"),
        "markdown_path": str(root / "markdown.md"),
        "structured_content_path": str(root / "structured_content.json"),
        "downloads_dir": str(downloads),
        "file_suffix": source.suffix.lower().lstrip("."),
        "origin_pdf_path": "",
        "layout_pdf_path": "",
        "page_indices": [],
        "generated_downloads": {},
    }
    return Path(render_download(state, "pdf", allowed_root=OUTPUT_ROOT))


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    monitor = asyncio.create_task(monitor_loop(), name="mineru-task-monitor")
    yield
    monitor.cancel()
    try:
        await monitor
    except asyncio.CancelledError:
        pass


app = FastAPI(title="MinerU Task Center", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
PDF_VENDOR_DIR = (
    Path(mineru.__file__).resolve().parent
    / "resources"
    / "pdf_preview"
    / "vendor"
    / "pdfjs"
)
if PDF_VENDOR_DIR.is_dir():
    app.mount(
        "/pdf-viewer/vendor/pdfjs",
        StaticFiles(directory=PDF_VENDOR_DIR),
        name="pdfjs-vendor",
    )


@app.middleware("http")
async def disable_ui_cache(request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health() -> dict[str, Any]:
    try:
        base = await asyncio.to_thread(discover_api_base)
    except Exception:
        base = None
    return {
        "ok": True,
        "api_connected": bool(base),
        "api_base": base,
        "last_sync_at": last_sync_at,
        "last_sync_error": last_sync_error,
        "webui_url": webui_url(),
        "hardware": read_hardware_status(),
    }


@app.get("/api/hardware")
async def hardware_status() -> dict[str, Any]:
    return read_hardware_status()


@app.get("/api/tasks")
async def list_tasks() -> dict[str, Any]:
    tasks = list_tasks_from_db()
    counts = {
        "running": sum(task["status"] == "running" for task in tasks),
        "queued": sum(task["status"] == "queued" for task in tasks),
        "completed": sum(task["status"] in {"completed", "partial"} for task in tasks),
        "failed": sum(task["status"] in {"failed", "canceled"} for task in tasks),
    }
    return {
        "tasks": tasks,
        "counts": counts,
        "api_connected": bool(await asyncio.to_thread(discover_api_base)),
        "last_sync_at": last_sync_at,
        "last_sync_error": last_sync_error,
    }


@app.post("/api/image-ocr")
async def create_image_ocr(
    file: UploadFile = File(...),
    tier: str = Form(default="standard"),
) -> dict[str, Any]:
    if tier not in {"flash", "basic", "standard", "advanced"}:
        raise HTTPException(status_code=422, detail="不支持的解析档位")
    original_name = safe_name(file.filename or "image.png")
    suffix = Path(original_name).suffix.lower()
    if suffix not in IMAGE_SUFFIXES:
        raise HTTPException(status_code=415, detail="只支持图片文件")
    base = await asyncio.to_thread(discover_api_base)
    if not base:
        raise HTTPException(status_code=503, detail="MinerU 本地服务当前不可用")

    IMAGE_UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
    final_path = IMAGE_UPLOAD_ROOT / f"{uuid.uuid4().hex}_{original_name}"
    temporary = IMAGE_UPLOAD_ROOT / f".{uuid.uuid4().hex}.part"
    size = 0
    try:
        with temporary.open("wb") as output:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_IMAGE_BYTES:
                    raise HTTPException(status_code=413, detail="图片超过 200MB 限制")
                output.write(chunk)
        os.replace(temporary, final_path)
        parser = MinerUApiParser(
            api_url=base,
            tier=tier,
            ocr_mode="ocr",
            include_images=True,
            include_model_output=True,
        )
        file_id = await asyncio.to_thread(parser._upload, final_path)
        payload = parser._build_payload({"type": "file_id", "file_id": file_id}, "")
        async with httpx.AsyncClient(timeout=60, trust_env=False) as client:
            response = await client.post(f"{base}/v1/parse/jobs", json=payload)
        if response.status_code >= 400:
            raise HTTPException(status_code=response.status_code, detail=response.text)
        job = response.json()
        upsert_job(job)
        update_source_path(job["job_id"], final_path)
        return {
            "ok": True,
            "job_id": job["job_id"],
            "source_name": final_path.name,
            "size": size,
        }
    finally:
        await file.close()
        if temporary.exists():
            temporary.unlink()


@app.get("/api/tasks/{job_id}")
async def task_detail(job_id: str) -> dict[str, Any]:
    task = get_task_from_db(job_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在或已删除")
    source = Path(task["source_path"]) if task.get("source_path") else None
    source_available = bool(source and source.is_file())
    markdown_path = Path(task["output_dir"]) / "markdown.md" if task.get("output_dir") else None
    markdown_available = bool(markdown_path and markdown_path.is_file())
    task["source_available"] = source_available
    task["source_name"] = (task.get("file_name") or source.name) if source_available else None
    source_suffix = source.suffix if source_available else Path(task.get("file_name") or "").suffix
    task["source_kind"] = (source_suffix or Path(task.get("file_name") or "").suffix).lower().lstrip(".") or None
    task["source_url"] = f"/api/tasks/{job_id}/source" if source_available else None
    task["source_download_url"] = (
        f"/api/tasks/{job_id}/source?download=1"
        if source_available
        else None
    )
    task["markdown_available"] = markdown_available
    task["reader_url"] = f"/api/tasks/{job_id}/reader" if markdown_available else None
    task["markdown_download_url"] = (
        f"/api/tasks/{job_id}/file?path=markdown.md"
        if markdown_available
        else None
    )
    task["export_pdf_url"] = f"/api/tasks/{job_id}/export/pdf" if markdown_available else None
    task["outputs"] = output_files_for(task)
    task["output_stats"] = {
        "file_count": len(task["outputs"]),
        "primary_count": sum(item["primary"] for item in task["outputs"]),
    }
    return task


@app.get("/api/tasks/{job_id}/image-overlay")
async def image_ocr_overlay(job_id: str) -> dict[str, Any]:
    task = get_task_from_db(job_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    try:
        result = await asyncio.to_thread(extract_image_text_boxes, task)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"读取图片 OCR 坐标失败：{exc}") from exc
    return result


@app.get("/api/tasks/{job_id}/source")
async def download_task_source(
    job_id: str,
    download: bool = Query(default=False),
) -> FileResponse:
    task = get_task_from_db(job_id)
    if not task or not task.get("source_path"):
        raise HTTPException(status_code=404, detail="源文件尚未保存")
    source = Path(task["source_path"]).resolve()
    if not source.is_file():
        raise HTTPException(status_code=404, detail="源文件不存在")
    if download:
        return FileResponse(source, filename=source.name)
    return FileResponse(source, headers={"Content-Disposition": "inline"})


@app.get("/api/tasks/{job_id}/reader", response_class=HTMLResponse)
async def task_reader(job_id: str) -> HTMLResponse:
    task = get_task_from_db(job_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    try:
        body = await asyncio.to_thread(render_markdown_reader, task)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return HTMLResponse(body)


@app.get("/api/tasks/{job_id}/export/pdf")
async def export_task_pdf(job_id: str) -> FileResponse:
    task = get_task_from_db(job_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    try:
        target = await asyncio.to_thread(render_task_pdf, task)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"PDF 生成失败：{exc}") from exc
    return FileResponse(target, media_type="application/pdf", filename=target.name)


@app.post("/api/tasks/{job_id}/cancel")
async def cancel_task(job_id: str) -> dict[str, Any]:
    task = get_task_from_db(job_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    if task["status"] not in ACTIVE_STATUSES:
        raise HTTPException(status_code=409, detail="该任务已结束，无需取消")
    base = await asyncio.to_thread(discover_api_base)
    if not base:
        raise HTTPException(status_code=503, detail="MinerU 本地服务当前不可用")
    async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
        response = await client.delete(f"{base}/v1/parse/jobs/{job_id}")
    if response.status_code >= 400:
        try:
            error_code = response.json().get("error", {}).get("code")
        except (ValueError, AttributeError):
            error_code = None
        if error_code == "job_already_terminal":
            await sync_once()
            raise HTTPException(status_code=409, detail="任务已经结束，无法再取消")
        raise HTTPException(status_code=response.status_code, detail=response.text)
    await sync_once()
    return {"ok": True, "job_id": job_id}


@app.delete("/api/tasks/{job_id}")
async def delete_task(
    job_id: str,
    delete_output: bool = Query(default=False),
) -> dict[str, Any]:
    task = get_task_from_db(job_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    if task["status"] in ACTIVE_STATUSES:
        base = await asyncio.to_thread(discover_api_base)
        if not base:
            raise HTTPException(status_code=503, detail="MinerU 本地服务当前不可用")
        async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
            response = await client.delete(f"{base}/v1/parse/jobs/{job_id}")
        if response.status_code >= 400 and response.status_code != 404:
            try:
                error_code = response.json().get("error", {}).get("code")
            except (ValueError, AttributeError):
                error_code = None
            if error_code == "job_already_terminal":
                await sync_once()
            else:
                raise HTTPException(status_code=response.status_code, detail=response.text)

    if delete_output:
        output_root = OUTPUT_ROOT.resolve()
        for key in ("output_dir", "output_zip"):
            value = task.get(key)
            if not value:
                continue
            target = Path(value).resolve()
            if not target.is_relative_to(output_root):
                continue
            if target.is_dir():
                shutil.rmtree(target)
            elif target.exists():
                target.unlink()

    with connect() as db:
        db.execute("UPDATE tasks SET hidden=1 WHERE job_id=?", (job_id,))
    return {"ok": True, "job_id": job_id, "delete_output": delete_output}


@app.get("/api/tasks/{job_id}/file")
async def download_task_file(job_id: str, path: str) -> FileResponse:
    task = get_task_from_db(job_id)
    if not task or not task.get("output_dir"):
        raise HTTPException(status_code=404, detail="任务结果不存在")
    root = Path(task["output_dir"]).resolve()
    target = (root / path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(target, filename=target.name)


@app.post("/api/tasks/{job_id}/open-folder")
async def open_task_folder(job_id: str) -> dict[str, Any]:
    task = get_task_from_db(job_id)
    if not task or not task.get("output_dir"):
        raise HTTPException(status_code=404, detail="任务结果不存在")
    folder = Path(task["output_dir"]).resolve()
    if not folder.is_dir() or not folder.is_relative_to(OUTPUT_ROOT.resolve()):
        raise HTTPException(status_code=404, detail="结果目录不存在")
    os.startfile(str(folder))
    return {"ok": True}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7871)
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info", access_log=False)


if __name__ == "__main__":
    main()
