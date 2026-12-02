"""Pruebas unitarias para aceleración GPU, optimización Pasada 1 y cola paralela."""

from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from src.config import BIN_DIR
from src.core.models import (
    AudioStreamInfo,
    ChannelStats,
    DspSettings,
    FileTask,
    GainPlan,
    MediaProbeResult,
    MediaProfile,
    NormalizationMode,
    ProcessCancelledError,
    TaskStatus,
)
from src.core.pipeline import (
    AMF_ENCODER,
    CPU_X264_ENCODER,
    NVENC_ENCODER,
    AudioNormalizationPipeline,
    detect_best_video_encoder,
)
from src.core.worker import ProcessingWorker
from src.startup.ffmpeg_manager import FFmpegManager


def _sample_task(path: Path, video_codec: str = "hevc") -> FileTask:
    probe = MediaProbeResult(
        source_path=path,
        file_size_bytes=1024,
        container_format="mp4",
        video_codec=video_codec,
        video_duration_seconds=12.0,
        audio_streams=[AudioStreamInfo(1, 2, "aac", 48000, duration_seconds=12.0)],
        detected_profile=MediaProfile.VIDEO_STEREO_BILINGUAL_LR,
        suggested_target_stream_index=1,
    )
    return FileTask(
        source_path=path,
        probe=probe,
        profile=MediaProfile.VIDEO_STEREO_BILINGUAL_LR,
        selected_target_stream_index=1,
    )


