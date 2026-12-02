"""Pruebas unitarias para el formato de etiquetas de pista en la tabla de archivos."""

from __future__ import annotations

from pathlib import Path
import unittest

from src.core.models import (
    AudioStreamInfo,
    FileTask,
    MediaProbeResult,
    MediaProfile,
)
from src.gui.file_table import format_folder_header_text, format_track_button_text
from src.i18n.translator import Translator


def _make_task(
    streams: list[AudioStreamInfo],
    profile: MediaProfile,
    *,
    confirmed: bool = True,
    selected_idx: int | None = None,
    suggested_idx: int | None = None,
) -> FileTask:
    probe = MediaProbeResult(
        source_path=Path("video_prueba.mp4"),
        file_size_bytes=1024 * 1024,
        container_format="mp4",
        video_codec="h264",
        video_duration_seconds=60.0,
        audio_streams=streams,
        detected_profile=profile,
        suggested_target_stream_index=suggested_idx,
    )
    return FileTask(
        source_path=probe.source_path,
        probe=probe,
        profile=profile,
        confirmed=confirmed,
        selected_target_stream_index=selected_idx,
    )


class TestFileTableLabels(unittest.TestCase):
    """Valida que pistas únicas muestren etiquetas legibles y multipista conserve su nombre."""

    def setUp(self) -> None:
        self.translator = Translator()

    def test_single_stereo_stream_index_zero(self) -> None:
        task = _make_task(
            [AudioStreamInfo(0, 2, "aac", 48000)],
            MediaProfile.VIDEO_STEREO_BILINGUAL_LR,
            confirmed=True,
            selected_idx=0,
            suggested_idx=0,
        )
        self.assertEqual(format_track_button_text(task, self.translator), "✓ Estéreo")

    def test_single_mono_stream_index_one(self) -> None:
        task = _make_task(
            [AudioStreamInfo(1, 1, "aac", 48000)],
            MediaProfile.VIDEO_AUDIO_MONO,
            confirmed=True,
            selected_idx=1,
            suggested_idx=1,
        )
        self.assertEqual(format_track_button_text(task, self.translator), "✓ Mono")

    def test_single_multichannel_fallback_generic(self) -> None:
        task = _make_task(
            [AudioStreamInfo(1, 6, "ac3", 48000)],
            MediaProfile.VIDEO_STEREO_BILINGUAL_LR,
            confirmed=True,
            selected_idx=1,
            suggested_idx=1,
        )
        self.assertEqual(format_track_button_text(task, self.translator), "✓ Única")

    def test_multitrack_unconfirmed_keeps_track_name(self) -> None:
        task = _make_task(
            [
                AudioStreamInfo(1, 2, "aac", 44100, track_name="E"),
                AudioStreamInfo(5, 2, "aac", 44100, track_name="E-S"),
            ],
            MediaProfile.VIDEO_MULTITRACK,
            confirmed=False,
            selected_idx=None,
            suggested_idx=5,
        )
        self.assertEqual(format_track_button_text(task, self.translator), "? E-S")

    def test_multitrack_confirmed_respects_zero_index(self) -> None:
        task = _make_task(
            [
                AudioStreamInfo(0, 2, "aac", 44100, track_name="E"),
                AudioStreamInfo(1, 2, "aac", 44100, track_name="E-S"),
            ],
            MediaProfile.VIDEO_MULTITRACK,
            confirmed=True,
            selected_idx=0,
            suggested_idx=1,
        )
        self.assertEqual(format_track_button_text(task, self.translator), "✓ E")

    def test_multitrack_without_name_shows_stream_index(self) -> None:
        task = _make_task(
            [
                AudioStreamInfo(1, 2, "aac", 44100),
                AudioStreamInfo(2, 2, "aac", 44100),
            ],
            MediaProfile.VIDEO_MULTITRACK,
            confirmed=False,
            selected_idx=2,
            suggested_idx=1,
        )
        self.assertEqual(format_track_button_text(task, self.translator), "? #2")

    def test_format_folder_header_text_subfolder_and_drive_root(self) -> None:
        self.assertEqual(
            format_folder_header_text(Path("C:/Videos/Modulo1/Tema2")),
            f"📁 Tema2  —  {Path('C:/Videos/Modulo1/Tema2')}",
        )
        root = Path("C:/")
        self.assertEqual(format_folder_header_text(root), f"📁 {root}")


if __name__ == "__main__":
    unittest.main()
