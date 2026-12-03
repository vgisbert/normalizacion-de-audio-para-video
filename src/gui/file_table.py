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

_ROW_BG_SELECTED = "#111C33"
_ROW_BG_UNSELECTED = "#0D1424"
_FILE_TEXT_SELECTED = "#F8FAFC"
_FILE_TEXT_UNSELECTED = "#64748B"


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


def _folder_key(folder: Path) -> str:
    return os.path.normcase(str(folder))


class _FolderHeaderWidgets:
    """Referencias a una cabecera de carpeta y su casilla de selección grupal."""

    def __init__(
        self,
        folder: Path,
        folder_key: str,
        frame: ctk.CTkFrame,
        select_var: ctk.BooleanVar,
        select_chk: ctk.CTkCheckBox,
        label: ctk.CTkLabel,
    ) -> None:
        self.folder = folder
        self.folder_key = folder_key
        self.frame = frame
        self.select_var = select_var
        self.select_chk = select_chk
        self.label = label


class _TaskRowWidgets:
    """Referencias a los widgets de una fila para actualizaciones rápidas sin parpadeo."""

    def __init__(
        self,
        task: FileTask,
        folder: Path,
        folder_key: str,
        frame: ctk.CTkFrame,
        select_var: ctk.BooleanVar,
        select_chk: ctk.CTkCheckBox,
        file_label: ctk.CTkLabel,
        profile_menu: ctk.CTkOptionMenu,
        track_btn: ctk.CTkButton,
        invert_chk: ctk.CTkCheckBox,
        equal_lr_chk: ctk.CTkCheckBox,
        levels_label: ctk.CTkLabel,
        status_label: ctk.CTkLabel,
        progress_bar: ctk.CTkProgressBar,
        preview_btn: ctk.CTkButton,
    ) -> None:
        self.task = task
        self.folder = folder
        self.folder_key = folder_key
        self.frame = frame
        self.select_var = select_var
        self.select_chk = select_chk
        self.file_label = file_label
        self.profile_menu = profile_menu
        self.track_btn = track_btn
        self.invert_chk = invert_chk
        self.equal_lr_chk = equal_lr_chk
        self.levels_label = levels_label
        self.status_label = status_label
        self.progress_bar = progress_bar
        self.preview_btn = preview_btn


