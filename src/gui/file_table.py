"""Componente de Tabla Inteligente para visualizar archivos, peso, perfil y estado."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

import customtkinter as ctk

from src.core.models import FileTask, MediaProfile, TaskStatus
from src.i18n.translator import Translator

_STATUS_COLORS: dict[TaskStatus, str] = {
    TaskStatus.PENDING: "#94A3B8",
    TaskStatus.NEEDS_CONFIRMATION: "#F59E0B",
    TaskStatus.ANALYZING: "#38BDF8",
    TaskStatus.PROCESSING: "#60A5FA",
    TaskStatus.COMPLETED: "#22C55E",
    TaskStatus.CANCELLED: "#F97316",
    TaskStatus.ERROR: "#EF4444",
}


def _format_size(num_bytes: int) -> str:
    mb = num_bytes / (1024 * 1024)
    if mb >= 1024:
        return f"{mb / 1024:.2f} GB"
    return f"{mb:.1f} MB"


def _format_duration(seconds: float) -> str:
    total_s = max(0, int(round(seconds)))
    h, rem = divmod(total_s, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def format_track_button_text(task: FileTask, translator: Translator) -> str:
    """Devuelve la etiqueta descriptiva del botón de pista (amigable para pista única)."""
    idx = (
        task.selected_target_stream_index
        if task.selected_target_stream_index is not None
        else task.probe.suggested_target_stream_index
    )
    is_single_track = (
        task.profile != MediaProfile.VIDEO_MULTITRACK
        and len(task.probe.audio_streams) <= 1
    )

    stream = next((s for s in task.probe.audio_streams if s.stream_index == idx), None)
    if stream is None and is_single_track and task.probe.audio_streams:
        stream = task.probe.audio_streams[0]

    if stream is not None:
        if is_single_track:
            if stream.channels == 1:
                name = translator.t("track.single_mono")
            elif stream.channels == 2:
                name = translator.t("track.single_stereo")
            else:
                name = translator.t("track.single_generic")
        else:
            name = stream.track_name or stream.title or f"#{stream.stream_index}"
        prefix = "✓ " if task.confirmed else "? "
        return f"{prefix}{name}"
    return translator.t("btn.track_select")


def format_folder_header_text(folder: Path) -> str:
    """Formatea la línea informativa de salto de carpeta en el listado."""
    if folder.name:
        return f"📁 {folder.name}  —  {folder}"
    return f"📁 {folder}"


class _TaskRowWidgets:
    """Referencias a los widgets de una fila para actualizaciones rápidas sin parpadeo."""

    def __init__(
        self,
        folder: Path,
        frame: ctk.CTkFrame,
        file_label: ctk.CTkLabel,
        profile_menu: ctk.CTkOptionMenu,
        track_btn: ctk.CTkButton,
        invert_chk: ctk.CTkCheckBox,
        equal_lr_chk: ctk.CTkCheckBox,
        levels_label: ctk.CTkLabel,
        status_label: ctk.CTkLabel,
        progress_bar: ctk.CTkProgressBar,
        preview_btn: ctk.CTkButton,
        remove_btn: ctk.CTkButton,
    ) -> None:
        self.folder = folder
        self.frame = frame
        self.file_label = file_label
        self.profile_menu = profile_menu
        self.track_btn = track_btn
        self.invert_chk = invert_chk
        self.equal_lr_chk = equal_lr_chk
        self.levels_label = levels_label
        self.status_label = status_label
        self.progress_bar = progress_bar
        self.preview_btn = preview_btn
        self.remove_btn = remove_btn


class SmartFileTable(ctk.CTkFrame):
    """Tabla central en tiempo real con estado, peso, perfil editable y acciones por archivo."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        translator: Translator,
        on_profile_change: Callable[[FileTask, MediaProfile], None],
        on_invert_change: Callable[[FileTask, bool], None],
        on_select_track: Callable[[FileTask], None],
        on_preview: Callable[[FileTask], None],
        on_remove: Callable[[FileTask], None],
        on_equal_lr_change: Callable[[FileTask, bool], None] | None = None,
    ) -> None:
        super().__init__(master, fg_color="#0F172A", corner_radius=10)
        self.translator = translator
        self.on_profile_change = on_profile_change
        self.on_invert_change = on_invert_change
        self.on_equal_lr_change = on_equal_lr_change
        self.on_select_track = on_select_track
        self.on_preview = on_preview
        self.on_remove = on_remove

        self._rows: dict[str, _TaskRowWidgets] = {}
        self._folder_headers: list[ctk.CTkFrame] = []
        self._last_folder_key: str | None = None
        self._next_grid_row: int = 0
        self._profile_label_to_enum: dict[str, MediaProfile] = {
            self.translator.get_profile_label(p): p for p in MediaProfile
        }

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._build_header()

        self.scroll = ctk.CTkScrollableFrame(self, fg_color="#0B1220", corner_radius=8)
        self.scroll.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        self.scroll.grid_columnconfigure(0, weight=1)

        self.empty_label = ctk.CTkLabel(
            self.scroll,
            text=self.translator.t("label.empty_table"),
            text_color="#94A3B8",
            font=ctk.CTkFont(size=13),
        )
        self.empty_label.grid(row=0, column=0, pady=48, padx=20)

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, fg_color="#1E293B", corner_radius=6, height=34)
        header.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 4))
        weights = [3, 2, 2, 3, 2, 2, 1]
        for idx, w in enumerate(weights):
            header.grid_columnconfigure(idx, weight=w)

        cols = [
            self.translator.t("col.file"),
            self.translator.t("col.size_duration"),
            self.translator.t("col.profile"),
            self.translator.t("col.track_lr"),
            self.translator.t("col.levels"),
            self.translator.t("col.status"),
            self.translator.t("col.actions"),
        ]
        for idx, title in enumerate(cols):
            lbl = ctk.CTkLabel(
                header,
                text=title,
                font=ctk.CTkFont(size=12, weight="bold"),
                text_color="#E2E8F0",
                anchor="w",
            )
            lbl.grid(row=0, column=idx, sticky="ew", padx=8, pady=6)

    def _create_folder_header(self, folder: Path, grid_row: int) -> ctk.CTkFrame:
        banner = ctk.CTkFrame(self.scroll, fg_color="#172554", corner_radius=6)
        banner.grid(
            row=grid_row,
            column=0,
            sticky="ew",
            padx=4,
            pady=(10, 2) if grid_row > 0 else (4, 2),
        )
        ctk.CTkLabel(
            banner,
            text=format_folder_header_text(folder),
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#93C5FD",
            anchor="w",
        ).pack(fill="x", padx=10, pady=5)
        self._folder_headers.append(banner)
        return banner

    def _relayout_rows(self) -> None:
        for hdr in self._folder_headers:
            hdr.destroy()
        self._folder_headers.clear()
        self._next_grid_row = 0
        self._last_folder_key = None

        if not self._rows:
            self.empty_label.grid(row=0, column=0, pady=48, padx=20)
            return

        for r in self._rows.values():
            folder_key = os.path.normcase(str(r.folder))
            if folder_key != self._last_folder_key:
                self._create_folder_header(r.folder, self._next_grid_row)
                self._next_grid_row += 1
                self._last_folder_key = folder_key
            r.frame.grid_configure(row=self._next_grid_row)
            self._next_grid_row += 1

    def add_task(self, task: FileTask) -> None:
        """Añade una nueva fila a la Tabla Inteligente (con cabecera si cambia de carpeta)."""
        if task.task_id in self._rows:
            self.update_task(task)
            return

        self.empty_label.grid_forget()
        folder = task.source_path.parent
        folder_key = os.path.normcase(str(folder))
        if folder_key != self._last_folder_key:
            self._create_folder_header(folder, self._next_grid_row)
            self._next_grid_row += 1
            self._last_folder_key = folder_key

        row_idx = self._next_grid_row
        self._next_grid_row += 1

        row_frame = ctk.CTkFrame(self.scroll, fg_color="#111C33", corner_radius=8)
        row_frame.grid(row=row_idx, column=0, sticky="ew", padx=4, pady=4)
        for col, w in enumerate((3, 2, 2, 3, 2, 2, 1)):
            row_frame.grid_columnconfigure(col, weight=w)

        file_label = ctk.CTkLabel(
            row_frame,
            text=task.source_path.name,
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#F8FAFC",
            anchor="w",
            wraplength=230,
        )
        file_label.grid(row=0, column=0, sticky="w", padx=8, pady=8)

        size_dur_label = ctk.CTkLabel(
            row_frame,
            text=f"{_format_size(task.probe.file_size_bytes)} · {_format_duration(task.probe.max_duration_seconds)}",
            font=ctk.CTkFont(size=11),
            text_color="#CBD5E1",
            anchor="w",
        )
        size_dur_label.grid(row=0, column=1, sticky="w", padx=8, pady=8)

        profile_values = list(self._profile_label_to_enum.keys())
        profile_var = ctk.StringVar(value=self.translator.get_profile_label(task.profile))
        profile_menu = ctk.CTkOptionMenu(
            row_frame,
            values=profile_values,
            variable=profile_var,
            width=190,
            height=26,
            font=ctk.CTkFont(size=11),
            command=lambda chosen, t=task: self._handle_profile(t, chosen),
        )
        profile_menu.grid(row=0, column=2, sticky="ew", padx=6, pady=6)

        track_lr_box = ctk.CTkFrame(row_frame, fg_color="transparent")
        track_lr_box.grid(row=0, column=3, sticky="ew", padx=4, pady=4)

        track_btn = ctk.CTkButton(
            track_lr_box,
            text=self._track_btn_text(task),
            width=88,
            height=24,
            font=ctk.CTkFont(size=11),
            command=lambda t=task: self.on_select_track(t),
        )
        track_btn.pack(side="left", padx=(0, 6))

        inv_var = ctk.BooleanVar(value=task.invert_lr)
        checks_box = ctk.CTkFrame(track_lr_box, fg_color="transparent")
        checks_box.pack(side="left")

        invert_chk = ctk.CTkCheckBox(
            checks_box,
            text=self.translator.t("label.invert_lr"),
            variable=inv_var,
            width=82,
            checkbox_width=15,
            checkbox_height=15,
            font=ctk.CTkFont(size=11),
            command=lambda t=task, v=inv_var: self.on_invert_change(t, bool(v.get())),
        )
        invert_chk.pack(anchor="w")

        eq_var = ctk.BooleanVar(value=task.equal_lr)
        equal_lr_chk = ctk.CTkCheckBox(
            checks_box,
            text=self.translator.t("label.equal_lr"),
            variable=eq_var,
            width=82,
            checkbox_width=15,
            checkbox_height=15,
            font=ctk.CTkFont(size=11),
            command=lambda t=task, v=eq_var: (
                self.on_equal_lr_change(t, bool(v.get())) if self.on_equal_lr_change else None
            ),
        )
        equal_lr_chk.pack(anchor="w", pady=(2, 0))

        levels_label = ctk.CTkLabel(
            row_frame,
            text="—",
            font=ctk.CTkFont(size=11),
            text_color="#94A3B8",
            anchor="w",
        )
        levels_label.grid(row=0, column=4, sticky="w", padx=8, pady=6)

        status_box = ctk.CTkFrame(row_frame, fg_color="transparent")
        status_box.grid(row=0, column=5, sticky="ew", padx=6, pady=4)
        status_label = ctk.CTkLabel(
            status_box,
            text=self.translator.get_status_label(task.status),
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=_STATUS_COLORS.get(task.status, "#CBD5E1"),
            anchor="w",
        )
        status_label.pack(fill="x")
        progress_bar = ctk.CTkProgressBar(status_box, height=7)
        progress_bar.pack(fill="x", pady=(3, 0))
        progress_bar.set(task.progress)

        actions_box = ctk.CTkFrame(row_frame, fg_color="transparent")
        actions_box.grid(row=0, column=6, sticky="e", padx=6, pady=4)
        preview_btn = ctk.CTkButton(
            actions_box,
            text=self.translator.t("btn.preview_short"),
            width=46,
            height=26,
            font=ctk.CTkFont(size=11),
            command=lambda t=task: self.on_preview(t),
        )
        preview_btn.pack(side="left", padx=(0, 4))
        remove_btn = ctk.CTkButton(
            actions_box,
            text=self.translator.t("btn.remove"),
            width=28,
            height=26,
            fg_color="#334155",
            hover_color="#991B1B",
            font=ctk.CTkFont(size=11),
            command=lambda t=task: self.on_remove(t),
        )
        remove_btn.pack(side="left")

        self._rows[task.task_id] = _TaskRowWidgets(
            folder=folder,
            frame=row_frame,
            file_label=file_label,
            profile_menu=profile_menu,
            track_btn=track_btn,
            invert_chk=invert_chk,
            equal_lr_chk=equal_lr_chk,
            levels_label=levels_label,
            status_label=status_label,
            progress_bar=progress_bar,
            preview_btn=preview_btn,
            remove_btn=remove_btn,
        )
        self.update_task(task)

    def update_task(self, task: FileTask) -> None:
        """Actualiza estado, progreso, niveles y pista de una tarea existente."""
        row = self._rows.get(task.task_id)
        if row is None:
            return

        if task.output_path is not None and task.status == TaskStatus.COMPLETED:
            row.file_label.configure(text=f"{task.source_path.name}\n→ {task.output_path.name}")
        else:
            row.file_label.configure(text=task.source_path.name)

        row.profile_menu.set(self.translator.get_profile_label(task.profile))
        row.track_btn.configure(text=self._track_btn_text(task))
        if task.profile == MediaProfile.VIDEO_MULTITRACK and not task.confirmed:
            row.track_btn.configure(fg_color="#D97706", hover_color="#B45309")
        else:
            row.track_btn.configure(fg_color="#1F6AA5", hover_color="#144870")

        if task.profile != MediaProfile.VIDEO_MULTITRACK and len(task.probe.audio_streams) <= 1:
            row.track_btn.configure(state="disabled")
        else:
            row.track_btn.configure(state="normal")

        row.levels_label.configure(text=self._format_levels(task))

        status_text = self.translator.get_status_label(task.status)
        if task.status == TaskStatus.COMPLETED and task.status_detail:
            status_text = f"{status_text} · {task.status_detail}"
        elif task.status == TaskStatus.ERROR and task.error_message:
            short_err = task.error_message.splitlines()[0][:40]
            status_text = f"Error: {short_err}"
        row.status_label.configure(
            text=status_text,
            text_color=_STATUS_COLORS.get(task.status, "#CBD5E1"),
        )
        row.progress_bar.set(max(0.0, min(1.0, task.progress)))

    def remove_task(self, task_id: str) -> None:
        """Elimina una fila de la tabla y reorganiza cabeceras de carpeta."""
        row = self._rows.pop(task_id, None)
        if row is not None:
            row.frame.destroy()
        self._relayout_rows()

    def clear(self) -> None:
        """Vacía todas las filas y cabeceras de carpeta de la tabla."""
        for task_id in list(self._rows.keys()):
            row = self._rows.pop(task_id)
            row.frame.destroy()
        for hdr in self._folder_headers:
            hdr.destroy()
        self._folder_headers.clear()
        self._last_folder_key = None
        self._next_grid_row = 0
        self.empty_label.grid(row=0, column=0, pady=48, padx=20)

    def set_controls_enabled(self, enabled: bool) -> None:
        """Habilita o bloquea controles editables durante la ejecución de la cola."""
        state = "normal" if enabled else "disabled"
        for row in self._rows.values():
            row.profile_menu.configure(state=state)
            row.invert_chk.configure(state=state)
            row.equal_lr_chk.configure(state=state)
            row.preview_btn.configure(state=state)
            row.remove_btn.configure(state=state)

    def _handle_profile(self, task: FileTask, chosen_label: str) -> None:
        new_profile = self._profile_label_to_enum.get(chosen_label)
        if new_profile is not None:
            self.on_profile_change(task, new_profile)

    def _track_btn_text(self, task: FileTask) -> str:
        return format_track_button_text(task, self.translator)

    @staticmethod
    def _format_levels(task: FileTask) -> str:
        if task.gain_plan is None:
            return "—"
        gp = task.gain_plan
        warn = " ⚠" if gp.clipping_risk_left else ""
        return f"R:{gp.right_gain_db:+.1f}dB | L:{gp.left_gain_db:+.1f}dB{warn}"
