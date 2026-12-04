"""Pruebas unitarias para ayudas rápidas (hints), ayuda extensa (?) y compatibilidad i18n."""

from __future__ import annotations

from pathlib import Path
import unittest
from unittest.mock import patch

import customtkinter as ctk

from src.core.models import (
    AppLanguage,
    AudioStreamInfo,
    FileTask,
    MediaMode,
    MediaProbeResult,
    MediaProfile,
)
from src.gui.app import NormalizaApp
from src.gui.dialogs import MultitrackConfirmDialog
from src.gui.help_widgets import HelpButton, HelpDialog, QuickHint, attach_hint
from src.i18n.translator import HELP_TOPICS, Translator


class TestTranslatorHelpAndI18n(unittest.TestCase):
    """Valida catálogo completo de ayudas y resolución dinámica multi-idioma."""

    def test_all_help_topics_have_hint_title_and_body(self) -> None:
        tr = Translator(AppLanguage.ES)
        self.assertGreaterEqual(len(HELP_TOPICS), 15)
        for topic in HELP_TOPICS:
            self.assertTrue(tr.has_help_topic(topic), f"Falta ayuda completa para '{topic}'")
            hint = tr.get_hint(topic)
            title, body = tr.get_help(topic)
            self.assertNotEqual(hint, f"hint.{topic}")
            self.assertNotEqual(title, f"help.{topic}.title")
            self.assertNotEqual(body, f"help.{topic}.body")
            self.assertGreater(len(body), len(hint), f"La ayuda extensa de '{topic}' debe ampliar el hint")

    def test_register_future_language_and_fallback(self) -> None:
        tr = Translator(AppLanguage.ES)
        self.assertEqual(tr.get_channel_r_label(), "Canal R (Español)")

        tr.register_catalog(
            AppLanguage.EN,
            {
                "label.channel_r_template": "Channel R ({language})",
                "hint.lufs_target": "Target perceived loudness in EBU R128 mode.",
                "help.lufs_target.title": "Loudness Target (LUFS)",
                "help.lufs_target.body": "Sets the integrated loudness target in LUFS.",
                "help.button_hint": "Detailed help: {title} (click to open)",
                "dialog.help.window_title": "Help — {title}",
                "dialog.help.summary_label": "Quick summary",
                "btn.close": "Close",
            },
        )
        tr.set_language(AppLanguage.EN)

        self.assertEqual(tr.get_channel_r_label(), "Channel R (English)")
        self.assertEqual(tr.get_hint("lufs_target"), "Target perceived loudness in EBU R128 mode.")
        self.assertEqual(tr.get_help("lufs_target"), (
            "Loudness Target (LUFS)",
            "Sets the integrated loudness target in LUFS.",
        ))
        # Claves aún no traducidas en EN respaldan automáticamente en ES
        self.assertIn("Hz", tr.get_hint("bandpass_low"))


