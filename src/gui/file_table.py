"""Componente de Tabla Inteligente virtualizada para miles de archivos sin límites Win32."""

from __future__ import annotations

import os
from pathlib import Path
import tkinter as tk
from typing import Callable

import customtkinter as ctk

from src.core.models import FileTask, MediaProfile, TaskStatus
from src.gui.help_widgets import HelpButton, attach_hint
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

# Alturas estimadas (px lógicos) para calcular cuántos elementos caben sin recortar
_EST_FOLDER_HEIGHT = 38
_EST_ROW_HEIGHT = 70
_MAX_POOL_SLOTS = 24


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


def _format_size_and_media_info(task: FileTask) -> str:
    base = f"{_format_size(task.probe.file_size_bytes)} · {_format_duration(task.probe.max_duration_seconds)}"
    if not task.probe.is_audio_only or not task.probe.audio_streams:
        return base
    stream = task.probe.audio_streams[0]
    khz = f"{stream.sample_rate / 1000.0:.1f} kHz".replace(".0 kHz", " kHz")
    bps = stream.bit_rate or task.probe.format_bit_rate
    codec = (stream.codec_name or "").lower()
    if codec.startswith("pcm_") or codec in ("flac", "alac"):
        detail = f"{khz} · {codec.upper()}"
    elif bps and bps > 0:
        detail = f"{khz} · {int(round(bps / 1000.0))} kbps"
    else:
        detail = f"{khz} · {codec.upper() or 'AUDIO'}"
    return f"{base}\n{detail}"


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


class _FolderSlot:
    """Widget reutilizable del pool para cabeceras de carpeta visibles."""

    def __init__(
        self,
        parent: ctk.CTkBaseClass,
        translator: Translator,
        on_toggle: Callable[[_FolderSlot], None],
    ) -> None:
        self.bound_folder_key: str | None = None
        self.frame = ctk.CTkFrame(parent, fg_color="#172554", corner_radius=6)
        self.select_var = ctk.BooleanVar(value=True)
        self.select_chk = ctk.CTkCheckBox(
            self.frame,
            text="",
            variable=self.select_var,
            width=22,
            checkbox_width=17,
            checkbox_height=17,
            border_color="#94A3B8",
            command=lambda: on_toggle(self),
        )
        self.select_chk.pack(side="left", padx=(10, 6), pady=5)
        attach_hint(self.select_chk, translator, "row_select_folder")

        self.label = ctk.CTkLabel(
            self.frame,
            text="",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#93C5FD",
            anchor="w",
        )
        self.label.pack(side="left", fill="x", expand=True, padx=(0, 10), pady=5)


