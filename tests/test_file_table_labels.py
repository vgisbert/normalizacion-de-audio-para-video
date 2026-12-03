"""Pruebas unitarias para el formato de etiquetas de pista en la tabla de archivos."""

from __future__ import annotations

from pathlib import Path
import unittest

import customtkinter as ctk

from src.core.models import (
    AudioStreamInfo,
    FileTask,
    MediaProbeResult,
    MediaProfile,
)
from src.gui.file_table import (
    SmartFileTable,
    _folder_key,
    format_folder_header_text,
    format_track_button_text,
)
from src.i18n.translator import Translator


def _make_task(
    streams: list[AudioStreamInfo],
    profile: MediaProfile,
    *,
    source_path: Path | None = None,
    confirmed: bool = True,
    selected_idx: int | None = None,
    suggested_idx: int | None = None,
    selected: bool = True,
) -> FileTask:
    path = source_path or Path("video_prueba.mp4")
    probe = MediaProbeResult(
        source_path=path,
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
        selected=selected,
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


class TestSmartFileTableSelection(unittest.TestCase):
    """Valida la selección por archivo, por carpeta y global sin botón de borrado."""

    root: ctk.CTk

    @classmethod
    def setUpClass(cls) -> None:
        cls.root = ctk.CTk()
        cls.root.withdraw()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.root.destroy()

    def setUp(self) -> None:
        self.translator = Translator()
        self.selection_events: list[tuple[str, bool]] = []
        self.table = SmartFileTable(
            self.root,
            translator=self.translator,
            on_profile_change=lambda _t, _p: None,
            on_invert_change=lambda _t, _v: None,
            on_select_track=lambda _t: None,
            on_preview=lambda _t: None,
            on_selection_change=lambda t, sel: self.selection_events.append((t.task_id, sel)),
        )
        self.table.pack(fill="both", expand=True)

    def tearDown(self) -> None:
        self.table.destroy()

    def _sample_task(self, path: str, *, selected: bool = True) -> FileTask:
        return _make_task(
            [AudioStreamInfo(1, 2, "aac", 48000)],
            MediaProfile.VIDEO_STEREO_BILINGUAL_LR,
            source_path=Path(path),
            selected=selected,
        )

    def test_rows_have_selection_checkbox_and_no_remove_button(self) -> None:
        t1 = self._sample_task("C:/Videos/CarpetaA/v1.mp4")
        self.table.add_task(t1)
        row = self.table._visible_rows[t1.task_id]
        self.assertFalse(hasattr(row, "remove_btn"))
        self.assertTrue(row.select_var.get())
        self.assertTrue(self.table.select_all_var.get())
        self.assertEqual(self.table.file_header_label.cget("text"), "Archivo (1/1)")

    def test_file_folder_and_select_all_checkbox_synchronization(self) -> None:
        t_a1 = self._sample_task("C:/Videos/CarpetaA/a1.mp4")
        t_a2 = self._sample_task("C:/Videos/CarpetaA/a2.mp4")
        t_b1 = self._sample_task("C:/Videos/CarpetaB/b1.mp4")
        t_a3 = self._sample_task("C:/Videos/CarpetaA/a3.mp4")

        for t in (t_a1, t_a2, t_b1, t_a3):
            self.table.add_task(t)

        fk_a = _folder_key(Path("C:/Videos/CarpetaA"))
        fk_b = _folder_key(Path("C:/Videos/CarpetaB"))
        self.assertEqual(len(self.table._folder_order), 2)
        self.assertTrue(self.table.select_all_var.get())
        self.assertTrue(self.table._visible_folders[fk_a].select_var.get())
        self.assertTrue(self.table._visible_folders[fk_b].select_var.get())
        self.assertEqual(self.table.file_header_label.cget("text"), "Archivo (4/4)")

        # Deseleccionar un archivo de CarpetaA desmarca CarpetaA y Seleccionar todo
        self.table._visible_rows[t_a1.task_id].select_chk.toggle()
        self.assertFalse(t_a1.selected)
        self.assertTrue(t_a2.selected)
        self.assertTrue(t_a3.selected)
        self.assertTrue(t_b1.selected)
        self.assertFalse(self.table._visible_folders[fk_a].select_var.get())
        self.assertTrue(self.table._visible_folders[fk_b].select_var.get())
        self.assertFalse(self.table.select_all_var.get())
        self.assertEqual(self.table.file_header_label.cget("text"), "Archivo (3/4)")

        # Pulsar el tic de CarpetaA (parcial -> marcado) selecciona toda CarpetaA y restaura Seleccionar todo
        self.table._visible_folders[fk_a].select_chk.toggle()
        self.assertTrue(all(t.selected for t in (t_a1, t_a2, t_a3, t_b1)))
        self.assertTrue(self.table._visible_folders[fk_a].select_var.get())
        self.assertTrue(self.table.select_all_var.get())
        self.assertEqual(self.table.file_header_label.cget("text"), "Archivo (4/4)")

        # Pulsar el tic de CarpetaA de nuevo deselecciona toda CarpetaA sin tocar CarpetaB
        self.table._visible_folders[fk_a].select_chk.toggle()
        self.assertFalse(t_a1.selected)
        self.assertFalse(t_a2.selected)
        self.assertFalse(t_a3.selected)
        self.assertTrue(t_b1.selected)
        self.assertFalse(self.table._visible_folders[fk_a].select_var.get())
        self.assertTrue(self.table._visible_folders[fk_b].select_var.get())
        self.assertFalse(self.table.select_all_var.get())
        self.assertEqual(self.table.file_header_label.cget("text"), "Archivo (1/4)")

        # Pulsar el tic global (desmarcado -> marcado) selecciona todo
        self.table.select_all_chk.toggle()
        self.assertTrue(all(t.selected for t in (t_a1, t_a2, t_a3, t_b1)))
        self.assertTrue(self.table._visible_folders[fk_a].select_var.get())
        self.assertTrue(self.table._visible_folders[fk_b].select_var.get())
        self.assertTrue(self.table.select_all_var.get())

        # Pulsar el tic global de nuevo deselecciona todo
        self.table.select_all_chk.toggle()
        self.assertFalse(any(t.selected for t in (t_a1, t_a2, t_a3, t_b1)))
        self.assertFalse(self.table._visible_folders[fk_a].select_var.get())
        self.assertFalse(self.table._visible_folders[fk_b].select_var.get())
        self.assertFalse(self.table.select_all_var.get())
        self.assertEqual(self.table.file_header_label.cget("text"), "Archivo (0/4)")

    def test_controls_enabled_and_clear_reset_select_all(self) -> None:
        self.assertEqual(self.table.select_all_chk.cget("state"), "disabled")
        t1 = self._sample_task("C:/Videos/CarpetaA/v1.mp4")
        self.table.add_task(t1)
        fk_a = _folder_key(Path("C:/Videos/CarpetaA"))
        self.assertEqual(self.table.select_all_chk.cget("state"), "normal")

        self.table.set_controls_enabled(False)
        self.assertEqual(self.table.select_all_chk.cget("state"), "disabled")
        self.assertEqual(self.table._visible_folders[fk_a].select_chk.cget("state"), "disabled")
        self.assertEqual(self.table._visible_rows[t1.task_id].select_chk.cget("state"), "disabled")

        self.table.set_controls_enabled(True)
        self.assertEqual(self.table.select_all_chk.cget("state"), "normal")
        self.assertEqual(self.table._visible_folders[fk_a].select_chk.cget("state"), "normal")
        self.assertEqual(self.table._visible_rows[t1.task_id].select_chk.cget("state"), "normal")

        self.table.clear()
        self.assertFalse(self.table.select_all_var.get())
        self.assertEqual(self.table.select_all_chk.cget("state"), "disabled")
        self.assertEqual(self.table.file_header_label.cget("text"), "Archivo")

    def test_large_batch_virtualized_600_rows_and_shared_profile_menu(self) -> None:
        """Verifica que cargar 600 filas usa pool acotado, permite scroll y cambia perfil."""
        profile_changes: list[tuple[str, MediaProfile]] = []
        self.table.on_profile_change = lambda t, p: profile_changes.append((t.task_id, p))

        tasks = [self._sample_task(f"C:/Videos/LoteGrande/archivo_{i:03d}.mp3") for i in range(600)]
        self.table.add_tasks(tasks)

        self.assertEqual(len(self.table._tasks_by_id), 600)
        self.assertLessEqual(len(self.table._row_pool), 24)
        self.assertEqual(self.table.file_header_label.cget("text"), "Archivo (600/600)")
        self.assertIn(tasks[0].task_id, self.table._visible_rows)

        # Desplazar al medio de la lista y verificar que las filas lejanas se muestran correctamente
        self.table.scroll_to_index(301)
        self.assertIn(tasks[300].task_id, self.table._visible_rows)
        slot_300 = self.table._visible_rows[tasks[300].task_id]
        self.assertEqual(slot_300.file_label.cget("text"), "archivo_300.mp3")

        # Deseleccionar una fila desplazada sincroniza el contador global
        slot_300.select_chk.toggle()
        self.assertFalse(tasks[300].selected)
        self.assertEqual(self.table.file_header_label.cget("text"), "Archivo (599/600)")

        # Simular selección desde el único menú compartido
        self.table._menu_active_task = tasks[300]
        mono_label = self.translator.get_profile_label(MediaProfile.VIDEO_AUDIO_MONO)
        self.table._on_shared_profile_chosen(mono_label)
        self.assertEqual(profile_changes, [(tasks[300].task_id, MediaProfile.VIDEO_AUDIO_MONO)])


if __name__ == "__main__":
    unittest.main()
