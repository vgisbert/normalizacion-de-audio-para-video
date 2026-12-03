"""Gestor de cola de procesamiento en segundo plano para mantener fluida la GUI."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import logging
from pathlib import Path
import threading
import time
from typing import Callable

from src.config import (
    DEFAULT_MAX_WORKERS,
    OUTPUT_AUDIO_CONTAINER_EXTENSION,
    OUTPUT_CONTAINER_EXTENSION,
    PROCESSED_SUFFIX,
)
from src.core.dsp_calc import compute_gain_plan
from src.core.models import (
    DspSettings,
    FileTask,
    MediaProfile,
    ProcessCancelledError,
    TaskStatus,
)
from src.core.pipeline import AudioNormalizationPipeline, _select_audio_stream
from src.utils.naming import (
    archive_original_file,
    is_already_normalized,
    next_output_path,
)

logger = logging.getLogger("normaliza.worker")


def _reserve_unique_output_path(
    source_path: Path,
    reserved_outputs: set[Path],
    target_extension: str = OUTPUT_CONTAINER_EXTENSION,
) -> Path:
    """Calcula una ruta `_N` única evitando colisiones entre hilos simultáneos."""
    candidate = next_output_path(source_path, target_extension)
    resolved = candidate.resolve()
    if resolved not in reserved_outputs:
        reserved_outputs.add(resolved)
        return candidate

    ext = candidate.suffix
    parent = candidate.parent
    stem = source_path.stem
    index = 2
    while True:
        alt = parent / f"{stem}_{index}{PROCESSED_SUFFIX}{ext}"
        alt_resolved = alt.resolve()
        if not alt.exists() and alt_resolved not in reserved_outputs:
            reserved_outputs.add(alt_resolved)
            return alt
        index += 1


class ProcessingWorker:
    """Ejecuta tareas secuenciales en hilo separado con progreso y cancelación segura."""

    def __init__(
        self,
        pipeline: AudioNormalizationPipeline,
        on_task_update: Callable[[FileTask], None] | None = None,
        on_global_progress: Callable[[int, int, str, float], None] | None = None,
        on_finished: Callable[[int, int, bool], None] | None = None,
    ) -> None:
        self.pipeline = pipeline
        self.on_task_update = on_task_update
        self.on_global_progress = on_global_progress
        self.on_finished = on_finished
        self._cancel_event = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def is_running(self) -> bool:
        """Indica si hay una cola ejecutándose actualmente."""
        return self._thread is not None and self._thread.is_alive()

    def start(
        self,
        tasks: list[FileTask],
        settings: DspSettings | None = None,
        max_workers: int = DEFAULT_MAX_WORKERS,
    ) -> None:
        """Inicia el procesamiento de la cola en un hilo coordinador con workers paralelos."""
        if self.is_running:
            raise RuntimeError("Ya existe un procesamiento en curso.")
        self._cancel_event.clear()
        cfg = settings or DspSettings()
        workers = max(1, int(max_workers))
        self._thread = threading.Thread(
            target=self._run_queue,
            args=(tasks, cfg, workers),
            daemon=True,
        )
        self._thread.start()

    def cancel(self) -> None:
        """Solicita cancelación inmediata y segura de la cola activa."""
        self._cancel_event.set()

    def _emit_task(self, task: FileTask) -> None:
        if self.on_task_update is not None:
            self.on_task_update(task)

    def _emit_global(self, idx: int, total: int, phase: str, overall_ratio: float) -> None:
        if self.on_global_progress is not None:
            self.on_global_progress(idx, total, phase, overall_ratio)

    def _run_queue(
        self,
        tasks: list[FileTask],
        settings: DspSettings,
        max_workers: int = DEFAULT_MAX_WORKERS,
    ) -> None:
        total = len(tasks)
        if total == 0:
            if self.on_finished is not None:
                self.on_finished(0, 0, False)
            return

        workers = max(1, min(int(max_workers), total))
        t_queue_start = time.perf_counter()
        logger.info(
            "Iniciando cola: %d archivo(s), %d proceso(s) en paralelo, modo=%s",
            total,
            workers,
            settings.normalization_mode.value,
        )

        state_lock = threading.Lock()
        fs_lock = threading.Lock()
        reserved_outputs: set[Path] = set()
        progress_map: dict[str, float] = {t.task_id: 0.0 for t in tasks}
        active_tasks: set[str] = set()
        completed_count = 0
        error_count = 0
        finished_count = 0
        cancelled = False

        def _report_progress(idx: int, task: FileTask, phase: str, task_progress: float) -> None:
            with state_lock:
                progress_map[task.task_id] = max(0.0, min(1.0, task_progress))
                overall = sum(progress_map.values()) / max(1, total)
                done_now = finished_count
                active_now = len(active_tasks)
            self._emit_task(task)
            if workers == 1:
                self._emit_global(idx, total, phase, overall)
            else:
                self._emit_global(done_now, total, f"parallel|{active_now}|{phase}", overall)

        def _process_one(idx: int, task: FileTask) -> None:
            nonlocal completed_count, error_count, finished_count, cancelled

            if self._cancel_event.is_set():
                with state_lock:
                    cancelled = True
                    if task.status in (TaskStatus.PENDING, TaskStatus.ANALYZING, TaskStatus.PROCESSING):
                        task.status = TaskStatus.CANCELLED
                    finished_count += 1
                self._emit_task(task)
                return

            if is_already_normalized(task.source_path):
                with state_lock:
                    task.status = TaskStatus.CANCELLED
                    task.status_detail = "Omitido (sufijo _N)"
                    progress_map[task.task_id] = 1.0
                    finished_count += 1
                    overall = sum(progress_map.values()) / max(1, total)
                    done_now = finished_count
                    active_now = len(active_tasks)
                self._emit_task(task)
                phase_tag = "done" if workers == 1 else f"parallel|{active_now}|done"
                self._emit_global(idx if workers == 1 else done_now, total, phase_tag, overall)
                return

            with state_lock:
                active_tasks.add(task.task_id)

            output_path: Path | None = None
            try:
                task.error_message = None
                task.status = TaskStatus.ANALYZING
                task.progress = 0.0
                _report_progress(idx, task, "pass1", 0.0)

                last_emit_p1 = [0.0]

                def on_p1(ratio: float, _i: int = idx, _t: FileTask = task) -> None:
                    prog = ratio * 0.40
                    _t.progress = prog
                    now = time.monotonic()
                    if ratio >= 0.99 or (now - last_emit_p1[0]) >= 0.10:
                        last_emit_p1[0] = now
                        _report_progress(_i, _t, "pass1", prog)

                stats = self.pipeline.analyze_channels(
                    task,
                    settings=settings,
                    progress_callback=on_p1,
                    cancel_event=self._cancel_event,
                )
                task.channel_stats = stats

                stream = _select_audio_stream(task)
                mono_mode = (
                    task.profile in (MediaProfile.VIDEO_AUDIO_MONO, MediaProfile.VIDEO_STEREO_MIXED_LANG)
                    or stream.channels == 1
                )
                gain_plan = compute_gain_plan(
                    stats,
                    peak_target_db=settings.peak_target_db,
                    rms_diff_db=settings.rms_diff_db,
                    limiter_ceiling_db=settings.limiter_ceiling_db,
                    mono_mode=mono_mode,
                    normalization_mode=settings.normalization_mode,
                    lufs_target=settings.lufs_target,
                    equal_lr=task.equal_lr,
                )
                task.gain_plan = gain_plan
                task.status = TaskStatus.PROCESSING
                task.progress = 0.40
                _report_progress(idx, task, "pass2", 0.40)

                target_ext = (
                    OUTPUT_AUDIO_CONTAINER_EXTENSION
                    if task.probe.is_audio_only
                    else OUTPUT_CONTAINER_EXTENSION
                )
                with fs_lock:
                    output_path = _reserve_unique_output_path(
                        task.source_path,
                        reserved_outputs,
                        target_ext,
                    )

                last_emit_p2 = [0.0]

                def on_p2(ratio: float, _i: int = idx, _t: FileTask = task) -> None:
                    prog = 0.40 + ratio * 0.60
                    _t.progress = prog
                    now = time.monotonic()
                    if ratio >= 0.99 or (now - last_emit_p2[0]) >= 0.10:
                        last_emit_p2[0] = now
                        _report_progress(_i, _t, "pass2", prog)

                final_path = self.pipeline.render_output(
                    task,
                    gain_plan=gain_plan,
                    output_path=output_path,
                    settings=settings,
                    progress_callback=on_p2,
                    cancel_event=self._cancel_event,
                )
                task.output_path = final_path
                if final_path.exists() and final_path.stat().st_size > 0:
                    with fs_lock:
                        try:
                            archived = archive_original_file(task.source_path)
                            task.archived_original_path = archived
                            task.status_detail = "Original → Original/"
                        except OSError as move_exc:
                            logger.warning(
                                "No se pudo mover el original '%s' a Original/: %s",
                                task.source_path,
                                move_exc,
                            )
                            task.status_detail = "Original en uso (no movido)"

                with state_lock:
                    task.progress = 1.0
                    task.status = TaskStatus.COMPLETED
                    completed_count += 1
                    finished_count += 1
                    active_tasks.discard(task.task_id)
                    progress_map[task.task_id] = 1.0
                    overall = sum(progress_map.values()) / max(1, total)
                    done_now = finished_count
                    active_now = len(active_tasks)
                self._emit_task(task)
                phase_tag = "done" if workers == 1 else f"parallel|{active_now}|done"
                self._emit_global(idx if workers == 1 else done_now, total, phase_tag, overall)

            except ProcessCancelledError:
                with state_lock:
                    cancelled = True
                    task.status = TaskStatus.CANCELLED
                    task.status_detail = "Cancelado por el usuario"
                    finished_count += 1
                    active_tasks.discard(task.task_id)
                self._emit_task(task)
            except Exception as exc:
                logger.exception("Error procesando '%s'", task.source_path)
                with state_lock:
                    task.status = TaskStatus.ERROR
                    task.error_message = str(exc)
                    error_count += 1
                    finished_count += 1
                    active_tasks.discard(task.task_id)
                self._emit_task(task)
            finally:
                if output_path is not None:
                    with fs_lock:
                        reserved_outputs.discard(output_path.resolve())
                with state_lock:
                    active_tasks.discard(task.task_id)

        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [
                executor.submit(_process_one, idx, task)
                for idx, task in enumerate(tasks, start=1)
            ]
            for fut in futures:
                fut.result()

        elapsed_queue = time.perf_counter() - t_queue_start
        logger.info(
            "Cola finalizada en %.2fs: %d completados, %d con error, cancelado=%s",
            elapsed_queue,
            completed_count,
            error_count,
            cancelled,
        )
        if self.on_finished is not None:
            self.on_finished(completed_count, error_count, cancelled)
