"""Pruebas unitarias para la detección de perfiles de vídeo, idiomas y muestra real .mov."""

from __future__ import annotations

from pathlib import Path
import unittest

from src.config import BASE_DIR, BIN_DIR, LANGUAGE_TRACK_PATTERNS
from src.core.models import AppLanguage, AudioStreamInfo, MediaProfile
from src.core.probe import estimate_lr_similarity, match_target_audio_stream, probe_media
from src.startup.ffmpeg_manager import FFmpegManager


class TestProbeClassification(unittest.TestCase):
    """Pruebas de perfiles de vídeo, mapeo multiidioma e inspección real del .mov."""

    def test_profiles_enum_has_four_video_cases(self) -> None:
        """Verifica los 4 perfiles de vídeo soportados."""
        self.assertEqual(len(MediaProfile), 4)

    def test_supported_languages_have_track_patterns(self) -> None:
        """Verifica que los 5 idiomas configurables tienen patrones de pista definidos."""
        self.assertEqual(len(AppLanguage), 5)
        for lang in AppLanguage:
            self.assertIn(lang.value, LANGUAGE_TRACK_PATTERNS)

    def test_multitrack_matching_prioritizes_track_name_over_iso_tag(self) -> None:
        """Simula el caso real donde `E-S` tiene `language='eng'` en QuickTime."""
        streams = [
            AudioStreamInfo(1, 2, "aac", 44100, track_name="E"),
            AudioStreamInfo(2, 2, "aac", 44100, track_name="E-F"),
            AudioStreamInfo(3, 2, "aac", 44100, track_name="E-G"),
            AudioStreamInfo(4, 2, "aac", 44100, track_name="E-I"),
            AudioStreamInfo(5, 2, "aac", 44100, language="eng", track_name="E-S"),
            AudioStreamInfo(6, 2, "aac", 44100, track_name="E-C"),
        ]
        self.assertEqual(match_target_audio_stream(streams, AppLanguage.ES), 5)
        self.assertEqual(match_target_audio_stream(streams, AppLanguage.FR), 2)
        self.assertEqual(match_target_audio_stream(streams, AppLanguage.DE), 3)
        self.assertEqual(match_target_audio_stream(streams, AppLanguage.IT), 4)
        self.assertEqual(match_target_audio_stream(streams, AppLanguage.EN), 1)

    def test_real_sample_mov_detection(self) -> None:
        """Inspecciona el fichero .mov de muestra real si está presente en el workspace."""
        sample_mov = BASE_DIR / "20060909LL1220SR&amp,PG_20140715ED_EX2_2_E_F_G_S_I_C.mov"
        ff, fp = FFmpegManager(BIN_DIR).locate_ffmpeg()
        if not sample_mov.exists() or not fp:
            self.skipTest("Muestra .mov o ffprobe no disponibles en el entorno.")

        res = probe_media(sample_mov, ffprobe_path=fp, ffmpeg_path=ff, target_language=AppLanguage.ES)
        self.assertEqual(res.detected_profile, MediaProfile.VIDEO_MULTITRACK)
        self.assertEqual(len(res.audio_streams), 6)
        self.assertEqual(res.suggested_target_stream_index, 5)

    def test_estimate_lr_similarity_on_sample_mov(self) -> None:
        """Verifica no bloqueo de pipe y distinción entre dual-mono (E) y bilingüe (E-S)."""
        sample_mov = BASE_DIR / "20060909LL1220SR&amp,PG_20140715ED_EX2_2_E_F_G_S_I_C.mov"
        ff, _ = FFmpegManager(BIN_DIR).locate_ffmpeg()
        if not sample_mov.exists() or not ff:
            self.skipTest("Muestra .mov o ffmpeg no disponibles en el entorno.")

        sim_mono_like = estimate_lr_similarity(sample_mov, stream_index=1, ffmpeg_path=ff)
        sim_bilingual = estimate_lr_similarity(sample_mov, stream_index=5, ffmpeg_path=ff)
        assert sim_mono_like is not None
        assert sim_bilingual is not None
        self.assertGreaterEqual(sim_mono_like, 0.90)
        self.assertLess(sim_bilingual, 0.50)


if __name__ == "__main__":
    unittest.main()
