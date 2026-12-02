"""Pruebas unitarias para sufijo `_N`, archivado en `Original/`, escaneo recursivo y worker."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from src.core.models import (
    AudioStreamInfo,
    ChannelStats,
    DspSettings,
    FileTask,
    MediaProbeResult,
    MediaProfile,
    TaskStatus,
)
from src.core.worker import ProcessingWorker
from src.utils.naming import (
    archive_original_file,
    is_already_normalized,
    is_inside_originals_dir,
    next_output_path,
    scan_video_folder,
)


class _FakePipeline:
    """Pipeline simulado para validar archivado en `Original/` desde `ProcessingWorker`."""

    def __init__(self, should_fail: bool = False) -> None:
        self.should_fail = should_fail

    def analyze_channels(self, task, settings=None, progress_callback=None, cancel_event=None):
        return ChannelStats(
            left_peak_db=-12.0,
            right_peak_db=-4.0,
            left_rms_db=-36.0,
            right_rms_db=-24.0,
        )

    def render_output(self, task, gain_plan, output_path, settings=None, progress_callback=None, cancel_event=None):
        if self.should_fail:
            raise RuntimeError("Fallo simulado de render")
        output_path.write_bytes(b"mp4-normalized-content")
        return output_path


def _make_fake_task(video_path: Path) -> FileTask:
    probe = MediaProbeResult(
        source_path=video_path,
        file_size_bytes=video_path.stat().st_size,
        container_format="mov",
        video_codec="h264",
        video_duration_seconds=10.0,
        audio_streams=[AudioStreamInfo(1, 2, "aac", 44100, duration_seconds=10.0)],
        detected_profile=MediaProfile.VIDEO_STEREO_BILINGUAL_LR,
        suggested_target_stream_index=1,
    )
    return FileTask(
        source_path=video_path,
        probe=probe,
        profile=MediaProfile.VIDEO_STEREO_BILINGUAL_LR,
        selected_target_stream_index=1,
    )


class TestNamingAndArchive(unittest.TestCase):
    """Pruebas de `_N`, omisión de procesados, archivado en `Original/` y escaneo recursivo."""

    def test_suffix_n_and_collision_names(self) -> None:
        """Debe generar `_N.mp4` y ante colisión `_2_N.mp4`, `_3_N.mp4`, siempre con `_N`."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "grabacion.mov"
            src.write_bytes(b"source")

            first = next_output_path(src)
            self.assertEqual(first.name, "grabacion_N.mp4")
            self.assertTrue(is_already_normalized(first))

            first.write_bytes(b"out1")
            second = next_output_path(src)
            self.assertEqual(second.name, "grabacion_2_N.mp4")
            self.assertTrue(is_already_normalized(second))

            second.write_bytes(b"out2")
            third = next_output_path(src)
            self.assertEqual(third.name, "grabacion_3_N.mp4")
            self.assertTrue(is_already_normalized(third))

    def test_is_already_normalized_and_originals_dir(self) -> None:
        """Detecta ficheros marcados con `_N` y rutas dentro de `Original/`."""
        self.assertTrue(is_already_normalized(Path("clase_N.mp4")))
        self.assertTrue(is_already_normalized(Path("clase_2_N.mp4")))
        self.assertFalse(is_already_normalized(Path("clase.mov")))
        self.assertFalse(is_already_normalized(Path("clase_normal.mp4")))

        self.assertTrue(is_inside_originals_dir(Path("C:/Videos/Original/clase.mov")))
        self.assertTrue(is_inside_originals_dir(Path("C:/Videos/sub/original/clase.mov")))
        self.assertFalse(is_inside_originals_dir(Path("C:/Videos/clase.mov")))

    def test_archive_original_moves_without_overwrite(self) -> None:
        """Mueve el original a `.\\Original` sin sobrescribir copias previas homónimas."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src1 = root / "video.mov"
            src1.write_bytes(b"v1")
            archived1 = archive_original_file(src1)
            self.assertFalse(src1.exists())
            self.assertEqual(archived1, root / "Original" / "video.mov")
            self.assertEqual(archived1.read_bytes(), b"v1")

            src2 = root / "video.mov"
            src2.write_bytes(b"v2")
            archived2 = archive_original_file(src2)
            self.assertFalse(src2.exists())
            self.assertEqual(archived2, root / "Original" / "video_1.mov")
            self.assertEqual(archived2.read_bytes(), b"v2")

    def test_scan_video_folder_recursive_excludes_n_and_original(self) -> None:
        """Escanea subcarpetas recursivamente excluyendo `Original/` y `*_N`."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.mov").write_bytes(b"1")
            (root / "a_N.mp4").write_bytes(b"done")
            (root / "Original").mkdir()
            (root / "Original" / "old.mov").write_bytes(b"orig")

            sub = root / "modulo1" / "clase2"
            sub.mkdir(parents=True)
            (sub / "b.mkv").write_bytes(b"2")
            (sub / "b_N.mp4").write_bytes(b"done2")
            (sub / "Original").mkdir()
            (sub / "Original" / "b_orig.mkv").write_bytes(b"orig2")
            (sub / "notas.txt").write_text("txt", encoding="utf-8")

            found, skipped_n, skipped_orig = scan_video_folder(root)
            names = [p.name for p in found]
            self.assertEqual(names, ["a.mov", "b.mkv"])
            self.assertEqual(skipped_n, 2)
            self.assertEqual(skipped_orig, 2)

    def test_worker_archives_original_only_on_success(self) -> None:
        """ProcessingWorker mueve el original a `Original/` solo si termina sin errores."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ok_src = root / "ok.mov"
            ok_src.write_bytes(b"raw-ok")
            task_ok = _make_fake_task(ok_src)

            worker_ok = ProcessingWorker(_FakePipeline(should_fail=False))  # type: ignore[arg-type]
            worker_ok._run_queue([task_ok], DspSettings())

            self.assertEqual(task_ok.status, TaskStatus.COMPLETED)
            self.assertEqual(task_ok.output_path, root / "ok_N.mp4")
            self.assertTrue((root / "ok_N.mp4").exists())
            self.assertFalse(ok_src.exists())
            self.assertEqual(task_ok.archived_original_path, root / "Original" / "ok.mov")
            self.assertTrue((root / "Original" / "ok.mov").exists())

            err_src = root / "fail.mov"
            err_src.write_bytes(b"raw-err")
            task_err = _make_fake_task(err_src)
            worker_err = ProcessingWorker(_FakePipeline(should_fail=True))  # type: ignore[arg-type]
            worker_err._run_queue([task_err], DspSettings())

            self.assertEqual(task_err.status, TaskStatus.ERROR)
            self.assertTrue(err_src.exists())
            self.assertFalse((root / "Original" / "fail.mov").exists())


if __name__ == "__main__":
    unittest.main()