class TestAcceleration(unittest.TestCase):
    """Valida detección GPU, respaldo CPU, filtros de Pasada 1 y ThreadPoolExecutor."""

    def test_detect_best_video_encoder_priority_and_fallback(self) -> None:
        """Verifica orden NVENC -> AMF -> QSV -> libx264 según respuestas de ffmpeg."""
        fake_ff = Path("ffmpeg.exe")

        def run_nvenc_ok(cmd, **_kwargs):
            rc = 0 if "h264_nvenc" in cmd else 1
            return subprocess.CompletedProcess(cmd, rc, "", "")

        with patch("src.core.pipeline.subprocess.run", side_effect=run_nvenc_ok):
            self.assertEqual(detect_best_video_encoder(fake_ff), NVENC_ENCODER)

        def run_amf_ok(cmd, **_kwargs):
            rc = 0 if "h264_amf" in cmd else 1
            return subprocess.CompletedProcess(cmd, rc, "", "")

        with patch("src.core.pipeline.subprocess.run", side_effect=run_amf_ok):
            self.assertEqual(detect_best_video_encoder(fake_ff), AMF_ENCODER)

        def run_all_fail(cmd, **_kwargs):
            return subprocess.CompletedProcess(cmd, 1, "", "no gpu")

        with patch("src.core.pipeline.subprocess.run", side_effect=run_all_fail):
            self.assertEqual(detect_best_video_encoder(fake_ff), CPU_X264_ENCODER)

    def test_real_detect_best_video_encoder_if_ffmpeg_present(self) -> None:
        """Ejecuta el sondeo real sobre el entorno si ffmpeg está instalado."""
        ff, _ = FFmpegManager(BIN_DIR).locate_ffmpeg()
        if not ff:
            self.skipTest("ffmpeg no disponible en el entorno.")
        spec = detect_best_video_encoder(ff)
        self.assertIn(spec.name, ("h264_nvenc", "h264_amf", "h264_qsv", "libx264"))

    def test_analyze_channels_optimizations_peak_vs_lufs(self) -> None:
        """Pasada 1 incluye `-vn -sn -dn` y omite `ebur128` en modo PEAK."""
        captured_cmds: list[list[str]] = []
        astats_stderr = (
            "[Parsed_astats_1] Channel: 1\n"
            "[Parsed_astats_1] Peak level dB: -10.0\n"
            "[Parsed_astats_1] RMS level dB: -30.0\n"
            "[Parsed_astats_1] Channel: 2\n"
            "[Parsed_astats_1] Peak level dB: -4.0\n"
            "[Parsed_astats_1] RMS level dB: -20.0\n"
            "[Parsed_astats_1] Overall\n"
            "Summary:\n  Integrated loudness:\n    I: -21.5 LUFS\n"
        )

        def fake_run(cmd, **_kwargs):
            captured_cmds.append(cmd)
            return astats_stderr

        pipeline = AudioNormalizationPipeline(Path("ffmpeg.exe"), Path("ffprobe.exe"))
        task = _sample_task(Path("clip.mp4"))
        task_eq = _sample_task(Path("clip_eq.mp4"))
        task_eq.equal_lr = True

        with patch("src.core.pipeline._run_ffmpeg", side_effect=fake_run):
            pipeline.analyze_channels(task, DspSettings(normalization_mode=NormalizationMode.PEAK))
            pipeline.analyze_channels(task, DspSettings(normalization_mode=NormalizationMode.LUFS))
            pipeline.analyze_channels(task_eq, DspSettings(normalization_mode=NormalizationMode.LUFS))

        peak_cmd = captured_cmds[0]
        lufs_cmd = captured_cmds[1]
        lufs_eq_cmd = captured_cmds[2]
        for cmd in (peak_cmd, lufs_cmd, lufs_eq_cmd):
            self.assertIn("-vn", cmd)
            self.assertIn("-sn", cmd)
            self.assertIn("-dn", cmd)

        peak_fc = peak_cmd[peak_cmd.index("-filter_complex") + 1]
        lufs_fc = lufs_cmd[lufs_cmd.index("-filter_complex") + 1]
        lufs_eq_fc = lufs_eq_cmd[lufs_eq_cmd.index("-filter_complex") + 1]
        self.assertNotIn("ebur128", peak_fc)
        self.assertIn("ebur128@lufs_r", lufs_fc)
        self.assertNotIn("ebur128@lufs_l", lufs_fc)
        self.assertIn("asplit=3", lufs_eq_fc)
        self.assertIn("ebur128@lufs_l", lufs_eq_fc)
        self.assertIn("ebur128@lufs_r", lufs_eq_fc)

    def test_render_output_uses_nvenc_and_falls_back_to_cpu_not_on_cancel(self) -> None:
        """Usa GPU cuando recodifica, cae a libx264 ante error y respeta cancelación."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "hevc_src.mp4"
            src.write_bytes(b"video")
            out = root / "hevc_src_N.mp4"
            task = _sample_task(src, video_codec="hevc")
            gp = GainPlan(right_gain_db=2.0, left_gain_db=-1.0, right_rms_after_norm_db=-16.0, left_target_rms_db=-31.0)
            pipeline = AudioNormalizationPipeline(Path("ffmpeg.exe"), Path("ffprobe.exe"), video_encoder=NVENC_ENCODER)

            # 1) Fallo de NVENC -> reintenta automáticamente con libx264
            cmds: list[list[str]] = []

            def fail_nvenc_then_ok(cmd, **kwargs):
                cmds.append(cmd)
                if "h264_nvenc" in cmd:
                    raise RuntimeError("Error simulado de NVENC")
                partial = kwargs["partial_file"]
                partial.write_bytes(b"mp4-cpu-fallback")
                return ""

            with patch("src.core.pipeline._run_ffmpeg", side_effect=fail_nvenc_then_ok):
                res = pipeline.render_output(task, gp, out, DspSettings())

            self.assertEqual(res, out)
            self.assertTrue(out.exists())
            self.assertIn("h264_nvenc", cmds[0])
            self.assertIn("libx264", cmds[1])

            # 2) Cancelación NO debe reintentar en CPU
            cmds.clear()

            def cancelled_nvenc(cmd, **_kwargs):
                cmds.append(cmd)
                raise ProcessCancelledError("Cancelado")

            with patch("src.core.pipeline._run_ffmpeg", side_effect=cancelled_nvenc):
                with self.assertRaises(ProcessCancelledError):
                    pipeline.render_output(task, gp, root / "other_N.mp4", DspSettings())
            self.assertEqual(len(cmds), 1)

    def test_parallel_worker_concurrency_and_unique_outputs(self) -> None:
        """ProcessingWorker ejecuta varias tareas simultáneas sin colisión de nombres."""

        class _ParallelFakePipeline:
            def __init__(self) -> None:
                self._lock = threading.Lock()
                self.active = 0
                self.peak_active = 0

            def analyze_channels(self, task, settings=None, progress_callback=None, cancel_event=None):
                with self._lock:
                    self.active += 1
                    self.peak_active = max(self.peak_active, self.active)
                try:
                    time.sleep(0.08)
                    return ChannelStats(
                        left_peak_db=-12.0,
                        right_peak_db=-4.0,
                        left_rms_db=-36.0,
                        right_rms_db=-24.0,
                        right_lufs=-20.0,
                    )
                finally:
                    with self._lock:
                        self.active -= 1

            def render_output(self, task, gain_plan, output_path, settings=None, progress_callback=None, cancel_event=None):
                time.sleep(0.05)
                output_path.write_bytes(b"ok")
                return output_path

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Incluye mismo stem (clip.mov y clip.mkv) para probar reserva sin colisión
            paths = [
                root / "clip.mov",
                root / "clip.mkv",
                root / "tres.mp4",
                root / "cuatro.mp4",
                root / "cinco.mp4",
                root / "seis.mp4",
            ]
            for p in paths:
                p.write_bytes(b"raw")
            tasks = [_sample_task(p, video_codec="h264") for p in paths]

            fake_pipe = _ParallelFakePipeline()
            global_events: list[tuple[int, int, str, float]] = []
            finished_result: list[tuple[int, int, bool]] = []

            worker = ProcessingWorker(
                fake_pipe,  # type: ignore[arg-type]
                on_global_progress=lambda i, t, ph, ov: global_events.append((i, t, ph, ov)),
                on_finished=lambda ok, err, canc: finished_result.append((ok, err, canc)),
            )
            worker._run_queue(tasks, DspSettings(), max_workers=4)

            self.assertGreaterEqual(fake_pipe.peak_active, 2)
            self.assertEqual(finished_result, [(6, 0, False)])
            self.assertTrue(all(t.status == TaskStatus.COMPLETED for t in tasks))
            outputs = [t.output_path for t in tasks]
            self.assertEqual(len(set(outputs)), 6)
            self.assertTrue(any("parallel|" in ph for _, _, ph, _ in global_events))


if __name__ == "__main__":
    unittest.main()
