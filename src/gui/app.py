"""Ventana principal de Normaliza con CustomTkinter (modo oscuro, acento azul)."""

from __future__ import annotations

import logging
from pathlib import Path
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Callable

import customtkinter as ctk

from backup import create_backup
from src import APP_NAME, APP_VERSION
from src.config import (
    BASE_DIR,
    BIN_DIR,
    DEFAULT_BANDPASS_HIGH_HZ,
    DEFAULT_BANDPASS_LOW_HZ,
    DEFAULT_CHANNEL_RMS_DIFF_DB,
    DEFAULT_LUFS_TARGET,
    DEFAULT_MAX_WORKERS,
    DEFAULT_MEDIA_MODE,
    DEFAULT_NORMALIZATION_MODE,
    MAX_MAX_WORKERS,
    MIN_MAX_WORKERS,
    SUPPORTED_AUDIO_EXTENSIONS,
    SUPPORTED_VIDEO_EXTENSIONS,
)
from src.core.models import (
    AppLanguage,
    DspSettings,
    FileTask,
    MediaMode,
    MediaProfile,
    NormalizationMode,
    ProcessCancelledError,
    TaskStatus,
)
from src.core.pipeline import (
    AudioNormalizationPipeline,
    VideoEncoderSpec,
    detect_best_video_encoder,
)
from src.core.probe import probe_media
from src.core.worker import ProcessingWorker
from src.gui.dialogs import PreviewDialog, confirm_multitrack_dialog
from src.gui.file_table import SmartFileTable
from src.gui.help_widgets import HelpButton, attach_hint
from src.i18n.translator import Translator
from src.startup.ffmpeg_manager import FFmpegManager
from src.utils.naming import is_already_normalized, scan_video_folder
from src.utils.settings_store import UserSettings, load_settings, save_settings
from src.utils.win_icon import apply_window_icon

logger = logging.getLogger("normaliza.gui")


