"""Pruebas unitarias e integración para el modo Audio -> MP3 (calidad, muestreo y L/R)."""

from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile
import threading
import unittest

from src.config import BIN_DIR, SUPPORTED_AUDIO_EXTENSIONS
from src.core.models import (
    AppLanguage,
    AudioStreamInfo,
    DspSettings,
    FileTask,
    MediaMode,
    MediaProfile,
    NormalizationMode,
    TaskStatus,
)
from src.core.pipeline import (
    AudioNormalizationPipeline,
    compute_mp3_encoding_params,
    select_mp3_sample_rate,
)
from src.core.probe import probe_media
from src.core.worker import ProcessingWorker
from src.startup.ffmpeg_manager import FFmpegManager, subprocess_creation_flags
from src.utils.naming import scan_video_folder
from src.utils.settings_store import UserSettings, load_settings, save_settings


class TestAudioMode(unittest.TestCase):
    """Valida la selección de calidad/muestreo MP3, ajustes, escaneo y renderizado real."""

    def test_mp3_sample_rate_and_bitrate_equivalence(self) -> None:
        # MP3 128k 44.1 kHz estéreo -> idéntico
        sr, br = compute_mp3_encoding_params(
            AudioStreamInfo(0, 2, "mp3", 44100, bit_rate=128000),
            mono_out=False,
        )
        self.assertEqual((sr, br), (44100, "128k"))

        # MP3 64k 22.05 kHz mono (MPEG-2) -> idéntico
        sr, br = compute_mp3_encoding_params(
            AudioStreamInfo(0, 1, "mp3", 22050, bit_rate=64000),
            mono_out=True,
        )
        self.assertEqual((sr, br), (22050, "64k"))

        # AAC 128k 48 kHz estéreo -> 48 kHz 160k MP3 equivalente
        sr, br = compute_mp3_encoding_params(
            AudioStreamInfo(0, 2, "aac", 48000, bit_rate=128000),
            mono_out=False,
        )
        self.assertEqual((sr, br), (48000, "160k"))

        # Opus 96k 48 kHz estéreo -> 48 kHz 128k MP3 equivalente
        sr, br = compute_mp3_encoding_params(
            AudioStreamInfo(0, 2, "opus", 48000, bit_rate=96000),
            mono_out=False,
        )
        self.assertEqual((sr, br), (48000, "128k"))

        # WAV sin pérdida 44.1 kHz estéreo -> 44.1 kHz 320k MP3
        sr, br = compute_mp3_encoding_params(
            AudioStreamInfo(0, 2, "pcm_s16le", 44100, bit_rate=1411200),
            mono_out=False,
        )
        self.assertEqual((sr, br), (44100, "320k"))

        # FLAC alta resolución 96 kHz mono -> 48 kHz 192k MP3
        sr, br = compute_mp3_encoding_params(
            AudioStreamInfo(0, 1, "flac", 96000, bit_rate=900000),
            mono_out=True,
        )
        self.assertEqual((sr, br), (48000, "192k"))

        # Múltiplo de 44.1 kHz (88.2 kHz) -> 44.1 kHz
        self.assertEqual(select_mp3_sample_rate(88200), 44100)
        self.assertEqual(select_mp3_sample_rate(18000), 22050)

    def test_settings_store_persists_media_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.json"
            save_settings(UserSettings(media_mode="audio"), cfg)
            loaded = load_settings(cfg)
            self.assertEqual(loaded.media_mode, "audio")

            cfg.write_text('{"media_mode": "invalido"}', encoding="utf-8")
            fallback = load_settings(cfg)
            self.assertEqual(fallback.media_mode, "video")

    def test_scan_folder_with_audio_extensions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "charla.wav").write_bytes(b"0")
            (root / "charla_N.mp3").write_bytes(b"0")
            (root / "video.mp4").write_bytes(b"0")
            sub = root / "Sub"
            sub.mkdir()
            (sub / "clase.flac").write_bytes(b"0")
            (sub / "nota.m4a").write_bytes(b"0")
            orig = root / "Original"
            orig.mkdir()
            (orig / "viejo.mp3").write_bytes(b"0")

            found, skipped_n, skipped_orig = scan_video_folder(
                root,
                extensions=SUPPORTED_AUDIO_EXTENSIONS,
            )
            names = [p.name for p in found]
            self.assertEqual(names, ["charla.wav", "clase.flac", "nota.m4a"])
            self.assertEqual(skipped_n, 1)
            self.assertEqual(skipped_orig, 1)

    def test_real_ffmpeg_audio_normalization_to_mp3_preserves_quality_and_lr_diff(self) -> None:
        ff, fp = FFmpegManager(BIN_DIR).locate_ffmpeg()
        if not ff or not fp:
            self.skipTest("FFmpeg/FFprobe no disponibles en el entorno.")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wav_src = root / "bilingue.wav"
            mp3_src = root / "leccion.mp3"

            # 1) WAV estéreo 44.1 kHz con L (440 Hz) y R (880 Hz) distintos -> bilingüe L/R
            subprocess.run(
                [
                    str(ff),
                    "-y",
                    "-hide_banner",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=440:sample_rate=44100:duration=2",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=880:sample_rate=44100:duration=2",
                    "-filter_complex",
                    "[0:a]volume=-12dB[l];[1:a]volume=-18dB[r];[l][r]amerge=inputs=2[out]",
                    "-map",
                    "[out]",
                    "-c:a",
                    "pcm_s16le",
                    str(wav_src),
                ],
                check=True,
                creationflags=subprocess_creation_flags(),
            )

            # 2) MP3 48 kHz 128 kbps estéreo bilingüe
            subprocess.run(
                [
                    str(ff),
                    "-y",
                    "-hide_banner",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=500:sample_rate=48000:duration=2",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=1000:sample_rate=48000:duration=2",
                    "-filter_complex",
                    "[0:a]volume=-14dB[l];[1:a]volume=-20dB[r];[l][r]amerge=inputs=2[out]",
                    "-map",
                    "[out]",
                    "-c:a",
                    "libmp3lame",
                    "-ar",
                    "48000",
                    "-b:a",
                    "128k",
                    "-joint_stereo",
                    "0",
                    str(mp3_src),
                ],
                check=True,
                creationflags=subprocess_creation_flags(),
            )

            p_wav = probe_media(
                wav_src,
                ffprobe_path=fp,
                ffmpeg_path=ff,
                target_language=AppLanguage.ES,
                media_mode=MediaMode.AUDIO,
            )
            p_mp3 = probe_media(
                mp3_src,
                ffprobe_path=fp,
                ffmpeg_path=ff,
                target_language=AppLanguage.ES,
                media_mode=MediaMode.AUDIO,
            )
            self.assertTrue(p_wav.is_audio_only)
            self.assertTrue(p_mp3.is_audio_only)
            self.assertEqual(p_wav.detected_profile, MediaProfile.VIDEO_STEREO_BILINGUAL_LR)
            self.assertEqual(p_mp3.detected_profile, MediaProfile.VIDEO_STEREO_BILINGUAL_LR)

            t_wav = FileTask(source_path=wav_src, probe=p_wav, profile=p_wav.detected_profile)
            t_mp3 = FileTask(source_path=mp3_src, probe=p_mp3, profile=p_mp3.detected_profile)

            done = threading.Event()
            results: list[tuple[int, int, bool]] = []
            pipeline = AudioNormalizationPipeline(ff, fp)
            worker = ProcessingWorker(
                pipeline,
                on_finished=lambda ok, err, canc: (results.append((ok, err, canc)), done.set()),
            )
            worker.start(
                [t_wav, t_mp3],
                settings=DspSettings(normalization_mode=NormalizationMode.PEAK, rms_diff_db=-15.0),
                max_workers=2,
            )
            self.assertTrue(done.wait(timeout=30))
            self.assertEqual(results, [(2, 0, False)])
            self.assertEqual(t_wav.status, TaskStatus.COMPLETED)
            self.assertEqual(t_mp3.status, TaskStatus.COMPLETED)

            assert t_wav.output_path is not None and t_mp3.output_path is not None
            self.assertEqual(t_wav.output_path.name, "bilingue_N.mp3")
            self.assertEqual(t_mp3.output_path.name, "leccion_N.mp3")
            self.assertTrue((root / "Original" / "bilingue.wav").is_file())
            self.assertTrue((root / "Original" / "leccion.mp3").is_file())

            out_wav_probe = probe_media(t_wav.output_path, ffprobe_path=fp, media_mode=MediaMode.AUDIO)
            out_mp3_probe = probe_media(t_mp3.output_path, ffprobe_path=fp, media_mode=MediaMode.AUDIO)
            self.assertEqual(out_wav_probe.audio_streams[0].codec_name, "mp3")
            self.assertEqual(out_wav_probe.audio_streams[0].sample_rate, 44100)
            self.assertEqual(out_wav_probe.audio_streams[0].bit_rate, 320000)

            self.assertEqual(out_mp3_probe.audio_streams[0].codec_name, "mp3")
            self.assertEqual(out_mp3_probe.audio_streams[0].sample_rate, 48000)
            self.assertEqual(out_mp3_probe.audio_streams[0].bit_rate, 128000)

            # Verificar que L quedó ~15 dB RMS por debajo de R en el MP3 resultante
            out_task = FileTask(
                source_path=t_wav.output_path,
                probe=out_wav_probe,
                profile=MediaProfile.VIDEO_STEREO_BILINGUAL_LR,
            )
            out_stats = pipeline.analyze_channels(
                out_task,
                settings=DspSettings(normalization_mode=NormalizationMode.PEAK),
            )
            assert out_stats.left_rms_db is not None
            diff_lr = out_stats.left_rms_db - out_stats.right_rms_db
            self.assertAlmostEqual(diff_lr, -15.0, delta=1.0)


if __name__ == "__main__":
    unittest.main()