class SmartFileTable(ctk.CTkFrame):
    """Tabla central en tiempo real con selección por archivo/carpeta/global, perfil y estado."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        translator: Translator,
        on_profile_change: Callable[[FileTask, MediaProfile], None],
        on_invert_change: Callable[[FileTask, bool], None],
        on_select_track: Callable[[FileTask], None],
        on_preview: Callable[[FileTask], None],
        on_equal_lr_change: Callable[[FileTask, bool], None] | None = None,
        on_selection_change: Callable[[FileTask, bool], None] | None = None,
    ) -> None:
        super().__init__(master, fg_color="#0F172A", corner_radius=10)
        self.translator = translator
        self.on_profile_change = on_profile_change
        self.on_invert_change = on_invert_change
        self.on_equal_lr_change = on_equal_lr_change
        self.on_select_track = on_select_track
        self.on_preview = on_preview
        self.on_selection_change = on_selection_change

        self._rows: dict[str, _TaskRowWidgets] = {}
        self._folder_headers: dict[str, _FolderHeaderWidgets] = {}
        self._folder_order: list[str] = []
        self._next_grid_row: int = 0
        self._controls_enabled: bool = True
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

        col0_box = ctk.CTkFrame(header, fg_color="transparent")
        col0_box.grid(row=0, column=0, sticky="ew", padx=(22, 8), pady=4)

        self.select_all_var = ctk.BooleanVar(value=False)
        self.select_all_chk = ctk.CTkCheckBox(
            col0_box,
            text="",
            variable=self.select_all_var,
            width=22,
            checkbox_width=17,
            checkbox_height=17,
            border_color="#94A3B8",
            state="disabled",
            command=self._handle_select_all_toggle,
        )
        self.select_all_chk.pack(side="left", padx=(0, 6))

        self.file_header_label = ctk.CTkLabel(
            col0_box,
            text=self.translator.t("col.file"),
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#E2E8F0",
            anchor="w",
        )
        self.file_header_label.pack(side="left", fill="x", expand=True)

        other_cols = [
            self.translator.t("col.size_duration"),
            self.translator.t("col.profile"),
            self.translator.t("col.track_lr"),
            self.translator.t("col.levels"),
            self.translator.t("col.status"),
            self.translator.t("col.actions"),
        ]
        for idx, title in enumerate(other_cols, start=1):
            lbl = ctk.CTkLabel(
                header,
                text=title,
                font=ctk.CTkFont(size=12, weight="bold"),
                text_color="#E2E8F0",
                anchor="w",
            )
            lbl.grid(row=0, column=idx, sticky="ew", padx=8, pady=6)

    def _create_folder_header(self, folder: Path, fkey: str, grid_row: int) -> _FolderHeaderWidgets:
        banner = ctk.CTkFrame(self.scroll, fg_color="#172554", corner_radius=6)
        banner.grid(
            row=grid_row,
            column=0,
            sticky="ew",
            padx=4,
            pady=(10, 2) if grid_row > 0 else (4, 2),
        )

        select_var = ctk.BooleanVar(value=True)
        select_chk = ctk.CTkCheckBox(
            banner,
            text="",
            variable=select_var,
            width=22,
            checkbox_width=17,
            checkbox_height=17,
            border_color="#94A3B8",
            state="normal" if self._controls_enabled else "disabled",
            command=lambda fk=fkey: self._handle_folder_toggle(fk),
        )
        select_chk.pack(side="left", padx=(10, 6), pady=5)

        label = ctk.CTkLabel(
            banner,
            text=format_folder_header_text(folder),
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#93C5FD",
            anchor="w",
        )
        label.pack(side="left", fill="x", expand=True, padx=(0, 10), pady=5)

        hdr = _FolderHeaderWidgets(
            folder=folder,
            folder_key=fkey,
            frame=banner,
            select_var=select_var,
            select_chk=select_chk,
            label=label,
        )
        self._folder_headers[fkey] = hdr
        return hdr

    def _relayout_rows(self) -> None:
        self._next_grid_row = 0

        if not self._rows:
            for hdr in self._folder_headers.values():
                hdr.frame.destroy()
            self._folder_headers.clear()
            self._folder_order.clear()
            self.empty_label.grid(row=0, column=0, pady=48, padx=20)
            self._sync_selection_headers()
            return

        grouped: dict[str, list[_TaskRowWidgets]] = {}
        for row in self._rows.values():
            grouped.setdefault(row.folder_key, []).append(row)

        # Eliminar cabeceras huérfanas y conservar el orden de carpetas existentes
        active_order = [fk for fk in self._folder_order if fk in grouped]
        for fk in grouped:
            if fk not in active_order:
                active_order.append(fk)
        for fk in list(self._folder_headers.keys()):
            if fk not in grouped:
                self._folder_headers.pop(fk).frame.destroy()
        self._folder_order = active_order

        for fk in self._folder_order:
            rows_in_folder = grouped[fk]
            hdr = self._folder_headers.get(fk)
            if hdr is None:
                self._create_folder_header(rows_in_folder[0].folder, fk, self._next_grid_row)
            else:
                hdr.frame.grid_configure(
                    row=self._next_grid_row,
                    pady=(10, 2) if self._next_grid_row > 0 else (4, 2),
                )
            self._next_grid_row += 1

            for r in rows_in_folder:
                r.frame.grid_configure(row=self._next_grid_row)
                self._next_grid_row += 1

        self._sync_selection_headers()

    def add_task(self, task: FileTask) -> None:
        """Añade una nueva fila a la Tabla Inteligente (agrupada bajo su carpeta)."""
        if task.task_id in self._rows:
            self.update_task(task)
            return

        self.empty_label.grid_forget()
        folder = task.source_path.parent
        fkey = _folder_key(folder)

        needs_relayout = fkey in self._folder_headers and (
            not self._folder_order or self._folder_order[-1] != fkey
        )
        if fkey not in self._folder_headers:
            self._create_folder_header(folder, fkey, self._next_grid_row)
            self._folder_order.append(fkey)
            self._next_grid_row += 1

        row_idx = self._next_grid_row
        self._next_grid_row += 1

        row_frame = ctk.CTkFrame(self.scroll, fg_color=_ROW_BG_SELECTED, corner_radius=8)
        row_frame.grid(row=row_idx, column=0, sticky="ew", padx=4, pady=4)
        for col, w in enumerate((3, 2, 2, 3, 2, 2, 1)):
            row_frame.grid_columnconfigure(col, weight=w)

        file_box = ctk.CTkFrame(row_frame, fg_color="transparent")
        file_box.grid(row=0, column=0, sticky="ew", padx=(10, 8), pady=6)

        select_var = ctk.BooleanVar(value=task.selected)
        select_chk = ctk.CTkCheckBox(
            file_box,
            text="",
            variable=select_var,
            width=22,
            checkbox_width=17,
            checkbox_height=17,
            border_color="#94A3B8",
            state="normal" if self._controls_enabled else "disabled",
            command=lambda tid=task.task_id: self._handle_row_toggle(tid),
        )
        select_chk.pack(side="left", padx=(0, 6))

        file_label = ctk.CTkLabel(
            file_box,
            text=task.source_path.name,
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=_FILE_TEXT_SELECTED,
            anchor="w",
            justify="left",
            wraplength=205,
        )
        file_label.pack(side="left", fill="x", expand=True)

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
            state="normal" if self._controls_enabled else "disabled",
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
            state="normal" if self._controls_enabled else "disabled",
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
            state="normal" if self._controls_enabled else "disabled",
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
            width=54,
            height=26,
            font=ctk.CTkFont(size=11),
            state="normal" if self._controls_enabled else "disabled",
            command=lambda t=task: self.on_preview(t),
        )
        preview_btn.pack(side="left")

        self._rows[task.task_id] = _TaskRowWidgets(
            task=task,
            folder=folder,
            folder_key=fkey,
            frame=row_frame,
            select_var=select_var,
            select_chk=select_chk,
            file_label=file_label,
            profile_menu=profile_menu,
            track_btn=track_btn,
            invert_chk=invert_chk,
            equal_lr_chk=equal_lr_chk,
            levels_label=levels_label,
            status_label=status_label,
            progress_bar=progress_bar,
            preview_btn=preview_btn,
        )
        if needs_relayout:
            self._relayout_rows()
        self.update_task(task)

    def update_task(self, task: FileTask) -> None:
        """Actualiza estado, selección, progreso, niveles y pista de una tarea existente."""
        row = self._rows.get(task.task_id)
        if row is None:
            return

        row.select_var.set(task.selected)
        self._apply_row_selection_style(row)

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
        self._sync_selection_headers()

    def set_task_selected(self, task_id: str, selected: bool) -> None:
        """Selecciona o deselecciona un archivo concreto y sincroniza cabeceras."""
        row = self._rows.get(task_id)
        if row is None:
            return
        self._apply_task_selection(row, selected, notify=True)
        self._sync_selection_headers()

    def set_folder_selected(self, folder: Path, selected: bool) -> None:
        """Selecciona o deselecciona todos los archivos de una carpeta."""
        fkey = _folder_key(folder)
        for row in self._rows.values():
            if row.folder_key == fkey:
                self._apply_task_selection(row, selected, notify=True)
        self._sync_selection_headers()

    def set_all_selected(self, selected: bool) -> None:
        """Selecciona o deselecciona todos los archivos de la tabla."""
        for row in self._rows.values():
            self._apply_task_selection(row, selected, notify=True)
        self._sync_selection_headers()

    def clear(self) -> None:
        """Vacía todas las filas y cabeceras de carpeta de la tabla."""
        for task_id in list(self._rows.keys()):
            row = self._rows.pop(task_id)
            row.frame.destroy()
        for hdr in self._folder_headers.values():
            hdr.frame.destroy()
        self._folder_headers.clear()
        self._folder_order.clear()
        self._next_grid_row = 0
        self.empty_label.grid(row=0, column=0, pady=48, padx=20)
        self._sync_selection_headers()

    def set_controls_enabled(self, enabled: bool) -> None:
        """Habilita o bloquea controles editables durante la ejecución de la cola."""
        self._controls_enabled = enabled
        state = "normal" if enabled else "disabled"
        self.select_all_chk.configure(state="normal" if (enabled and self._rows) else "disabled")
        for hdr in self._folder_headers.values():
            hdr.select_chk.configure(state=state)
        for row in self._rows.values():
            row.select_chk.configure(state=state)
            row.profile_menu.configure(state=state)
            row.invert_chk.configure(state=state)
            row.equal_lr_chk.configure(state=state)
            row.preview_btn.configure(state=state)

    def _apply_row_selection_style(self, row: _TaskRowWidgets) -> None:
        if row.task.selected:
            row.frame.configure(fg_color=_ROW_BG_SELECTED)
            row.file_label.configure(text_color=_FILE_TEXT_SELECTED)
        else:
            row.frame.configure(fg_color=_ROW_BG_UNSELECTED)
            row.file_label.configure(text_color=_FILE_TEXT_UNSELECTED)

    def _apply_task_selection(
        self,
        row: _TaskRowWidgets,
        selected: bool,
        *,
        notify: bool,
    ) -> None:
        changed = row.task.selected != selected
        row.task.selected = selected
        row.select_var.set(selected)
        self._apply_row_selection_style(row)
        if notify and changed and self.on_selection_change is not None:
            self.on_selection_change(row.task, selected)

    def _sync_selection_headers(self) -> None:
        if not self._rows:
            self.select_all_var.set(False)
            self.select_all_chk.configure(state="disabled")
            self.file_header_label.configure(text=self.translator.t("col.file"))
            return

        for fkey, hdr in self._folder_headers.items():
            folder_rows = [r for r in self._rows.values() if r.folder_key == fkey]
            hdr.select_var.set(bool(folder_rows) and all(r.task.selected for r in folder_rows))

        total = len(self._rows)
        selected_count = sum(1 for r in self._rows.values() if r.task.selected)
        self.select_all_var.set(selected_count == total)
        self.select_all_chk.configure(state="normal" if self._controls_enabled else "disabled")
        self.file_header_label.configure(
            text=f"{self.translator.t('col.file')} ({selected_count}/{total})"
        )

    def _handle_row_toggle(self, task_id: str) -> None:
        row = self._rows.get(task_id)
        if row is None:
            return
        self._apply_task_selection(row, bool(row.select_var.get()), notify=True)
        self._sync_selection_headers()

    def _handle_folder_toggle(self, fkey: str) -> None:
        hdr = self._folder_headers.get(fkey)
        if hdr is None:
            return
        self.set_folder_selected(hdr.folder, bool(hdr.select_var.get()))

    def _handle_select_all_toggle(self) -> None:
        if not self._rows:
            self.select_all_var.set(False)
            return
        self.set_all_selected(bool(self.select_all_var.get()))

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