class NormalizaApp(ctk.CTk):
    """Aplicación principal de escritorio para gestión de colas y normalización de vídeo."""

    def __init__(self, startup_warnings: list[str] | None = None) -> None:
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        super().__init__()

        self.translator = Translator(AppLanguage.ES)
        self.settings: UserSettings = load_settings()
        self.startup_warnings = startup_warnings or []

        self.ffmpeg_manager = FFmpegManager(BIN_DIR)
        self.ffmpeg_path: Path | None = None
        self.ffprobe_path: Path | None = None
        self.pipeline: AudioNormalizationPipeline | None = None
        self.worker: ProcessingWorker | None = None

        self.tasks: list[FileTask] = []
        self._active_cancel_event: threading.Event | None = None
        self._busy: bool = False
        self._indeterminate_active: bool = False
        self.help_buttons: dict[str, HelpButton] = {}

        self.title(f"{self.translator.t('app.title')} ({APP_VERSION})")
        self.geometry("1180x700")
        self.minsize(980, 580)
        apply_window_icon(self)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._build_header()
        self._build_tabs()
        self._build_footer_activity_bar()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(150, self._startup_check_ffmpeg_async)

    def _build_header(self) -> None:
        hdr = ctk.CTkFrame(self, fg_color="#0F172A", corner_radius=0, height=58)
        hdr.grid(row=0, column=0, sticky="ew")
        hdr.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            hdr,
            text=f"{APP_NAME}  v{APP_VERSION}",
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color="#F8FAFC",
            anchor="w",
        ).grid(row=0, column=0, padx=18, pady=(8, 0), sticky="w")

        self.subtitle_label = ctk.CTkLabel(
            hdr,
            text=self._subtitle_text(),
            font=ctk.CTkFont(size=12),
            text_color="#60A5FA",
            anchor="w",
        )
        self.subtitle_label.grid(row=1, column=0, padx=18, pady=(0, 8), sticky="w")

    def _build_tabs(self) -> None:
        self.tabview = ctk.CTkTabview(self, fg_color="#0B1220")
        self.tabview.grid(row=1, column=0, sticky="nsew", padx=12, pady=(6, 6))

        tab_proc = self.tabview.add(self.translator.t("tab.process"))
        tab_cfg = self.tabview.add(self.translator.t("tab.settings"))

        self._build_process_tab(tab_proc)
        self._build_settings_tab(tab_cfg)

    def _build_process_tab(self, parent: ctk.CTkFrame) -> None:
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(1, weight=1)

        toolbar = ctk.CTkFrame(parent, fg_color="transparent")
        toolbar.grid(row=0, column=0, sticky="ew", padx=6, pady=(6, 8))

        self.btn_add_files = ctk.CTkButton(
            toolbar,
            text=self._add_files_btn_text(),
            command=self._on_add_files,
            width=140,
        )
        self.btn_add_files.pack(side="left", padx=(0, 8))
        attach_hint(
            self.btn_add_files,
            self.translator,
            lambda: "add_files_audio" if self._is_audio_mode() else "add_files_video",
        )

        self.btn_add_folder = ctk.CTkButton(
            toolbar,
            text=self.translator.t("btn.add_folder"),
            command=self._on_add_folder,
            width=140,
        )
        self.btn_add_folder.pack(side="left", padx=(0, 8))
        attach_hint(
            self.btn_add_folder,
            self.translator,
            lambda: "add_folder_audio" if self._is_audio_mode() else "add_folder_video",
        )

        self.btn_clear = ctk.CTkButton(
            toolbar,
            text=self.translator.t("btn.clear_list"),
            fg_color="#334155",
            hover_color="#475569",
            command=self._on_clear_list,
            width=120,
        )
        self.btn_clear.pack(side="left", padx=(0, 8))
        attach_hint(self.btn_clear, self.translator, "clear_list")

        self.btn_open_dir = ctk.CTkButton(
            toolbar,
            text=self.translator.t("btn.open_output_dir"),
            fg_color="#334155",
            hover_color="#475569",
            command=self._on_open_folder,
            width=120,
        )
        self.btn_open_dir.pack(side="left")
        attach_hint(self.btn_open_dir, self.translator, "open_output_dir")

        self.channel_badge = ctk.CTkLabel(
            toolbar,
            text=self._target_badge_text(),
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#38BDF8",
        )
        self.channel_badge.pack(side="right", padx=6)
        attach_hint(self.channel_badge, self.translator, "channel_badge")

        self.file_table = SmartFileTable(
            parent,
            translator=self.translator,
            on_profile_change=self._on_profile_change,
            on_invert_change=self._on_invert_change,
            on_equal_lr_change=self._on_equal_lr_change,
            on_select_track=self._on_select_track,
            on_preview=self._on_preview_task,
            on_selection_change=self._on_selection_change,
        )
        self.file_table.set_empty_message(self._empty_table_text())
        self.file_table.grid(row=1, column=0, sticky="nsew", padx=4, pady=(0, 4))

    def _build_settings_tab(self, parent: ctk.CTkFrame) -> None:
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(0, weight=1)
        parent.grid_rowconfigure(1, weight=0)

        cols_frame = ctk.CTkFrame(parent, fg_color="transparent")
        cols_frame.grid(row=0, column=0, sticky="nsew", padx=8, pady=(6, 4))
        cols_frame.grid_columnconfigure(0, weight=1, uniform="settings_cols")
        cols_frame.grid_columnconfigure(1, weight=1, uniform="settings_cols")
        cols_frame.grid_rowconfigure(0, weight=1)

        col_left = ctk.CTkFrame(cols_frame, fg_color="transparent")
        col_left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        col_left.grid_columnconfigure(0, weight=1)

        col_right = ctk.CTkFrame(cols_frame, fg_color="transparent")
        col_right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        col_right.grid_columnconfigure(0, weight=1)

        # Columna izquierda — 1) Filtro pasa banda
        bp_card = ctk.CTkFrame(col_left, fg_color="#0F172A", corner_radius=10)
        bp_card.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        bp_card.grid_columnconfigure(2, weight=1)

        ctk.CTkLabel(
            bp_card,
            text=self.translator.t("settings.bandpass_title"),
            font=ctk.CTkFont(size=13, weight="bold"),
        ).grid(row=0, column=0, columnspan=4, sticky="w", padx=14, pady=(6, 1))

        ctk.CTkLabel(
            bp_card,
            text=self.translator.t("settings.bandpass_help"),
            font=ctk.CTkFont(size=11),
            text_color="#94A3B8",
            wraplength=420,
            justify="left",
            anchor="w",
        ).grid(row=1, column=0, columnspan=4, sticky="w", padx=14, pady=(0, 4))

        self.low_hz_var = ctk.StringVar(value=str(self.settings.bandpass_low_hz))
        self.high_hz_var = ctk.StringVar(value=str(self.settings.bandpass_high_hz))

        low_hz_lbl = ctk.CTkLabel(bp_card, text=self.translator.t("settings.low_hz"), font=ctk.CTkFont(size=12))
        low_hz_lbl.grid(row=2, column=0, padx=(14, 6), pady=(0, 4), sticky="w")
        self.low_hz_entry = ctk.CTkEntry(bp_card, textvariable=self.low_hz_var, width=66, height=24)
        self.low_hz_entry.grid(row=2, column=1, padx=(0, 8), pady=(0, 4), sticky="w")
        ctk.CTkLabel(
            bp_card,
            text=self.translator.t("settings.low_hz_hint"),
            font=ctk.CTkFont(size=11),
            text_color="#94A3B8",
        ).grid(row=2, column=2, padx=(0, 6), pady=(0, 4), sticky="w")
        self.help_buttons["bandpass_low"] = HelpButton(bp_card, translator=self.translator, topic="bandpass_low")
        self.help_buttons["bandpass_low"].grid(row=2, column=3, padx=(0, 12), pady=(0, 4), sticky="e")
        attach_hint(low_hz_lbl, self.translator, "bandpass_low")
        attach_hint(self.low_hz_entry, self.translator, "bandpass_low")

        high_hz_lbl = ctk.CTkLabel(bp_card, text=self.translator.t("settings.high_hz"), font=ctk.CTkFont(size=12))
        high_hz_lbl.grid(row=3, column=0, padx=(14, 6), pady=(0, 6), sticky="w")
        self.high_hz_entry = ctk.CTkEntry(bp_card, textvariable=self.high_hz_var, width=66, height=24)
        self.high_hz_entry.grid(row=3, column=1, padx=(0, 8), pady=(0, 6), sticky="w")
        ctk.CTkLabel(
            bp_card,
            text=self.translator.t("settings.high_hz_hint"),
            font=ctk.CTkFont(size=11),
            text_color="#94A3B8",
        ).grid(row=3, column=2, padx=(0, 6), pady=(0, 6), sticky="w")
        self.help_buttons["bandpass_high"] = HelpButton(bp_card, translator=self.translator, topic="bandpass_high")
        self.help_buttons["bandpass_high"].grid(row=3, column=3, padx=(0, 12), pady=(0, 6), sticky="e")
        attach_hint(high_hz_lbl, self.translator, "bandpass_high")
        attach_hint(self.high_hz_entry, self.translator, "bandpass_high")

        # Columna izquierda — 2) Modo de normalización (LUFS / Pico) y diferencial L/R
        norm_card = ctk.CTkFrame(col_left, fg_color="#0F172A", corner_radius=10)
        norm_card.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        norm_card.grid_columnconfigure(2, weight=1)

        ctk.CTkLabel(
            norm_card,
            text=self.translator.t("settings.norm_title"),
            font=ctk.CTkFont(size=13, weight="bold"),
        ).grid(row=0, column=0, columnspan=4, sticky="w", padx=14, pady=(6, 1))

        ctk.CTkLabel(
            norm_card,
            text=self.translator.t("settings.norm_help"),
            font=ctk.CTkFont(size=11),
            text_color="#94A3B8",
            wraplength=420,
            justify="left",
            anchor="w",
        ).grid(row=1, column=0, columnspan=4, sticky="w", padx=14, pady=(0, 4))

        self._norm_label_to_mode = {
            self.translator.t("settings.norm_mode_lufs"): NormalizationMode.LUFS.value,
            self.translator.t("settings.norm_mode_peak"): NormalizationMode.PEAK.value,
        }
        self._norm_mode_to_label = {v: k for k, v in self._norm_label_to_mode.items()}
        initial_norm_label = self._norm_mode_to_label.get(
            self.settings.normalization_mode,
            self.translator.t("settings.norm_mode_lufs"),
        )
        self.norm_mode_var = ctk.StringVar(value=initial_norm_label)
        self.lufs_target_var = ctk.StringVar(value=f"{self.settings.lufs_target:.1f}")

        norm_mode_lbl = ctk.CTkLabel(
            norm_card,
            text=self.translator.t("settings.norm_mode_label"),
            font=ctk.CTkFont(size=12),
        )
        norm_mode_lbl.grid(row=2, column=0, padx=(14, 6), pady=(0, 4), sticky="w")
        self.norm_mode_menu = ctk.CTkOptionMenu(
            norm_card,
            values=list(self._norm_label_to_mode.keys()),
            variable=self.norm_mode_var,
            width=250,
            height=24,
            command=self._on_norm_mode_selected,
        )
        self.norm_mode_menu.grid(row=2, column=1, columnspan=2, padx=(0, 6), pady=(0, 4), sticky="w")
        self.help_buttons["norm_mode"] = HelpButton(norm_card, translator=self.translator, topic="norm_mode")
        self.help_buttons["norm_mode"].grid(row=2, column=3, padx=(0, 12), pady=(0, 4), sticky="e")
        attach_hint(norm_mode_lbl, self.translator, "norm_mode")
        attach_hint(self.norm_mode_menu, self.translator, "norm_mode")

        lufs_lbl = ctk.CTkLabel(
            norm_card,
            text=self.translator.t("settings.lufs_target_label"),
            font=ctk.CTkFont(size=12),
        )
        lufs_lbl.grid(row=3, column=0, padx=(14, 6), pady=(0, 4), sticky="w")
        self.lufs_entry = ctk.CTkEntry(norm_card, textvariable=self.lufs_target_var, width=66, height=24)
        self.lufs_entry.grid(row=3, column=1, padx=(0, 8), pady=(0, 4), sticky="w")
        ctk.CTkLabel(
            norm_card,
            text=self.translator.t("settings.lufs_target_hint"),
            font=ctk.CTkFont(size=11),
            text_color="#94A3B8",
        ).grid(row=3, column=2, padx=(0, 6), pady=(0, 4), sticky="w")
        self.help_buttons["lufs_target"] = HelpButton(norm_card, translator=self.translator, topic="lufs_target")
        self.help_buttons["lufs_target"].grid(row=3, column=3, padx=(0, 12), pady=(0, 4), sticky="e")
        attach_hint(lufs_lbl, self.translator, "lufs_target")
        attach_hint(self.lufs_entry, self.translator, "lufs_target")
        self._sync_lufs_entry_state()

        self.rms_diff_var = ctk.StringVar(value=f"{self.settings.channel_rms_diff_db:.1f}")
        rms_diff_lbl = ctk.CTkLabel(
            norm_card,
            text=self.translator.t("settings.rms_diff_short_label"),
            font=ctk.CTkFont(size=12),
        )
        rms_diff_lbl.grid(row=4, column=0, padx=(14, 6), pady=(0, 6), sticky="w")
        self.rms_diff_entry = ctk.CTkEntry(norm_card, textvariable=self.rms_diff_var, width=66, height=24)
        self.rms_diff_entry.grid(row=4, column=1, padx=(0, 8), pady=(0, 6), sticky="w")
        ctk.CTkLabel(
            norm_card,
            text=self.translator.t("settings.rms_diff_hint"),
            font=ctk.CTkFont(size=11),
            text_color="#94A3B8",
        ).grid(row=4, column=2, padx=(0, 6), pady=(0, 6), sticky="w")
        self.help_buttons["rms_diff"] = HelpButton(norm_card, translator=self.translator, topic="rms_diff")
        self.help_buttons["rms_diff"].grid(row=4, column=3, padx=(0, 12), pady=(0, 6), sticky="e")
        attach_hint(rms_diff_lbl, self.translator, "rms_diff")
        attach_hint(self.rms_diff_entry, self.translator, "rms_diff")

        # Columna izquierda — 3) Idioma (fase posterior a depuración)
        lang_card = ctk.CTkFrame(col_left, fg_color="#0F172A", corner_radius=10)
        lang_card.grid(row=2, column=0, sticky="nsew")

        ctk.CTkLabel(
            lang_card,
            text=self.translator.t("settings.language_title"),
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(anchor="w", padx=14, pady=(6, 2))

        lang_row = ctk.CTkFrame(lang_card, fg_color="transparent")
        lang_row.pack(fill="x", padx=(14, 12), pady=(1, 3))
        lang_lbl = ctk.CTkLabel(
            lang_row,
            text=self.translator.t("settings.language_label"),
            font=ctk.CTkFont(size=12),
        )
        lang_lbl.pack(side="left", padx=(0, 10))
        default_lang_opt = self.translator.t("settings.language_default_option")
        self.lang_menu = ctk.CTkOptionMenu(
            lang_row,
            values=[default_lang_opt, "English", "Français", "Deutsch", "Italiano"],
            state="disabled",
            width=210,
            height=24,
        )
        self.lang_menu.set(default_lang_opt)
        self.lang_menu.pack(side="left")
        self.help_buttons["language"] = HelpButton(lang_row, translator=self.translator, topic="language")
        self.help_buttons["language"].pack(side="right")
        attach_hint(lang_lbl, self.translator, "language")
        attach_hint(self.lang_menu, self.translator, "language")

        ctk.CTkLabel(
            lang_card,
            text=self.translator.t("settings.language_help"),
            font=ctk.CTkFont(size=11),
            text_color="#94A3B8",
            wraplength=420,
            justify="left",
            anchor="w",
        ).pack(anchor="w", padx=14, pady=(2, 6))

        # Columna derecha — 1) Tipo de archivos (Vídeo MP4 / Audio MP3)
        media_card = ctk.CTkFrame(col_right, fg_color="#0F172A", corner_radius=10)
        media_card.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        media_card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            media_card,
            text=self.translator.t("settings.media_mode_title"),
            font=ctk.CTkFont(size=13, weight="bold"),
        ).grid(row=0, column=0, columnspan=3, sticky="w", padx=14, pady=(8, 2))

        ctk.CTkLabel(
            media_card,
            text=self.translator.t("settings.media_mode_help"),
            font=ctk.CTkFont(size=11),
            text_color="#94A3B8",
            wraplength=420,
            justify="left",
            anchor="w",
        ).grid(row=1, column=0, columnspan=3, sticky="w", padx=14, pady=(0, 6))

        self._media_label_to_mode = {
            self.translator.t("settings.media_mode_video"): MediaMode.VIDEO.value,
            self.translator.t("settings.media_mode_audio"): MediaMode.AUDIO.value,
        }
        self._media_mode_to_label = {v: k for k, v in self._media_label_to_mode.items()}
        initial_media_label = self._media_mode_to_label.get(
            self.settings.media_mode,
            self.translator.t("settings.media_mode_video"),
        )
        self.media_mode_var = ctk.StringVar(value=initial_media_label)

        media_mode_lbl = ctk.CTkLabel(
            media_card,
            text=self.translator.t("settings.media_mode_label"),
            font=ctk.CTkFont(size=12),
        )
        media_mode_lbl.grid(row=2, column=0, padx=(14, 8), pady=(0, 8), sticky="w")

        self.media_mode_menu = ctk.CTkOptionMenu(
            media_card,
            values=list(self._media_label_to_mode.keys()),
            variable=self.media_mode_var,
            width=255,
            height=25,
            command=self._on_media_mode_selected,
        )
        self.media_mode_menu.grid(row=2, column=1, padx=(0, 6), pady=(0, 8), sticky="w")
        self.help_buttons["media_mode"] = HelpButton(media_card, translator=self.translator, topic="media_mode")
        self.help_buttons["media_mode"].grid(row=2, column=2, padx=(0, 12), pady=(0, 8), sticky="e")
        attach_hint(media_mode_lbl, self.translator, "media_mode")
        attach_hint(self.media_mode_menu, self.translator, "media_mode")

        # Columna derecha — 2) Rendimiento, paralelismo y aceleración por GPU
        perf_card = ctk.CTkFrame(col_right, fg_color="#0F172A", corner_radius=10)
        perf_card.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        perf_card.grid_columnconfigure(2, weight=1)

        ctk.CTkLabel(
            perf_card,
            text=self.translator.t("settings.perf_title"),
            font=ctk.CTkFont(size=13, weight="bold"),
        ).grid(row=0, column=0, columnspan=4, sticky="w", padx=14, pady=(8, 2))

        ctk.CTkLabel(
            perf_card,
            text=self.translator.t("settings.perf_help"),
            font=ctk.CTkFont(size=11),
            text_color="#94A3B8",
            wraplength=420,
            justify="left",
            anchor="w",
        ).grid(row=1, column=0, columnspan=4, sticky="w", padx=14, pady=(0, 6))

        self.max_workers_var = ctk.StringVar(value=str(self.settings.max_workers))
        max_workers_lbl = ctk.CTkLabel(
            perf_card,
            text=self.translator.t("settings.parallel_workers_label"),
            font=ctk.CTkFont(size=12),
        )
        max_workers_lbl.grid(row=2, column=0, padx=(14, 8), pady=(0, 6), sticky="w")
        self.max_workers_entry = ctk.CTkEntry(perf_card, textvariable=self.max_workers_var, width=70, height=25)
        self.max_workers_entry.grid(row=2, column=1, padx=(0, 10), pady=(0, 6), sticky="w")
        ctk.CTkLabel(
            perf_card,
            text=self.translator.t("settings.parallel_workers_hint"),
            font=ctk.CTkFont(size=11),
            text_color="#94A3B8",
        ).grid(row=2, column=2, padx=(0, 6), pady=(0, 6), sticky="w")
        self.help_buttons["parallel_workers"] = HelpButton(
            perf_card,
            translator=self.translator,
            topic="parallel_workers",
        )
        self.help_buttons["parallel_workers"].grid(row=2, column=3, padx=(0, 12), pady=(0, 6), sticky="e")
        attach_hint(max_workers_lbl, self.translator, "parallel_workers")
        attach_hint(self.max_workers_entry, self.translator, "parallel_workers")

        self.hw_accel_info_lbl = ctk.CTkLabel(
            perf_card,
            text=self.translator.t("settings.hw_detecting"),
            font=ctk.CTkFont(size=11),
            text_color="#CBD5E1",
            wraplength=420,
            justify="left",
            anchor="w",
        )
        self.hw_accel_info_lbl.grid(row=3, column=0, columnspan=4, sticky="w", padx=14, pady=(0, 8))
        attach_hint(self.hw_accel_info_lbl, self.translator, "parallel_workers")

        # Columna derecha — 3) Entorno, FFmpeg y Backups
        tools_card = ctk.CTkFrame(col_right, fg_color="#0F172A", corner_radius=10)
        tools_card.grid(row=2, column=0, sticky="nsew")

        ctk.CTkLabel(
            tools_card,
            text=self.translator.t("settings.tools_title"),
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(anchor="w", padx=14, pady=(8, 4))

        self.ffmpeg_info_lbl = ctk.CTkLabel(
            tools_card,
            text=self.translator.t("status.checking_ffmpeg"),
            font=ctk.CTkFont(size=11),
            text_color="#CBD5E1",
            wraplength=420,
            justify="left",
            anchor="w",
        )
        self.ffmpeg_info_lbl.pack(anchor="w", padx=14, pady=(0, 6))

        req_text = (
            " | ".join(self.startup_warnings)
            if self.startup_warnings
            else self.translator.t("settings.requirements_ok")
        )
        req_color = "#F59E0B" if self.startup_warnings else "#22C55E"
        ctk.CTkLabel(
            tools_card,
            text=req_text,
            font=ctk.CTkFont(size=11),
            text_color=req_color,
            wraplength=420,
            justify="left",
            anchor="w",
        ).pack(anchor="w", padx=14, pady=(0, 8))

        tools_btns = ctk.CTkFrame(tools_card, fg_color="transparent")
        tools_btns.pack(anchor="w", padx=14, pady=(0, 10))

        self.btn_ffmpeg_action = ctk.CTkButton(
            tools_btns,
            text=self.translator.t("btn.check_ffmpeg"),
            width=184,
            height=28,
            command=self._on_check_or_download_ffmpeg,
        )
        self.btn_ffmpeg_action.pack(side="left", padx=(0, 4))
        attach_hint(self.btn_ffmpeg_action, self.translator, "ffmpeg_tools")
        self.help_buttons["ffmpeg_tools"] = HelpButton(tools_btns, translator=self.translator, topic="ffmpeg_tools")
        self.help_buttons["ffmpeg_tools"].pack(side="left", padx=(0, 10))

        self.btn_create_backup = ctk.CTkButton(
            tools_btns,
            text=self.translator.t("btn.create_backup"),
            fg_color="#334155",
            hover_color="#475569",
            width=164,
            height=28,
            command=self._on_create_backup,
        )
        self.btn_create_backup.pack(side="left", padx=(0, 4))
        attach_hint(self.btn_create_backup, self.translator, "backup")
        self.help_buttons["backup"] = HelpButton(tools_btns, translator=self.translator, topic="backup")
        self.help_buttons["backup"].pack(side="left")

        # Barra inferior fija para guardar o restaurar todos los ajustes
        actions_bar = ctk.CTkFrame(parent, fg_color="#0F172A", corner_radius=10)
        actions_bar.grid(row=1, column=0, sticky="ew", padx=8, pady=(2, 6))

        self.btn_save_settings = ctk.CTkButton(
            actions_bar,
            text=self.translator.t("btn.save"),
            width=160,
            height=30,
            command=self._on_save_settings,
        )
        self.btn_save_settings.pack(side="left", padx=(14, 10), pady=8)
        attach_hint(self.btn_save_settings, self.translator, "save_settings")

        self.btn_restore_defaults = ctk.CTkButton(
            actions_bar,
            text=self.translator.t("btn.restore_defaults"),
            fg_color="#334155",
            hover_color="#475569",
            width=210,
            height=30,
            command=self._on_restore_defaults,
        )
        self.btn_restore_defaults.pack(side="left", pady=8)
        attach_hint(self.btn_restore_defaults, self.translator, "restore_defaults")

    def _build_footer_activity_bar(self) -> None:
        footer = ctk.CTkFrame(self, fg_color="#0F172A", corner_radius=0, height=74)
        footer.grid(row=2, column=0, sticky="ew")
        footer.grid_columnconfigure(0, weight=1)

        left_box = ctk.CTkFrame(footer, fg_color="transparent")
        left_box.grid(row=0, column=0, sticky="ew", padx=16, pady=10)
        left_box.grid_columnconfigure(0, weight=1)

        self.activity_label = ctk.CTkLabel(
            left_box,
            text=self._ready_status_text(),
            font=ctk.CTkFont(size=12),
            text_color="#E2E8F0",
            anchor="w",
        )
        self.activity_label.grid(row=0, column=0, sticky="ew", pady=(0, 5))

        self.global_progress = ctk.CTkProgressBar(left_box, height=10)
        self.global_progress.grid(row=1, column=0, sticky="ew")
        self.global_progress.set(0.0)

        right_box = ctk.CTkFrame(footer, fg_color="transparent")
        right_box.grid(row=0, column=1, sticky="e", padx=16, pady=10)

        self.btn_start = ctk.CTkButton(
            right_box,
            text=self.translator.t("btn.start"),
            width=175,
            height=36,
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._on_start_processing,
        )
        self.btn_start.pack(side="left", padx=(0, 10))
        attach_hint(self.btn_start, self.translator, "start_processing")

        self.btn_cancel = ctk.CTkButton(
            right_box,
            text=self.translator.t("btn.cancel"),
            width=120,
            height=36,
            fg_color="#DC2626",
            hover_color="#991B1B",
            state="disabled",
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._on_cancel_active_operation,
        )
        self.btn_cancel.pack(side="left")
        attach_hint(self.btn_cancel, self.translator, "cancel_operation")

    # ------------------------------------------------------------------
    # Indicador de actividad y cancelación universal
    # ------------------------------------------------------------------

    def _begin_activity(
        self,
        message: str,
        cancel_event: threading.Event,
        indeterminate: bool = True,
    ) -> None:
        self._busy = True
        self._active_cancel_event = cancel_event
        self.activity_label.configure(text=message)
        if indeterminate:
            self._indeterminate_active = True
            self.global_progress.configure(mode="indeterminate")
            self.global_progress.start()
        else:
            self._indeterminate_active = False
            self.global_progress.stop()
            self.global_progress.configure(mode="determinate")
            self.global_progress.set(0.0)

        self.btn_cancel.configure(state="normal")
        self.btn_start.configure(state="disabled")
        self.btn_add_files.configure(state="disabled")
        self.btn_add_folder.configure(state="disabled")
        self.btn_clear.configure(state="disabled")
        self.btn_ffmpeg_action.configure(state="disabled")
        self.file_table.set_controls_enabled(False)

    def _safe_after(self, callback: Callable[[], None]) -> None:
        try:
            if self.winfo_exists():
                self.after(0, callback)
        except tk.TclError:
            pass

    def _update_activity(self, message: str, progress: float | None = None) -> None:
        if not self.winfo_exists():
            return
        self.activity_label.configure(text=message)
        if progress is not None:
            if self._indeterminate_active:
                self._indeterminate_active = False
                self.global_progress.stop()
                self.global_progress.configure(mode="determinate")
            self.global_progress.set(max(0.0, min(1.0, progress)))

    def _end_activity(self, final_message: str, final_progress: float = 0.0) -> None:
        if not self.winfo_exists():
            return
        if self._indeterminate_active:
            self._indeterminate_active = False
            self.global_progress.stop()
        self.global_progress.configure(mode="determinate")
        self.global_progress.set(final_progress)
        self.activity_label.configure(text=final_message)

        self._busy = False
        self._active_cancel_event = None
        self.btn_cancel.configure(state="disabled")
        self.btn_start.configure(state="normal")
        self.btn_add_files.configure(state="normal")
        self.btn_add_folder.configure(state="normal")
        self.btn_clear.configure(state="normal")
        self.btn_ffmpeg_action.configure(state="normal")
        self.file_table.set_controls_enabled(True)

    def _on_cancel_active_operation(self) -> None:
        if self._active_cancel_event is not None:
            self._active_cancel_event.set()
        if self.worker is not None and self.worker.is_running:
            self.worker.cancel()
        self.activity_label.configure(text=self.translator.t("status.cancelling"))
        self.btn_cancel.configure(state="disabled")

    # ------------------------------------------------------------------
    # FFmpeg arranque / comprobación / descarga
    # ------------------------------------------------------------------

    def _startup_check_ffmpeg_async(self) -> None:
        cancel_ev = threading.Event()
        self._begin_activity(self.translator.t("status.checking_ffmpeg"), cancel_ev, indeterminate=True)

        def run() -> None:
            ff, fp = self.ffmpeg_manager.locate_ffmpeg()
            if ff and fp:
                local_ver = self.ffmpeg_manager.get_local_version(ff)
                video_encoder = None if cancel_ev.is_set() else detect_best_video_encoder(ff)
                latest_ver = (
                    None
                    if cancel_ev.is_set()
                    else self.ffmpeg_manager.check_latest_version(timeout_seconds=3.5)
                )
                self._safe_after(
                    lambda: self._on_ffmpeg_checked(
                        ff,
                        fp,
                        local_ver,
                        latest_ver,
                        cancel_ev.is_set(),
                        video_encoder=video_encoder,
                    )
                )
            else:
                self._safe_after(lambda: self._on_ffmpeg_missing(cancel_ev.is_set()))

        threading.Thread(target=run, daemon=True).start()

    def _on_ffmpeg_checked(
        self,
        ff: Path,
        fp: Path,
        local_ver: str | None,
        latest_ver: str | None,
        was_cancelled: bool,
        video_encoder: VideoEncoderSpec | None = None,
    ) -> None:
        if not self.winfo_exists():
            return
        self.ffmpeg_path = ff
        self.ffprobe_path = fp
        self.pipeline = AudioNormalizationPipeline(ff, fp, video_encoder=video_encoder)

        ver_txt = local_ver or "desconocida"
        info = self.translator.t("settings.ffmpeg_status_ok", version=ver_txt, path=str(ff))
        if latest_ver and self.ffmpeg_manager.is_update_available(local_ver, latest_ver):
            info += f"  (Nueva versión disponible: {latest_ver})"
            self.btn_ffmpeg_action.configure(text=f"Actualizar FFmpeg a {latest_ver}")
        self.ffmpeg_info_lbl.configure(text=info, text_color="#22C55E")

        if video_encoder is not None:
            if video_encoder.is_hardware:
                hw_txt = self.translator.t(
                    "settings.hw_ready_gpu",
                    label=video_encoder.label,
                    encoder=video_encoder.name,
                )
                hw_color = "#22C55E"
            else:
                hw_txt = self.translator.t("settings.hw_ready_cpu", label=video_encoder.label)
                hw_color = "#CBD5E1"
            self.hw_accel_info_lbl.configure(text=hw_txt, text_color=hw_color)

        msg = self.translator.t("status.cancelled") if was_cancelled else self._ready_status_text()
        self._end_activity(msg, 0.0)

    def _on_ffmpeg_missing(self, was_cancelled: bool) -> None:
        if not self.winfo_exists():
            return
        self.ffmpeg_info_lbl.configure(
            text=self.translator.t("settings.ffmpeg_status_missing"),
            text_color="#F59E0B",
        )
        self.hw_accel_info_lbl.configure(
            text="Aceleración de vídeo: pendiente de instalar FFmpeg",
            text_color="#F59E0B",
        )
        self.btn_ffmpeg_action.configure(text=self.translator.t("btn.download_ffmpeg"))
        self._end_activity(self._ready_status_text(), 0.0)
        if not was_cancelled:
            if messagebox.askyesno(
                APP_NAME,
                "No se ha encontrado ffmpeg.exe / ffprobe.exe.\n¿Quieres descargarlos ahora en la carpeta bin/?",
            ):
                self._start_download_ffmpeg()

    def _on_check_or_download_ffmpeg(self) -> None:
        if self._busy:
            return
        ff, fp = self.ffmpeg_manager.locate_ffmpeg()
        if not ff or not fp:
            self._start_download_ffmpeg()
            return

        local_ver = self.ffmpeg_manager.get_local_version(ff)
        video_encoder = detect_best_video_encoder(ff)
        latest_ver = self.ffmpeg_manager.check_latest_version(timeout_seconds=4.0)
        if latest_ver and self.ffmpeg_manager.is_update_available(local_ver, latest_ver):
            if messagebox.askyesno(
                APP_NAME,
                f"Versión local: {local_ver}\nÚltima versión disponible: {latest_ver}\n¿Descargar actualización en bin/?",
            ):
                self._start_download_ffmpeg()
        else:
            self._on_ffmpeg_checked(ff, fp, local_ver, latest_ver, False, video_encoder=video_encoder)
            messagebox.showinfo(APP_NAME, f"FFmpeg está listo (versión {local_ver or 'detectada'}).")

    def _start_download_ffmpeg(self) -> None:
        cancel_ev = threading.Event()
        self._begin_activity(
            self.translator.t("status.downloading_ffmpeg", percent=0.0),
            cancel_ev,
            indeterminate=False,
        )

        def run() -> None:
            try:
                ff, fp = self.ffmpeg_manager.download_ffmpeg(
                    progress_callback=lambda r: self.after(
                        0,
                        lambda v=r: self._update_activity(
                            self.translator.t("status.downloading_ffmpeg", percent=v * 100.0),
                            v,
                        ),
                    ),
                    cancel_event=cancel_ev,
                )
                ver = self.ffmpeg_manager.get_local_version(ff)
                video_encoder = detect_best_video_encoder(ff)
                self.after(
                    0,
                    lambda: self._on_ffmpeg_checked(ff, fp, ver, ver, False, video_encoder=video_encoder),
                )
            except ProcessCancelledError:
                self.after(0, lambda: self._end_activity(self.translator.t("status.cancelled"), 0.0))
            except Exception as exc:
                self.after(
                    0,
                    lambda msg=str(exc): (
                        self._end_activity(f"Error descargando FFmpeg: {msg}", 0.0),
                        messagebox.showerror(APP_NAME, f"Error descargando FFmpeg:\n{msg}"),
                    ),
                )

        threading.Thread(target=run, daemon=True).start()

    # ------------------------------------------------------------------
    # Carga e inspección de vídeos (con indicador + Cancelar)
    # ------------------------------------------------------------------

    def _on_add_files(self) -> None:
        if self._busy:
            return
        initial_dir = self.settings.last_dir or str(BASE_DIR)
        if self._is_audio_mode():
            audio_glob = " ".join(f"*{ext}" for ext in sorted(SUPPORTED_AUDIO_EXTENSIONS))
            title = "Seleccionar archivos de audio"
            filetypes = [("Audios compatibles", audio_glob), ("Todos", "*.*")]
        else:
            video_glob = " ".join(f"*{ext}" for ext in sorted(SUPPORTED_VIDEO_EXTENSIONS))
            title = "Seleccionar archivos de vídeo"
            filetypes = [("Vídeos compatibles", video_glob), ("Todos", "*.*")]
        paths = filedialog.askopenfilenames(
            title=title,
            initialdir=initial_dir,
            filetypes=filetypes,
        )
        if paths:
            selected = [Path(p) for p in paths]
            self.settings.last_dir = str(selected[0].parent)
            save_settings(self.settings)
            self._enqueue_probe_paths(selected)

    def _on_add_folder(self) -> None:
        if self._busy:
            return
        initial_dir = self.settings.last_dir or str(BASE_DIR)
        is_audio = self._is_audio_mode()
        title = "Seleccionar carpeta con audios" if is_audio else "Seleccionar carpeta con vídeos"
        folder = filedialog.askdirectory(title=title, initialdir=initial_dir)
        if not folder:
            return
        folder_path = Path(folder)
        self.settings.last_dir = str(folder_path)
        save_settings(self.settings)

        found, skipped_n, skipped_orig = scan_video_folder(
            folder_path,
            extensions=self._active_extensions(),
        )
        if not found:
            details: list[str] = []
            if skipped_n:
                details.append(f"{skipped_n} ya procesado(s) (*_N)")
            if skipped_orig:
                details.append(f"{skipped_orig} carpeta(s) Original excluida(s)")
            extra = f"\nOmitidos: {', '.join(details)}." if details else ""
            noun = "audios" if is_audio else "vídeos"
            messagebox.showinfo(
                APP_NAME,
                f"No se encontraron {noun} pendientes en esa carpeta ni sus subcarpetas.{extra}",
            )
            return
        self._enqueue_probe_paths(found, pre_skipped_n=skipped_n, pre_skipped_orig=skipped_orig)

    def _enqueue_probe_paths(
        self,
        paths: list[Path],
        pre_skipped_n: int = 0,
        pre_skipped_orig: int = 0,
    ) -> None:
        if not self.ffprobe_path or not self.ffmpeg_path:
            messagebox.showwarning(APP_NAME, "FFmpeg/FFprobe no están disponibles todavía.")
            return

        active_mode = self._current_media_mode()
        active_exts = self._active_extensions()
        existing = {t.source_path.resolve() for t in self.tasks}
        new_paths: list[Path] = []
        skipped_n = pre_skipped_n
        for p in paths:
            if p.suffix.lower() not in active_exts:
                continue
            if is_already_normalized(p):
                skipped_n += 1
                continue
            if p.resolve() not in existing:
                new_paths.append(p)

        if not new_paths:
            if skipped_n:
                messagebox.showinfo(
                    APP_NAME,
                    f"Se omitieron {skipped_n} archivo(s) con sufijo _N (ya procesados).",
                )
            return

        cancel_ev = threading.Event()
        total = len(new_paths)
        self._begin_activity(
            self.translator.t("status.scanning_files", current=1, total=total, name=new_paths[0].name),
            cancel_ev,
            indeterminate=False,
        )

        def run() -> None:
            added: list[FileTask] = []
            errors: list[str] = []
            for idx, path in enumerate(new_paths, start=1):
                if cancel_ev.is_set():
                    break
                self._safe_after(
                    lambda i=idx, n=path.name, ev=cancel_ev: (
                        self._update_activity(
                            self.translator.t("status.scanning_files", current=i, total=total, name=n),
                            (i - 1) / max(1, total),
                        )
                        if not ev.is_set()
                        else None
                    )
                )
                try:
                    probe = probe_media(
                        path,
                        ffprobe_path=self.ffprobe_path,  # type: ignore[arg-type]
                        ffmpeg_path=self.ffmpeg_path,
                        target_language=AppLanguage.ES,
                        cancel_event=cancel_ev,
                        media_mode=active_mode,
                    )
                    profile = probe.detected_profile or MediaProfile.VIDEO_STEREO_BILINGUAL_LR
                    is_multi = profile == MediaProfile.VIDEO_MULTITRACK
                    task = FileTask(
                        source_path=path,
                        probe=probe,
                        profile=profile,
                        status=TaskStatus.NEEDS_CONFIRMATION if is_multi else TaskStatus.PENDING,
                        confirmed=not is_multi,
                        selected_target_stream_index=probe.suggested_target_stream_index,
                    )
                    added.append(task)
                except ProcessCancelledError:
                    break
                except Exception as exc:
                    logger.exception("Error inspeccionando '%s'", path)
                    errors.append(f"{path.name}: {exc}")

            self._safe_after(
                lambda: self._finish_probe_batch(
                    added,
                    errors,
                    cancel_ev.is_set(),
                    skipped_n=skipped_n,
                    skipped_orig=pre_skipped_orig,
                    media_mode=active_mode,
                )
            )

        threading.Thread(target=run, daemon=True).start()

    def _finish_probe_batch(
        self,
        added: list[FileTask],
        errors: list[str],
        was_cancelled: bool,
        skipped_n: int = 0,
        skipped_orig: int = 0,
        media_mode: MediaMode = MediaMode.VIDEO,
    ) -> None:
        final_msg = self.translator.t("status.cancelled")
        final_progress = 0.0
        ui_error: str | None = None

        try:
            if not was_cancelled:
                self.tasks.extend(added)
                self.file_table.add_tasks(added)
                noun = "audios" if media_mode == MediaMode.AUDIO else "vídeos"
                final_msg = f"Cargados {len(added)} {noun} correctamente."
                notes: list[str] = []
                if skipped_n:
                    notes.append(f"{skipped_n} *_N omitido(s)")
                if skipped_orig:
                    notes.append(f"{skipped_orig} carpeta(s) Original excluida(s)")
                if notes:
                    final_msg += f" ({', '.join(notes)})"
                final_progress = 1.0 if added else 0.0
        except Exception as exc:
            logger.exception("Error al actualizar la tabla tras la inspección.")
            ui_error = str(exc)
            final_msg = f"Error al mostrar archivos: {ui_error}"
            final_progress = 0.0
        finally:
            self._end_activity(final_msg, final_progress)

        if ui_error:
            messagebox.showerror(APP_NAME, f"No se pudieron mostrar todos los archivos en la tabla:\n\n{ui_error}")
            return

        if errors and not was_cancelled:
            messagebox.showwarning(APP_NAME, "Algunos archivos no se pudieron cargar:\n\n" + "\n".join(errors[:6]))

        # Solicitar confirmación inmediata de pistas multipista recién detectadas
        if not was_cancelled:
            for task in added:
                if task.profile == MediaProfile.VIDEO_MULTITRACK and not task.confirmed:
                    self._on_select_track(task)

    # ------------------------------------------------------------------
    # Acciones sobre filas y cola de procesado
    # ------------------------------------------------------------------

    def _on_profile_change(self, task: FileTask, new_profile: MediaProfile) -> None:
        task.profile = new_profile
        if new_profile == MediaProfile.VIDEO_MULTITRACK and len(task.probe.audio_streams) > 1:
            if not task.confirmed:
                task.status = TaskStatus.NEEDS_CONFIRMATION
        else:
            task.confirmed = True
            if task.status == TaskStatus.NEEDS_CONFIRMATION:
                task.status = TaskStatus.PENDING
        self.file_table.update_task(task)

    def _on_invert_change(self, task: FileTask, invert: bool) -> None:
        task.invert_lr = invert
        task.channel_stats = None
        task.gain_plan = None
        self.file_table.update_task(task)

    def _on_equal_lr_change(self, task: FileTask, equal_lr: bool) -> None:
        task.equal_lr = equal_lr
        task.channel_stats = None
        task.gain_plan = None
        self.file_table.update_task(task)

    def _on_select_track(self, task: FileTask) -> None:
        chosen = confirm_multitrack_dialog(self, task, self.translator, AppLanguage.ES)
        if chosen is not None:
            task.selected_target_stream_index = chosen
            task.confirmed = True
            task.channel_stats = None
            task.gain_plan = None
            if task.status == TaskStatus.NEEDS_CONFIRMATION:
                task.status = TaskStatus.PENDING
            self.file_table.update_task(task)

    def _on_preview_task(self, task: FileTask) -> None:
        if self._busy or self.pipeline is None:
            return
        PreviewDialog(
            self,
            task=task,
            pipeline=self.pipeline,
            settings=self._current_dsp_settings(),
            translator=self.translator,
        )

    def _on_selection_change(self, task: FileTask, selected: bool) -> None:
        task.selected = selected

    def _on_clear_list(self) -> None:
        if self._busy:
            return
        self.tasks.clear()
        self.file_table.clear()
        self.global_progress.set(0.0)
        self.activity_label.configure(text=self._ready_status_text())

    def _on_open_folder(self) -> None:
        if self.tasks:
            first = next((t for t in self.tasks if t.selected), self.tasks[0])
            target = first.output_path.parent if first.output_path else first.source_path.parent
        else:
            target = BASE_DIR
        import os

        os.startfile(str(target))  # type: ignore[attr-defined]

    def _on_start_processing(self) -> None:
        if self._busy or self.pipeline is None:
            return
        if not self.tasks:
            noun = "audio" if self._is_audio_mode() else "vídeo"
            messagebox.showinfo(APP_NAME, f"Añade al menos un {noun} a la tabla antes de iniciar.")
            return

        selected_tasks = [t for t in self.tasks if t.selected]
        if not selected_tasks:
            noun = "audio" if self._is_audio_mode() else "vídeo"
            messagebox.showinfo(APP_NAME, f"Selecciona al menos un {noun} antes de iniciar.")
            return

        pending_confirm = [
            t
            for t in selected_tasks
            if t.status != TaskStatus.COMPLETED
            and t.profile == MediaProfile.VIDEO_MULTITRACK
            and not t.confirmed
        ]
        if pending_confirm:
            messagebox.showwarning(
                APP_NAME,
                f"Hay {len(pending_confirm)} archivo(s) multipista seleccionados pendientes de confirmar pista.",
            )
            self._on_select_track(pending_confirm[0])
            return

        queue = [t for t in selected_tasks if t.status != TaskStatus.COMPLETED]
        if not queue:
            messagebox.showinfo(APP_NAME, "Todos los archivos seleccionados ya están completados.")
            return

        cancel_ev = threading.Event()
        self._begin_activity("Iniciando normalización...", cancel_ev, indeterminate=False)

        def on_task_update(updated: FileTask) -> None:
            self.after(0, lambda t=updated: self.file_table.update_task(t))

        def on_global(idx: int, total: int, phase: str, overall: float) -> None:
            if phase.startswith("parallel|"):
                parts = phase.split("|", 2)
                active_n = parts[1] if len(parts) > 1 else "?"
                msg = self.translator.t(
                    "status.processing_parallel",
                    active=active_n,
                    done=idx,
                    total=total,
                )
            else:
                phase_txt = self.translator.t(f"phase.{phase}") if phase in ("pass1", "pass2") else ""
                name = queue[idx - 1].source_path.name if 1 <= idx <= len(queue) else ""
                msg = (
                    self.translator.t("status.processing_task", current=idx, total=total, name=name, phase=phase_txt)
                    if phase_txt
                    else f"Completado {idx}/{total}"
                )
            self.after(0, lambda m=msg, o=overall: self._update_activity(m, o))

        def on_finished(ok: int, err: int, cancelled: bool) -> None:
            def _done() -> None:
                msg = (
                    self.translator.t("status.cancelled")
                    if cancelled
                    else self.translator.t("status.finished", ok=ok, err=err)
                )
                self._end_activity(msg, 1.0 if not cancelled and err == 0 else 0.0)
                if not cancelled:
                    messagebox.showinfo(APP_NAME, msg)

            self.after(0, _done)

        self.worker = ProcessingWorker(
            self.pipeline,
            on_task_update=on_task_update,
            on_global_progress=on_global,
            on_finished=on_finished,
        )
        # Sincronizar cancel_ev externo con worker.cancel()
        def _watch_cancel() -> None:
            while self.worker and self.worker.is_running:
                if cancel_ev.is_set():
                    self.worker.cancel()
                    break
                threading.Event().wait(0.1)

        self.worker.start(
            queue,
            settings=self._current_dsp_settings(),
            max_workers=self.settings.max_workers,
        )
        threading.Thread(target=_watch_cancel, daemon=True).start()

    # ------------------------------------------------------------------
    # Configuración y backups
    # ------------------------------------------------------------------

    def _current_media_mode(self) -> MediaMode:
        try:
            return MediaMode(self.settings.media_mode)
        except ValueError:
            return MediaMode.VIDEO

    def _is_audio_mode(self) -> bool:
        return self._current_media_mode() == MediaMode.AUDIO

    def _active_extensions(self) -> frozenset[str]:
        return SUPPORTED_AUDIO_EXTENSIONS if self._is_audio_mode() else SUPPORTED_VIDEO_EXTENSIONS

    def _subtitle_text(self) -> str:
        key = "app.subtitle_audio" if self._is_audio_mode() else "app.subtitle"
        return self.translator.t(key)

    def _add_files_btn_text(self) -> str:
        key = "btn.add_files_audio" if self._is_audio_mode() else "btn.add_files"
        return self.translator.t(key)

    def _empty_table_text(self) -> str:
        key = "label.empty_table_audio" if self._is_audio_mode() else "label.empty_table"
        return self.translator.t(key)

    def _ready_status_text(self) -> str:
        key = "status.ready_audio" if self._is_audio_mode() else "status.ready"
        return self.translator.t(key)

    def _on_media_mode_selected(self, chosen: str) -> None:
        selected_media_mode = self._media_label_to_mode.get(chosen, DEFAULT_MEDIA_MODE)
        self.settings.media_mode = selected_media_mode
        save_settings(self.settings)
        self._apply_media_mode_ui()

    def _apply_media_mode_ui(self) -> None:
        self.subtitle_label.configure(text=self._subtitle_text())
        self.btn_add_files.configure(text=self._add_files_btn_text())
        self.file_table.set_empty_message(self._empty_table_text())
        self.channel_badge.configure(text=self._target_badge_text())
        if not self._busy and not self.tasks:
            self.activity_label.configure(text=self._ready_status_text())

    def _target_badge_text(self) -> str:
        mode_tag = "Audio → MP3" if self._is_audio_mode() else "Vídeo → MP4"
        base = f"{mode_tag} · {self.translator.get_channel_r_label()}"
        diff_txt = f"ΔL {self.settings.channel_rms_diff_db:.1f} dB"
        par_txt = f"×{self.settings.max_workers}"
        if self.settings.normalization_mode == NormalizationMode.LUFS.value:
            return f"{base} · EBU R128 ({self.settings.lufs_target:.1f} LUFS) · {diff_txt} · {par_txt}"
        return f"{base} · Pico -1 dB · {diff_txt} · {par_txt}"

    def _sync_lufs_entry_state(self) -> None:
        selected_mode = self._norm_label_to_mode.get(
            self.norm_mode_var.get(),
            DEFAULT_NORMALIZATION_MODE,
        )
        self.lufs_entry.configure(
            state="normal" if selected_mode == NormalizationMode.LUFS.value else "disabled"
        )

    def _on_norm_mode_selected(self, _chosen: str) -> None:
        self._sync_lufs_entry_state()

    def _current_dsp_settings(self) -> DspSettings:
        return DspSettings(
            bandpass_low_hz=self.settings.bandpass_low_hz,
            bandpass_high_hz=self.settings.bandpass_high_hz,
            normalization_mode=NormalizationMode(self.settings.normalization_mode),
            lufs_target=self.settings.lufs_target,
            rms_diff_db=self.settings.channel_rms_diff_db,
            duration_tolerance_s=self.settings.duration_tolerance_s,
        )

    def _on_save_settings(self) -> None:
        try:
            low_hz = int(self.low_hz_var.get().strip())
            high_hz = int(self.high_hz_var.get().strip())
        except ValueError:
            messagebox.showerror(APP_NAME, "Las frecuencias deben ser números enteros en Hz.")
            return
        if low_hz < 20 or high_hz > 20000 or low_hz >= high_hz:
            messagebox.showerror(
                APP_NAME,
                "Rango no válido. Debe cumplirse: 20 <= mínima < máxima <= 20000 Hz.",
            )
            return

        selected_mode = self._norm_label_to_mode.get(
            self.norm_mode_var.get(),
            DEFAULT_NORMALIZATION_MODE,
        )
        try:
            lufs_target = float(self.lufs_target_var.get().strip().replace(",", "."))
        except ValueError:
            messagebox.showerror(APP_NAME, "El objetivo LUFS debe ser un número (ej. -16.0).")
            return
        if lufs_target < -24.0 or lufs_target > -12.0:
            messagebox.showerror(
                APP_NAME,
                "El objetivo LUFS debe estar entre -24.0 y -12.0 LUFS.",
            )
            return

        try:
            rms_diff_db = float(self.rms_diff_var.get().strip().replace(",", "."))
        except ValueError:
            messagebox.showerror(APP_NAME, "El diferencial L/R debe ser un número en dB (ej. -15.0).")
            return
        if rms_diff_db < -40.0 or rms_diff_db > 0.0:
            messagebox.showerror(
                APP_NAME,
                "El diferencial L respecto a R debe estar entre -40.0 y 0.0 dB.",
            )
            return

        try:
            max_workers = int(self.max_workers_var.get().strip())
        except ValueError:
            messagebox.showerror(
                APP_NAME,
                f"Los procesos en paralelo deben ser un número entero entre {MIN_MAX_WORKERS} y {MAX_MAX_WORKERS}.",
            )
            return
        if max_workers < MIN_MAX_WORKERS or max_workers > MAX_MAX_WORKERS:
            messagebox.showerror(
                APP_NAME,
                f"Los procesos en paralelo deben estar entre {MIN_MAX_WORKERS} y {MAX_MAX_WORKERS}.",
            )
            return

        selected_media_mode = self._media_label_to_mode.get(
            self.media_mode_var.get(),
            DEFAULT_MEDIA_MODE,
        )

        self.settings.bandpass_low_hz = low_hz
        self.settings.bandpass_high_hz = high_hz
        self.settings.normalization_mode = selected_mode
        self.settings.lufs_target = round(lufs_target, 1)
        self.settings.channel_rms_diff_db = round(rms_diff_db, 1)
        self.settings.max_workers = max_workers
        self.settings.media_mode = selected_media_mode
        save_settings(self.settings)

        for t in self.tasks:
            if t.status != TaskStatus.COMPLETED:
                t.channel_stats = None
                t.gain_plan = None
                self.file_table.update_task(t)

        self._apply_media_mode_ui()
        mode_desc = (
            f"Loudness EBU R128 ({self.settings.lufs_target:.1f} LUFS)"
            if selected_mode == NormalizationMode.LUFS.value
            else "Clásico (Pico -1 dB)"
        )
        media_desc = self._media_mode_to_label.get(
            selected_media_mode,
            self.translator.t("settings.media_mode_video"),
        )
        messagebox.showinfo(
            APP_NAME,
            (
                "Ajustes guardados:\n"
                f"• Tipo de archivos: {media_desc}\n"
                f"• Pasa banda: {low_hz} Hz – {high_hz} Hz\n"
                f"• Normalización: {mode_desc}\n"
                f"• Diferencial L respecto a R: {self.settings.channel_rms_diff_db:.1f} dB RMS\n"
                f"• Procesos en paralelo: {self.settings.max_workers}"
            ),
        )

    def _on_restore_defaults(self) -> None:
        self.low_hz_var.set(str(DEFAULT_BANDPASS_LOW_HZ))
        self.high_hz_var.set(str(DEFAULT_BANDPASS_HIGH_HZ))
        self.norm_mode_var.set(self._norm_mode_to_label[DEFAULT_NORMALIZATION_MODE])
        self.lufs_target_var.set(f"{DEFAULT_LUFS_TARGET:.1f}")
        self.rms_diff_var.set(f"{DEFAULT_CHANNEL_RMS_DIFF_DB:.1f}")
        self.max_workers_var.set(str(DEFAULT_MAX_WORKERS))
        self.media_mode_var.set(self._media_mode_to_label[DEFAULT_MEDIA_MODE])
        self._sync_lufs_entry_state()
        self._on_save_settings()

    def _on_create_backup(self) -> None:
        if self._busy:
            return
        try:
            dst = create_backup()
            messagebox.showinfo(APP_NAME, f"Copia de seguridad creada en:\n{dst}")
        except Exception as exc:
            messagebox.showerror(APP_NAME, f"No se pudo crear la copia de seguridad:\n{exc}")

    def _on_close(self) -> None:
        if self._busy:
            if not messagebox.askyesno(
                APP_NAME,
                "Hay un proceso en marcha. ¿Deseas cancelarlo y cerrar la aplicación?",
            ):
                return
            self._on_cancel_active_operation()
        self.destroy()

    def run(self) -> None:
        """Inicia el bucle principal de la interfaz gráfica."""
        self.mainloop()