class TestHelpWidgetsAndAppIntegration(unittest.TestCase):
    """Verifica widgets de hints/ayuda y cobertura completa en Configuración y Procesado."""

    def test_quick_hint_and_help_button_react_to_dynamic_language_change(self) -> None:
        root = ctk.CTk()
        root.withdraw()
        try:
            tr = Translator(AppLanguage.ES)
            entry = ctk.CTkEntry(root)
            entry.pack()
            hint = attach_hint(entry, tr, "lufs_target")
            btn = HelpButton(root, translator=tr, topic="lufs_target")
            btn.pack()

            self.assertIn("EBU R128", hint.get_text())
            self.assertIn("Objetivo de sonoridad", btn.quick_hint.get_text())

            # Registrar idioma futuro y cambiar dinámicamente sin recrear widgets
            tr.register_catalog(
                AppLanguage.EN,
                {
                    "hint.lufs_target": "English LUFS quick hint.",
                    "help.lufs_target.title": "English LUFS Help",
                    "help.lufs_target.body": "Overview\nDetailed English explanation.",
                    "help.button_hint": "Detailed help: {title}",
                    "dialog.help.window_title": "Help — {title}",
                    "dialog.help.summary_label": "Quick summary",
                    "btn.close": "Close",
                },
            )
            tr.set_language(AppLanguage.EN)

            self.assertEqual(hint.get_text(), "English LUFS quick hint.")
            self.assertEqual(btn.quick_hint.get_text(), "Detailed help: English LUFS Help")

            dlg = btn.open_help()
            self.assertIsInstance(dlg, HelpDialog)
            self.assertEqual(dlg.help_title, "English LUFS Help")
            self.assertEqual(dlg.help_summary, "English LUFS quick hint.")
            self.assertEqual(dlg.close_btn.cget("text"), "Close")
            dlg.destroy()
        finally:
            root.destroy()

    def test_normaliza_app_has_hints_and_help_buttons_for_all_entries(self) -> None:
        with patch.object(NormalizaApp, "_startup_check_ffmpeg_async", lambda self: None):
            app = NormalizaApp()
            app.withdraw()
            try:
                expected_settings_topics = {
                    "bandpass_low",
                    "bandpass_high",
                    "norm_mode",
                    "lufs_target",
                    "rms_diff",
                    "language",
                    "media_mode",
                    "parallel_workers",
                    "ffmpeg_tools",
                    "backup",
                }
                self.assertEqual(set(app.help_buttons.keys()), expected_settings_topics)

                expected_table_topics = {
                    "table_selection",
                    "table_profile",
                    "table_track_lr",
                    "table_levels",
                    "table_preview",
                }
                self.assertEqual(
                    set(app.file_table.header_help_buttons.keys()),
                    expected_table_topics,
                )

                # Todas las entradas principales tienen QuickHint adjunto
                hinted_widgets = [
                    app.low_hz_entry,
                    app.high_hz_entry,
                    app.norm_mode_menu,
                    app.lufs_entry,
                    app.rms_diff_entry,
                    app.lang_menu,
                    app.media_mode_menu,
                    app.max_workers_entry,
                    app.btn_ffmpeg_action,
                    app.btn_create_backup,
                    app.btn_save_settings,
                    app.btn_restore_defaults,
                    app.btn_add_files,
                    app.btn_add_folder,
                    app.btn_clear,
                    app.btn_open_dir,
                    app.channel_badge,
                    app.btn_start,
                    app.btn_cancel,
                    app.file_table.select_all_chk,
                ]
                for widget in hinted_widgets:
                    qh = getattr(widget, "_quick_hint", None)
                    self.assertIsInstance(qh, QuickHint)
                    self.assertTrue(qh.get_text(), f"QuickHint vacío para {widget}")

                # Hints dependientes del modo (Vídeo vs Audio) se adaptan dinámicamente
                app.settings.media_mode = MediaMode.VIDEO.value
                self.assertIn(".mp4", app.btn_add_files._quick_hint.get_text())  # type: ignore[attr-defined]
                app.settings.media_mode = MediaMode.AUDIO.value
                self.assertIn(".mp3", app.btn_add_files._quick_hint.get_text())  # type: ignore[attr-defined]

                # Añadir una tarea y verificar hints en los controles de la fila
                probe = MediaProbeResult(
                    source_path=Path("C:/Videos/Prueba/ejemplo.mp4"),
                    file_size_bytes=1024 * 1024,
                    container_format="mp4",
                    video_codec="h264",
                    video_duration_seconds=90.0,
                    audio_streams=[
                        AudioStreamInfo(1, 2, "aac", 48000, track_name="E"),
                        AudioStreamInfo(2, 2, "aac", 48000, track_name="E-S"),
                    ],
                    detected_profile=MediaProfile.VIDEO_MULTITRACK,
                    suggested_target_stream_index=2,
                )
                task = FileTask(
                    source_path=probe.source_path,
                    probe=probe,
                    profile=MediaProfile.VIDEO_MULTITRACK,
                    selected_target_stream_index=2,
                )
                app.file_table.add_task(task)
                slot = app.file_table._visible_rows[task.task_id]
                for row_widget in (
                    slot.select_chk,
                    slot.profile_btn,
                    slot.track_btn,
                    slot.invert_chk,
                    slot.equal_lr_chk,
                    slot.levels_label,
                    slot.preview_btn,
                ):
                    qh = getattr(row_widget, "_quick_hint", None)
                    self.assertIsInstance(qh, QuickHint)
                    self.assertTrue(qh.get_text())

                # Abrir ayuda extensa desde un botón de Configuración y cerrarla
                dlg = app.help_buttons["rms_diff"].open_help()
                self.assertEqual(dlg.topic, "rms_diff")
                self.assertIn("Diferencial", dlg.help_title)
                dlg.destroy()

                # Verificar botón de ayuda en diálogo multipista
                mt_dlg = MultitrackConfirmDialog(app, task, app.translator)
                self.assertIsInstance(mt_dlg.help_btn, HelpButton)
                self.assertEqual(mt_dlg.help_btn.topic, "dialog_multitrack")
                mt_dlg.destroy()
            finally:
                app.destroy()


if __name__ == "__main__":
    unittest.main()