class _TaskRowSlot:
    """Widget reutilizable del pool para filas de archivo visibles."""

    def __init__(
        self,
        parent: ctk.CTkBaseClass,
        translator: Translator,
        on_row_toggle: Callable[[_TaskRowSlot], None],
        on_profile_click: Callable[[_TaskRowSlot], None],
        on_track_click: Callable[[_TaskRowSlot], None],
        on_invert_toggle: Callable[[_TaskRowSlot], None],
        on_equal_lr_toggle: Callable[[_TaskRowSlot], None],
        on_preview_click: Callable[[_TaskRowSlot], None],
    ) -> None:
        self.bound_task_id: str | None = None
        self.frame = ctk.CTkFrame(parent, fg_color=_ROW_BG_SELECTED, corner_radius=8)
        for col, w in enumerate((3, 2, 2, 3, 2, 2, 1)):
            self.frame.grid_columnconfigure(col, weight=w)

        file_box = ctk.CTkFrame(self.frame, fg_color="transparent")
        file_box.grid(row=0, column=0, sticky="ew", padx=(10, 8), pady=6)

        self.select_var = ctk.BooleanVar(value=True)
        self.select_chk = ctk.CTkCheckBox(
            file_box,
            text="",
            variable=self.select_var,
            width=22,
            checkbox_width=17,
            checkbox_height=17,
            border_color="#94A3B8",
            command=lambda: on_row_toggle(self),
        )
        self.select_chk.pack(side="left", padx=(0, 6))
        attach_hint(self.select_chk, translator, "row_select_file")

        self.file_label = ctk.CTkLabel(
            file_box,
            text="",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=_FILE_TEXT_SELECTED,
            anchor="w",
            justify="left",
            wraplength=205,
        )
        self.file_label.pack(side="left", fill="x", expand=True)

        self.size_dur_label = ctk.CTkLabel(
            self.frame,
            text="",
            font=ctk.CTkFont(size=11),
            text_color="#CBD5E1",
            anchor="w",
            justify="left",
        )
        self.size_dur_label.grid(row=0, column=1, sticky="w", padx=8, pady=6)

        self.profile_btn = ctk.CTkButton(
            self.frame,
            text="",
            width=190,
            height=26,
            fg_color="#1F6AA5",
            hover_color="#144870",
            anchor="w",
            font=ctk.CTkFont(size=11),
            command=lambda: on_profile_click(self),
        )
        self.profile_btn.grid(row=0, column=2, sticky="ew", padx=6, pady=6)
        attach_hint(self.profile_btn, translator, "row_profile")

        track_lr_box = ctk.CTkFrame(self.frame, fg_color="transparent")
        track_lr_box.grid(row=0, column=3, sticky="ew", padx=4, pady=4)

        self.track_btn = ctk.CTkButton(
            track_lr_box,
            text="",
            width=88,
            height=24,
            font=ctk.CTkFont(size=11),
            command=lambda: on_track_click(self),
        )
        self.track_btn.pack(side="left", padx=(0, 6))
        attach_hint(self.track_btn, translator, "row_track")

        checks_box = ctk.CTkFrame(track_lr_box, fg_color="transparent")
        checks_box.pack(side="left")

        self.inv_var = ctk.BooleanVar(value=False)
        self.invert_chk = ctk.CTkCheckBox(
            checks_box,
            text=translator.t("label.invert_lr"),
            variable=self.inv_var,
            width=82,
            checkbox_width=15,
            checkbox_height=15,
            font=ctk.CTkFont(size=11),
            command=lambda: on_invert_toggle(self),
        )
        self.invert_chk.pack(anchor="w")
        attach_hint(self.invert_chk, translator, "row_invert_lr")

        self.eq_var = ctk.BooleanVar(value=False)
        self.equal_lr_chk = ctk.CTkCheckBox(
            checks_box,
            text=translator.t("label.equal_lr"),
            variable=self.eq_var,
            width=82,
            checkbox_width=15,
            checkbox_height=15,
            font=ctk.CTkFont(size=11),
            command=lambda: on_equal_lr_toggle(self),
        )
        self.equal_lr_chk.pack(anchor="w", pady=(2, 0))
        attach_hint(self.equal_lr_chk, translator, "row_equal_lr")

        self.levels_label = ctk.CTkLabel(
            self.frame,
            text="—",
            font=ctk.CTkFont(size=11),
            text_color="#94A3B8",
            anchor="w",
        )
        self.levels_label.grid(row=0, column=4, sticky="w", padx=8, pady=6)
        attach_hint(self.levels_label, translator, "row_levels")

        status_box = ctk.CTkFrame(self.frame, fg_color="transparent")
        status_box.grid(row=0, column=5, sticky="ew", padx=6, pady=4)
        self.status_label = ctk.CTkLabel(
            status_box,
            text="",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#94A3B8",
            anchor="w",
        )
        self.status_label.pack(fill="x")
        self.progress_bar = ctk.CTkProgressBar(status_box, height=7)
        self.progress_bar.pack(fill="x", pady=(3, 0))
        self.progress_bar.set(0.0)

        actions_box = ctk.CTkFrame(self.frame, fg_color="transparent")
        actions_box.grid(row=0, column=6, sticky="e", padx=6, pady=4)
        self.preview_btn = ctk.CTkButton(
            actions_box,
            text=translator.t("btn.preview_short"),
            width=54,
            height=26,
            font=ctk.CTkFont(size=11),
            command=lambda: on_preview_click(self),
        )
        self.preview_btn.pack(side="left")
        attach_hint(self.preview_btn, translator, "row_preview")


