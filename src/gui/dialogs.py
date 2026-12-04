"""Diálogos modales para confirmación de pistas multipista y preescucha de 10 s."""

from __future__ import annotations

from pathlib import Path
import threading
import winsound

import customtkinter as ctk

from src.config import BASE_DIR, PREVIEW_SAMPLE_SECONDS
from src.core.models import AppLanguage, DspSettings, FileTask, ProcessCancelledError
from src.core.pipeline import AudioNormalizationPipeline
from src.gui.help_widgets import HelpButton, attach_hint
from src.i18n.translator import Translator
from src.utils.win_icon import apply_window_icon


def _fmt_mmss(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    m, s = divmod(total, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


class MultitrackConfirmDialog(ctk.CTkToplevel):
    """Modal para confirmar o elegir la pista estéreo objetivo en vídeos multipista."""

    def __init__(
        self,
        parent: ctk.CTkBaseClass,
        task: FileTask,
        translator: Translator,
        target_language: AppLanguage = AppLanguage.ES,
    ) -> None:
        super().__init__(parent)
        self.translator = translator
        self.target_language = target_language
        self.selected_stream_index: int | None = None

        self.title(self.translator.t("dialog.multitrack.title"))
        self.geometry("620x420")
        self.resizable(False, False)
        apply_window_icon(self)
        self.transient(parent)
        self.grab_set()

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        heading_row = ctk.CTkFrame(self, fg_color="transparent")
        heading_row.grid(row=0, column=0, sticky="ew", padx=20, pady=(18, 6))
        heading_row.grid_columnconfigure(0, weight=1)

        heading = ctk.CTkLabel(
            heading_row,
            text=self.translator.t("dialog.multitrack.heading", name=task.source_path.name),
            font=ctk.CTkFont(size=14, weight="bold"),
            anchor="w",
        )
        heading.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self.help_btn = HelpButton(heading_row, translator=self.translator, topic="dialog_multitrack")
        self.help_btn.grid(row=0, column=1, sticky="e")

        help_lbl = ctk.CTkLabel(
            self,
            text=self.translator.t(
                "dialog.multitrack.help",
                channel_r=self.translator.get_channel_r_label(),
            ),
            font=ctk.CTkFont(size=12),
            text_color="#CBD5E1",
            justify="left",
            wraplength=580,
            anchor="w",
        )
        help_lbl.grid(row=1, column=0, sticky="ew", padx=20, pady=(0, 12))

        list_frame = ctk.CTkScrollableFrame(self, fg_color="#0F172A", corner_radius=8)
        list_frame.grid(row=2, column=0, sticky="nsew", padx=20, pady=(0, 14))
        attach_hint(list_frame, self.translator, "dialog_multitrack")

        if task.selected_target_stream_index is not None:
            default_idx = task.selected_target_stream_index
        elif task.probe.suggested_target_stream_index is not None:
            default_idx = task.probe.suggested_target_stream_index
        else:
            default_idx = task.probe.audio_streams[0].stream_index
        self._choice_var = ctk.IntVar(value=default_idx)

        for stream in task.probe.audio_streams:
            suggested_tag = (
                "  ★ Recomendada"
                if stream.stream_index == task.probe.suggested_target_stream_index
                else ""
            )
            rb = ctk.CTkRadioButton(
                list_frame,
                text=f"{stream.display_label}{suggested_tag}",
                variable=self._choice_var,
                value=stream.stream_index,
                font=ctk.CTkFont(size=12),
            )
            rb.pack(anchor="w", padx=12, pady=8)

        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.grid(row=3, column=0, sticky="e", padx=20, pady=(0, 18))

        ctk.CTkButton(
            btn_row,
            text=self.translator.t("btn.cancel"),
            fg_color="#475569",
            hover_color="#334155",
            width=110,
            command=self._on_cancel,
        ).pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            btn_row,
            text=self.translator.t("btn.confirm"),
            width=130,
            command=self._on_confirm,
        ).pack(side="left")

        self.protocol("WM_DELETE_WINDOW", self._on_cancel)

    def _on_confirm(self) -> None:
        self.selected_stream_index = int(self._choice_var.get())
        self.destroy()

    def _on_cancel(self) -> None:
        self.selected_stream_index = None
        self.destroy()


def confirm_multitrack_dialog(
    parent: ctk.CTkBaseClass,
    task: FileTask,
    translator: Translator | None = None,
    target_language: AppLanguage = AppLanguage.ES,
) -> int | None:
    """Muestra las pistas detectadas en vídeos multipista para confirmar la pista objetivo."""
    tr = translator or Translator(target_language)
    dlg = MultitrackConfirmDialog(parent, task, tr, target_language=target_language)
    parent.wait_window(dlg)
    return dlg.selected_stream_index


class PreviewDialog(ctk.CTkToplevel):
    """Ventana modal para generar (con indicador + Cancelar) y reproducir muestras de 10 s."""

    def __init__(
        self,
        parent: ctk.CTkBaseClass,
        task: FileTask,
        pipeline: AudioNormalizationPipeline,
        settings: DspSettings,
        translator: Translator,
    ) -> None:
        super().__init__(parent)
        self.task = task
        self.pipeline = pipeline
        self.settings = settings
        self.translator = translator
        self._cancel_event = threading.Event()
        self._before_wav: Path | None = None
        self._after_wav: Path | None = None
        self._generated_files: set[Path] = set()

        self._total_duration: float = task.probe.max_duration_seconds
        self._start_s: float = (
            0.0
            if self._total_duration <= PREVIEW_SAMPLE_SECONDS + 2
            else min(30.0, self._total_duration * 0.2)
        )

        self.title(self.translator.t("dialog.preview.title"))
        self.geometry("560x305")
        self.resizable(False, False)
        apply_window_icon(self)
        self.transient(parent)
        self.grab_set()

        self.grid_columnconfigure(0, weight=1)

        title_row = ctk.CTkFrame(self, fg_color="transparent")
        title_row.grid(row=0, column=0, padx=20, pady=(16, 4), sticky="ew")
        title_row.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            title_row,
            text=task.source_path.name,
            font=ctk.CTkFont(size=13, weight="bold"),
            wraplength=480,
            anchor="w",
            justify="left",
        ).grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self.help_btn = HelpButton(title_row, translator=self.translator, topic="dialog_preview")
        self.help_btn.grid(row=0, column=1, sticky="e")

        self.segment_lbl = ctk.CTkLabel(
            self,
            text=self._segment_text(),
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#38BDF8",
        )
        self.segment_lbl.grid(row=1, column=0, padx=20, pady=(0, 4), sticky="w")

        self.status_lbl = ctk.CTkLabel(
            self,
            text=self.translator.t("dialog.preview.generating"),
            font=ctk.CTkFont(size=12),
            text_color="#93C5FD",
            wraplength=520,
            justify="left",
        )
        self.status_lbl.grid(row=2, column=0, padx=20, pady=(0, 8), sticky="w")

        self.progress = ctk.CTkProgressBar(self, width=520)
        self.progress.grid(row=3, column=0, padx=20, pady=(0, 14), sticky="ew")
        self.progress.set(0.0)

        self.play_row_1 = ctk.CTkFrame(self, fg_color="transparent")
        self.play_row_1.grid(row=4, column=0, padx=20, pady=(0, 8))

        self.btn_before = ctk.CTkButton(
            self.play_row_1,
            text=self.translator.t("dialog.preview.play_before"),
            state="disabled",
            width=245,
            command=lambda: self._play(self._before_wav),
        )
        self.btn_before.pack(side="left", padx=6)
        attach_hint(self.btn_before, self.translator, "preview_before")

        self.btn_after = ctk.CTkButton(
            self.play_row_1,
            text=self.translator.t("dialog.preview.play_after"),
            state="disabled",
            width=245,
            command=lambda: self._play(self._after_wav),
        )
        self.btn_after.pack(side="left", padx=6)
        attach_hint(self.btn_after, self.translator, "preview_after")

        self.play_row_2 = ctk.CTkFrame(self, fg_color="transparent")
        self.play_row_2.grid(row=5, column=0, padx=20, pady=(0, 12))

        self.btn_stop = ctk.CTkButton(
            self.play_row_2,
            text=self.translator.t("dialog.preview.stop"),
            state="disabled",
            fg_color="#475569",
            width=145,
            command=self._stop_sound,
        )
        self.btn_stop.pack(side="left", padx=6)
        attach_hint(self.btn_stop, self.translator, "preview_stop")

        self.btn_shift_20 = ctk.CTkButton(
            self.play_row_2,
            text=self.translator.t("dialog.preview.shift_20"),
            state="disabled",
            fg_color="#0284C7",
            hover_color="#0369A1",
            width=110,
            command=self._on_shift_20,
        )
        self.btn_shift_20.pack(side="left", padx=6)
        attach_hint(self.btn_shift_20, self.translator, "preview_shift_20")

        self.action_btn = ctk.CTkButton(
            self,
            text=self.translator.t("btn.cancel"),
            fg_color="#DC2626",
            hover_color="#991B1B",
            width=140,
            command=self._on_cancel_or_close,
        )
        self.action_btn.grid(row=6, column=0, pady=(4, 16))

        self.protocol("WM_DELETE_WINDOW", self._on_cancel_or_close)
        self._start_generation()

    def _segment_text(self) -> str:
        end_s = min(self._total_duration, self._start_s + PREVIEW_SAMPLE_SECONDS)
        return self.translator.t(
            "dialog.preview.segment",
            start=_fmt_mmss(self._start_s),
            end=_fmt_mmss(end_s),
            total=_fmt_mmss(self._total_duration),
        )

    def _start_generation(self) -> None:
        self._cancel_event = threading.Event()
        self.segment_lbl.configure(text=self._segment_text())
        self.status_lbl.configure(
            text=self.translator.t("dialog.preview.generating"),
            text_color="#93C5FD",
        )
        self.progress.set(0.0)
        self.btn_before.configure(state="disabled")
        self.btn_after.configure(state="disabled")
        self.btn_stop.configure(state="disabled")
        self.btn_shift_20.configure(state="disabled")
        self.action_btn.configure(
            text=self.translator.t("btn.cancel"),
            fg_color="#DC2626",
            hover_color="#991B1B",
        )
        threading.Thread(
            target=self._worker_generate,
            args=(self._start_s, self._cancel_event),
            daemon=True,
        ).start()

    def _on_shift_20(self) -> None:
        self._stop_sound()
        max_start = max(0.0, self._total_duration - float(PREVIEW_SAMPLE_SECONDS))
        if max_start <= 0.5:
            return
        if self._start_s >= max_start - 0.5:
            self._start_s = 0.0
        else:
            self._start_s = min(max_start, self._start_s + 20.0)
        self._start_generation()

    def _worker_generate(self, start_s: float, cancel_ev: threading.Event) -> None:
        preview_dir = BASE_DIR / "preview"
        try:
            before_wav, after_wav, gain_plan = self.pipeline.generate_preview_clips(
                self.task,
                preview_dir=preview_dir,
                settings=self.settings,
                sample_seconds=PREVIEW_SAMPLE_SECONDS,
                start_seconds=start_s,
                progress_callback=lambda p: self.after(0, lambda v=p: self._set_progress(v)),
                cancel_event=cancel_ev,
            )
            self._before_wav = before_wav
            self._after_wav = after_wav
            self._generated_files.update((before_wav, after_wav))
            self.after(
                0,
                lambda: self._on_ready(
                    f"R: {gain_plan.right_gain_db:+.1f} dB | L: {gain_plan.left_gain_db:+.1f} dB"
                ),
            )
        except ProcessCancelledError:
            self.after(0, self.destroy)
        except Exception as exc:
            self.after(0, lambda msg=str(exc): self._on_error(msg))

    def _set_progress(self, value: float) -> None:
        if self.winfo_exists():
            self.progress.set(max(0.0, min(1.0, value)))

    def _on_ready(self, gains_summary: str) -> None:
        if not self.winfo_exists():
            return
        self.progress.set(1.0)
        self.status_lbl.configure(
            text=f"{self.translator.t('dialog.preview.ready')} ({gains_summary})",
            text_color="#22C55E",
        )
        self.btn_before.configure(state="normal")
        self.btn_after.configure(state="normal")
        self.btn_stop.configure(state="normal")
        if self._total_duration > PREVIEW_SAMPLE_SECONDS + 1:
            self.btn_shift_20.configure(state="normal")
        self.action_btn.configure(
            text=self.translator.t("dialog.preview.close"),
            fg_color="#1F6AA5",
            hover_color="#144870",
        )

    def _on_error(self, msg: str) -> None:
        if not self.winfo_exists():
            return
        self.status_lbl.configure(text=f"Error: {msg}", text_color="#EF4444")
        self.action_btn.configure(
            text=self.translator.t("dialog.preview.close"),
            fg_color="#475569",
        )

    @staticmethod
    def _play(wav_path: Path | None) -> None:
        if wav_path and wav_path.exists():
            winsound.PlaySound(str(wav_path), winsound.SND_FILENAME | winsound.SND_ASYNC)

    @staticmethod
    def _stop_sound() -> None:
        winsound.PlaySound(None, winsound.SND_PURGE)

    def _cleanup_files(self) -> None:
        for wav in list(self._generated_files):
            try:
                wav.unlink(missing_ok=True)
            except OSError:
                pass
        self._generated_files.clear()

    def _on_cancel_or_close(self) -> None:
        self._cancel_event.set()
        self._stop_sound()
        self._cleanup_files()
        self.destroy()


def open_settings_dialog(parent: object) -> None:
    """Muestra o enfoca la pestaña de Configuración dentro de la ventana principal."""
    if hasattr(parent, "tabview"):
        parent.tabview.set("Configuración")  # type: ignore[attr-defined]