class SmartFileTable(ctk.CTkFrame):
    """Tabla central virtualizada con selección global/carpeta/archivo y pool de widgets."""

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

        # Estado de datos puro (escala sin límite a miles de archivos)
        self._tasks_by_id: dict[str, FileTask] = {}
        self._folder_order: list[str] = []
        self._folder_paths: dict[str, Path] = {}
        self._folder_task_ids: dict[str, list[str]] = {}
        self._items: list[tuple[str, str]] = []  # ("folder", fkey) | ("task", task_id)
        self._top_index: int = 0
        self._last_viewport_height: int = 0
        self._controls_enabled: bool = True
        self._menu_active_task: FileTask | None = None

        # Pool reutilizable de widgets visibles (máximo ~10-20 filas reales en memoria)
        self._folder_pool: list[_FolderSlot] = []
        self._row_pool: list[_TaskRowSlot] = []
        self._visible_folders: dict[str, _FolderSlot] = {}
        self._visible_rows: dict[str, _TaskRowSlot] = {}

        self._profile_label_to_enum: dict[str, MediaProfile] = {
            self.translator.get_profile_label(p): p for p in MediaProfile
        }
        self._shared_profile_menu = tk.Menu(
            self,
            tearoff=0,
            bg="#1E293B",
            fg="#F8FAFC",
            activebackground="#1F6AA5",
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
        )
        for label in self._profile_label_to_enum:
            self._shared_profile_menu.add_command(
                label=label,
                command=lambda chosen=label: self._on_shared_profile_chosen(chosen),
            )

        self.header_help_buttons: dict[str, HelpButton] = {}
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._build_header()

        self.body = ctk.CTkFrame(self, fg_color="#0B1220", corner_radius=8)
        self.body.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_columnconfigure(1, weight=0)
        self.body.grid_rowconfigure(0, weight=1)

        self.viewport = ctk.CTkFrame(self.body, fg_color="transparent")
        self.viewport.grid(row=0, column=0, sticky="nsew", padx=(4, 2), pady=4)
        self.viewport.grid_columnconfigure(0, weight=1)
        self.viewport.bind("<Configure>", self._on_viewport_configure)

        self.scrollbar = ctk.CTkScrollbar(
            self.body,
            orientation="vertical",
            command=self._on_scrollbar,
        )
        self.scrollbar.grid(row=0, column=1, sticky="ns", padx=(0, 4), pady=4)
        self.scrollbar.set(0.0, 1.0)

        self.empty_label = ctk.CTkLabel(
            self.viewport,
            text=self.translator.t("label.empty_table"),
            text_color="#94A3B8",
            font=ctk.CTkFont(size=13),
        )
        self.empty_label.grid(row=0, column=0, pady=48, padx=20)

        self._toplevel = self.winfo_toplevel()
        self._wheel_bind_id = self._toplevel.bind("<MouseWheel>", self._on_mousewheel, add="+")

    def destroy(self) -> None:
        try:
            if self._wheel_bind_id and self._toplevel.winfo_exists():
                self._toplevel.unbind("<MouseWheel>", self._wheel_bind_id)
        except tk.TclError:
            pass
        super().destroy()

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, fg_color="#1E293B", corner_radius=6, height=34)
        header.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 4))
        weights = [3, 2, 2, 3, 2, 2, 1]
        for idx, w in enumerate(weights):
            header.grid_columnconfigure(idx, weight=w)

        col0_box = ctk.CTkFrame(header, fg_color="transparent")
        col0_box.grid(row=0, column=0, sticky="ew", padx=(18, 8), pady=4)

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
        attach_hint(self.select_all_chk, self.translator, "row_select_all")

        self.file_header_label = ctk.CTkLabel(
            col0_box,
            text=self.translator.t("col.file"),
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#E2E8F0",
            anchor="w",
        )
        self.file_header_label.pack(side="left")
        attach_hint(self.file_header_label, self.translator, "table_selection")

        sel_help = HelpButton(col0_box, translator=self.translator, topic="table_selection", size=19)
        sel_help.pack(side="left", padx=(6, 0))
        self.header_help_buttons["table_selection"] = sel_help

        other_cols: list[tuple[str, str | None]] = [
            (self.translator.t("col.size_duration"), None),
            (self.translator.t("col.profile"), "table_profile"),
            (self.translator.t("col.track_lr"), "table_track_lr"),
            (self.translator.t("col.levels"), "table_levels"),
            (self.translator.t("col.status"), None),
            (self.translator.t("col.actions"), "table_preview"),
        ]
        for idx, (title, help_topic) in enumerate(other_cols, start=1):
            if help_topic is None:
                lbl = ctk.CTkLabel(
                    header,
                    text=title,
                    font=ctk.CTkFont(size=12, weight="bold"),
                    text_color="#E2E8F0",
                    anchor="w",
                )
                lbl.grid(row=0, column=idx, sticky="ew", padx=8, pady=6)
            else:
                col_box = ctk.CTkFrame(header, fg_color="transparent")
                col_box.grid(row=0, column=idx, sticky="ew", padx=8, pady=4)
                lbl = ctk.CTkLabel(
                    col_box,
                    text=title,
                    font=ctk.CTkFont(size=12, weight="bold"),
                    text_color="#E2E8F0",
                    anchor="w",
                )
                lbl.pack(side="left")
                attach_hint(lbl, self.translator, help_topic)
                hbtn = HelpButton(col_box, translator=self.translator, topic=help_topic, size=19)
                hbtn.pack(side="left", padx=(5, 0))
                self.header_help_buttons[help_topic] = hbtn

    # ------------------------------------------------------------------
    # API pública
    # ------------------------------------------------------------------

    def add_tasks(self, tasks: list[FileTask]) -> None:
        """Añade un lote de tareas agrupadas por carpeta en O(N) con un único refresco."""
        if not tasks:
            return
        for task in tasks:
            self._register_task(task)
        self._rebuild_items_list()
        self._render_viewport()
        self._sync_selection_headers()

    def add_task(self, task: FileTask) -> None:
        """Añade una nueva fila a la Tabla Inteligente (agrupada bajo su carpeta)."""
        if task.task_id in self._tasks_by_id:
            self.update_task(task)
            return
        self._register_task(task)
        self._rebuild_items_list()
        self._render_viewport()
        self._sync_selection_headers()

    def update_task(self, task: FileTask) -> None:
        """Actualiza estado, selección, progreso, niveles y pista de una tarea."""
        if task.task_id not in self._tasks_by_id:
            return
        self._tasks_by_id[task.task_id] = task
        slot = self._visible_rows.get(task.task_id)
        if slot is not None:
            self._bind_row_slot(slot, task)
        self._sync_selection_headers()

    def set_empty_message(self, text: str) -> None:
        """Actualiza el mensaje informativo mostrado cuando la tabla está vacía."""
        self.empty_label.configure(text=text)

    def set_task_selected(self, task_id: str, selected: bool) -> None:
        """Selecciona o deselecciona un archivo concreto y sincroniza cabeceras."""
        task = self._tasks_by_id.get(task_id)
        if task is None:
            return
        self._apply_task_selection(task, selected, notify=True)
        self._sync_selection_headers()

    def set_folder_selected(self, folder: Path, selected: bool) -> None:
        """Selecciona o deselecciona todos los archivos de una carpeta."""
        fkey = _folder_key(folder)
        for tid in self._folder_task_ids.get(fkey, ()):
            task = self._tasks_by_id.get(tid)
            if task is not None:
                self._apply_task_selection(task, selected, notify=True)
        self._sync_selection_headers()

    def set_all_selected(self, selected: bool) -> None:
        """Selecciona o deselecciona todos los archivos de la tabla."""
        for task in self._tasks_by_id.values():
            self._apply_task_selection(task, selected, notify=True)
        self._sync_selection_headers()

    def scroll_to_index(self, index: int) -> None:
        """Desplaza el viewport virtual al índice de elemento indicado."""
        max_top = self._compute_max_top_index()
        clamped = max(0, min(max_top, index))
        if clamped != self._top_index:
            self._top_index = clamped
            self._render_viewport()

    def clear(self) -> None:
        """Vacía todas las tareas y cabeceras de la tabla de forma instantánea."""
        self._tasks_by_id.clear()
        self._folder_order.clear()
        self._folder_paths.clear()
        self._folder_task_ids.clear()
        self._items.clear()
        self._top_index = 0
        self._render_viewport()
        self._sync_selection_headers()

    def set_controls_enabled(self, enabled: bool) -> None:
        """Habilita o bloquea controles editables durante la ejecución de la cola."""
        self._controls_enabled = enabled
        state = "normal" if enabled else "disabled"
        self.select_all_chk.configure(
            state="normal" if (enabled and self._tasks_by_id) else "disabled"
        )
        for fslot in self._visible_folders.values():
            fslot.select_chk.configure(state=state)
        for rslot in self._visible_rows.values():
            rslot.select_chk.configure(state=state)
            rslot.profile_btn.configure(state=state)
            rslot.invert_chk.configure(state=state)
            rslot.equal_lr_chk.configure(state=state)
            rslot.preview_btn.configure(state=state)

    # ------------------------------------------------------------------
    # Gestión interna de datos y virtualización del viewport
    # ------------------------------------------------------------------

    def _register_task(self, task: FileTask) -> None:
        self._tasks_by_id[task.task_id] = task
        folder = task.source_path.parent
        fkey = _folder_key(folder)
        if fkey not in self._folder_task_ids:
            self._folder_order.append(fkey)
            self._folder_paths[fkey] = folder
            self._folder_task_ids[fkey] = []
        if task.task_id not in self._folder_task_ids[fkey]:
            self._folder_task_ids[fkey].append(task.task_id)

    def _rebuild_items_list(self) -> None:
        items: list[tuple[str, str]] = []
        for fkey in self._folder_order:
            tids = self._folder_task_ids.get(fkey)
            if not tids:
                continue
            items.append(("folder", fkey))
            for tid in tids:
                items.append(("task", tid))
        self._items = items
        max_top = self._compute_max_top_index()
        if self._top_index > max_top:
            self._top_index = max_top

    def _effective_viewport_height(self) -> int:
        try:
            raw_h = self.viewport.winfo_height()
            scaling = self._get_widget_scaling()
            logical_h = int(raw_h / scaling) if scaling > 0 else raw_h
        except (tk.TclError, AttributeError):
            logical_h = 0
        return logical_h if logical_h >= 120 else 440

    def _item_height(self, kind: str) -> int:
        return _EST_FOLDER_HEIGHT if kind == "folder" else _EST_ROW_HEIGHT

    def _compute_max_top_index(self) -> int:
        total = len(self._items)
        if total <= 1:
            return 0
        avail = self._effective_viewport_height()
        used = 0
        count_from_end = 0
        for kind, _ in reversed(self._items):
            h = self._item_height(kind)
            if count_from_end > 0 and used + h > avail:
                break
            used += h
            count_from_end += 1
            if count_from_end >= _MAX_POOL_SLOTS:
                break
        return max(0, total - max(1, count_from_end))

    def _acquire_folder_slot(self, idx: int) -> _FolderSlot:
        while len(self._folder_pool) <= idx:
            self._folder_pool.append(
                _FolderSlot(self.viewport, self.translator, self._handle_folder_slot_toggle)
            )
        return self._folder_pool[idx]

    def _acquire_row_slot(self, idx: int) -> _TaskRowSlot:
        while len(self._row_pool) <= idx:
            self._row_pool.append(
                _TaskRowSlot(
                    self.viewport,
                    self.translator,
                    on_row_toggle=self._handle_row_slot_toggle,
                    on_profile_click=self._handle_profile_slot_click,
                    on_track_click=self._handle_track_slot_click,
                    on_invert_toggle=self._handle_invert_slot_toggle,
                    on_equal_lr_toggle=self._handle_equal_lr_slot_toggle,
                    on_preview_click=self._handle_preview_slot_click,
                )
            )
        return self._row_pool[idx]

    def _bind_folder_slot(self, slot: _FolderSlot, fkey: str) -> None:
        slot.bound_folder_key = fkey
        folder = self._folder_paths[fkey]
        tids = self._folder_task_ids.get(fkey, ())
        all_selected = bool(tids) and all(
            self._tasks_by_id[tid].selected for tid in tids if tid in self._tasks_by_id
        )
        slot.select_var.set(all_selected)
        slot.select_chk.configure(state="normal" if self._controls_enabled else "disabled")
        slot.label.configure(text=format_folder_header_text(folder))

    def _bind_row_slot(self, slot: _TaskRowSlot, task: FileTask) -> None:
        slot.bound_task_id = task.task_id
        state = "normal" if self._controls_enabled else "disabled"

        slot.select_var.set(task.selected)
        slot.select_chk.configure(state=state)
        self._apply_row_slot_selection_style(slot, task.selected)

        if task.output_path is not None and task.status == TaskStatus.COMPLETED:
            slot.file_label.configure(text=f"{task.source_path.name}\n→ {task.output_path.name}")
        else:
            slot.file_label.configure(text=task.source_path.name)

        slot.size_dur_label.configure(text=_format_size_and_media_info(task))
        slot.profile_btn.configure(
            text=f"{self.translator.get_profile_label(task.profile)}  ▾",
            state=state,
        )

        slot.track_btn.configure(text=self._track_btn_text(task))
        if task.profile == MediaProfile.VIDEO_MULTITRACK and not task.confirmed:
            slot.track_btn.configure(fg_color="#D97706", hover_color="#B45309")
        else:
            slot.track_btn.configure(fg_color="#1F6AA5", hover_color="#144870")

        if task.profile != MediaProfile.VIDEO_MULTITRACK and len(task.probe.audio_streams) <= 1:
            slot.track_btn.configure(state="disabled")
        else:
            slot.track_btn.configure(state=state)

        slot.inv_var.set(task.invert_lr)
        slot.invert_chk.configure(state=state)
        slot.eq_var.set(task.equal_lr)
        slot.equal_lr_chk.configure(state=state)
        slot.preview_btn.configure(state=state)

        slot.levels_label.configure(text=self._format_levels(task))

        status_text = self.translator.get_status_label(task.status)
        if task.status == TaskStatus.COMPLETED and task.status_detail:
            status_text = f"{status_text} · {task.status_detail}"
        elif task.status == TaskStatus.ERROR and task.error_message:
            short_err = task.error_message.splitlines()[0][:40]
            status_text = f"Error: {short_err}"
        slot.status_label.configure(
            text=status_text,
            text_color=_STATUS_COLORS.get(task.status, "#CBD5E1"),
        )
        slot.progress_bar.set(max(0.0, min(1.0, task.progress)))

    def _render_viewport(self) -> None:
        self._visible_folders.clear()
        self._visible_rows.clear()

        if not self._items:
            for fslot in self._folder_pool:
                fslot.bound_folder_key = None
                fslot.frame.grid_forget()
            for rslot in self._row_pool:
                rslot.bound_task_id = None
                rslot.frame.grid_forget()
            self.empty_label.grid(row=0, column=0, pady=48, padx=20)
            self.scrollbar.set(0.0, 1.0)
            return

        self.empty_label.grid_forget()
        avail = self._effective_viewport_height()
        used_h = 0
        folder_used = 0
        row_used = 0
        grid_row = 0
        idx = self._top_index
        total = len(self._items)

        while idx < total and grid_row < _MAX_POOL_SLOTS:
            kind, key = self._items[idx]
            h = self._item_height(kind)
            if grid_row > 0 and used_h + h > avail:
                break

            if kind == "folder":
                fslot = self._acquire_folder_slot(folder_used)
                folder_used += 1
                self._bind_folder_slot(fslot, key)
                fslot.frame.grid(
                    row=grid_row,
                    column=0,
                    sticky="ew",
                    padx=4,
                    pady=(8, 2) if grid_row > 0 else (2, 2),
                )
                self._visible_folders[key] = fslot
            else:
                task = self._tasks_by_id[key]
                rslot = self._acquire_row_slot(row_used)
                row_used += 1
                self._bind_row_slot(rslot, task)
                rslot.frame.grid(
                    row=grid_row,
                    column=0,
                    sticky="ew",
                    padx=4,
                    pady=3,
                )
                self._visible_rows[key] = rslot

            used_h += h
            grid_row += 1
            idx += 1

        # Ocultar slots sobrantes del pool
        for fslot in self._folder_pool[folder_used:]:
            fslot.bound_folder_key = None
            fslot.frame.grid_forget()
        for rslot in self._row_pool[row_used:]:
            rslot.bound_task_id = None
            rslot.frame.grid_forget()

        shown = max(1, idx - self._top_index)
        first = self._top_index / max(1, total)
        last = min(1.0, (self._top_index + shown) / max(1, total))
        self.scrollbar.set(first, last)

    # ------------------------------------------------------------------
    # Scrollbar, rueda de ratón y redimensionado
    # ------------------------------------------------------------------

    def _on_viewport_configure(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        new_h = int(getattr(event, "height", 0))
        if abs(new_h - self._last_viewport_height) >= 16:
            self._last_viewport_height = new_h
            max_top = self._compute_max_top_index()
            if self._top_index > max_top:
                self._top_index = max_top
            if self._items:
                self._render_viewport()

    def _on_scrollbar(self, action: str, *args: str) -> None:
        if not self._items:
            return
        max_top = self._compute_max_top_index()
        if max_top <= 0:
            self._top_index = 0
            self._render_viewport()
            return

        if action == "moveto" and args:
            frac = max(0.0, min(1.0, float(args[0])))
            new_top = int(round(frac * len(self._items)))
            self.scroll_to_index(new_top)
        elif action == "scroll" and len(args) >= 2:
            amount = int(args[0])
            unit = args[1]
            step = max(1, len(self._visible_rows) + len(self._visible_folders) - 1) if unit == "pages" else 1
            self.scroll_to_index(self._top_index + amount * step)

    def _on_mousewheel(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        if not self._items:
            return
        try:
            if not self.winfo_exists() or not self.winfo_viewable():
                return
            px, py = self.winfo_pointerxy()
            x0, y0 = self.body.winfo_rootx(), self.body.winfo_rooty()
            x1, y1 = x0 + self.body.winfo_width(), y0 + self.body.winfo_height()
            if not (x0 <= px <= x1 and y0 <= py <= y1):
                return
        except tk.TclError:
            return

        delta = getattr(event, "delta", 0)
        if delta == 0:
            return
        step = -3 if delta > 0 else 3
        self.scroll_to_index(self._top_index + step)

    # ------------------------------------------------------------------
    # Sincronización de selección y manejadores de eventos
    # ------------------------------------------------------------------

    def _apply_row_slot_selection_style(self, slot: _TaskRowSlot, selected: bool) -> None:
        if selected:
            slot.frame.configure(fg_color=_ROW_BG_SELECTED)
            slot.file_label.configure(text_color=_FILE_TEXT_SELECTED)
        else:
            slot.frame.configure(fg_color=_ROW_BG_UNSELECTED)
            slot.file_label.configure(text_color=_FILE_TEXT_UNSELECTED)

    def _apply_task_selection(
        self,
        task: FileTask,
        selected: bool,
        *,
        notify: bool,
    ) -> None:
        changed = task.selected != selected
        task.selected = selected
        slot = self._visible_rows.get(task.task_id)
        if slot is not None:
            slot.select_var.set(selected)
            self._apply_row_slot_selection_style(slot, selected)
        if notify and changed and self.on_selection_change is not None:
            self.on_selection_change(task, selected)

    def _sync_selection_headers(self) -> None:
        if not self._tasks_by_id:
            self.select_all_var.set(False)
            self.select_all_chk.configure(state="disabled")
            self.file_header_label.configure(text=self.translator.t("col.file"))
            return

        for fkey, fslot in self._visible_folders.items():
            tids = self._folder_task_ids.get(fkey, ())
            fslot.select_var.set(
                bool(tids)
                and all(self._tasks_by_id[tid].selected for tid in tids if tid in self._tasks_by_id)
            )

        total = len(self._tasks_by_id)
        selected_count = sum(1 for t in self._tasks_by_id.values() if t.selected)
        self.select_all_var.set(selected_count == total)
        self.select_all_chk.configure(state="normal" if self._controls_enabled else "disabled")
        self.file_header_label.configure(
            text=f"{self.translator.t('col.file')} ({selected_count}/{total})"
        )

    def _handle_row_slot_toggle(self, slot: _TaskRowSlot) -> None:
        if slot.bound_task_id is None:
            return
        task = self._tasks_by_id.get(slot.bound_task_id)
        if task is None:
            return
        self._apply_task_selection(task, bool(slot.select_var.get()), notify=True)
        self._sync_selection_headers()

    def _handle_folder_slot_toggle(self, slot: _FolderSlot) -> None:
        if slot.bound_folder_key is None:
            return
        folder = self._folder_paths.get(slot.bound_folder_key)
        if folder is not None:
            self.set_folder_selected(folder, bool(slot.select_var.get()))

    def _handle_select_all_toggle(self) -> None:
        if not self._tasks_by_id:
            self.select_all_var.set(False)
            return
        self.set_all_selected(bool(self.select_all_var.get()))

    def _handle_profile_slot_click(self, slot: _TaskRowSlot) -> None:
        if not self._controls_enabled or slot.bound_task_id is None:
            return
        task = self._tasks_by_id.get(slot.bound_task_id)
        if task is None:
            return
        self._menu_active_task = task
        x = slot.profile_btn.winfo_rootx()
        y = slot.profile_btn.winfo_rooty() + slot.profile_btn.winfo_height()
        try:
            self._shared_profile_menu.tk_popup(x, y)
        finally:
            self._shared_profile_menu.grab_release()

    def _on_shared_profile_chosen(self, chosen_label: str) -> None:
        task = self._menu_active_task
        self._menu_active_task = None
        if task is not None:
            self._handle_profile(task, chosen_label)

    def _handle_track_slot_click(self, slot: _TaskRowSlot) -> None:
        if slot.bound_task_id is None:
            return
        task = self._tasks_by_id.get(slot.bound_task_id)
        if task is not None:
            self.on_select_track(task)

    def _handle_invert_slot_toggle(self, slot: _TaskRowSlot) -> None:
        if slot.bound_task_id is None:
            return
        task = self._tasks_by_id.get(slot.bound_task_id)
        if task is not None:
            self.on_invert_change(task, bool(slot.inv_var.get()))

    def _handle_equal_lr_slot_toggle(self, slot: _TaskRowSlot) -> None:
        if slot.bound_task_id is None or self.on_equal_lr_change is None:
            return
        task = self._tasks_by_id.get(slot.bound_task_id)
        if task is not None:
            self.on_equal_lr_change(task, bool(slot.eq_var.get()))

    def _handle_preview_slot_click(self, slot: _TaskRowSlot) -> None:
        if slot.bound_task_id is None:
            return
        task = self._tasks_by_id.get(slot.bound_task_id)
        if task is not None:
            self.on_preview(task)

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
