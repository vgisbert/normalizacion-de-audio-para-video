"""Componentes reutilizables de ayuda rápida (hints/tooltips) y ayuda extensa (?).

Todos los textos se resuelven dinámicamente a través de `Translator` en el momento
de mostrarse (al pasar el ratón o al pulsar `?`), garantizando compatibilidad total
con cambios futuros de idioma sin recrear widgets.
"""

from __future__ import annotations

import tkinter as tk
from typing import Callable

import customtkinter as ctk

from src.i18n.translator import Translator
from src.utils.win_icon import apply_window_icon

HintProvider = Callable[[], str]
KwargsProvider = Callable[[], dict[str, object]]


class QuickHint:
    """Tooltip emergente ligero, oscuro y sin parpadeo para widgets CustomTkinter."""

    _active_hint: QuickHint | None = None

    def __init__(
        self,
        widget: tk.Misc,
        text_provider: str | HintProvider,
        *,
        delay_ms: int = 380,
        wraplength: int = 340,
    ) -> None:
        self.widget = widget
        self._text_provider: HintProvider = (
            (lambda: text_provider) if isinstance(text_provider, str) else text_provider
        )
        self.delay_ms = delay_ms
        self.wraplength = wraplength

        self._show_after_id: str | None = None
        self._leave_after_id: str | None = None
        self._tip_window: tk.Toplevel | None = None

        self._bind_recursive(widget)
        # Mantener referencia viva en el widget para evitar recolección prematura
        try:
            setattr(widget, "_quick_hint", self)
        except Exception:
            pass

    def get_text(self) -> str:
        """Resuelve y devuelve el texto actual de la ayuda rápida."""
        try:
            return self._text_provider().strip()
        except Exception:
            return ""

    def set_text_provider(self, text_provider: str | HintProvider) -> None:
        """Actualiza el proveedor de texto del tooltip."""
        self._text_provider = (
            (lambda: text_provider) if isinstance(text_provider, str) else text_provider
        )

    def _bind_recursive(self, target: tk.Misc) -> None:
        try:
            target.bind("<Enter>", self._on_enter, add="+")
            target.bind("<Leave>", self._on_leave, add="+")
            target.bind("<ButtonPress>", self._on_dismiss, add="+")
            target.bind("<MouseWheel>", self._on_dismiss, add="+")
            target.bind("<Destroy>", self._on_destroy, add="+")
        except tk.TclError:
            return
        try:
            children = target.winfo_children()
        except tk.TclError:
            return
        for child in children:
            self._bind_recursive(child)

    def _cancel_timers(self) -> None:
        if self._show_after_id is not None:
            try:
                self.widget.after_cancel(self._show_after_id)
            except tk.TclError:
                pass
            self._show_after_id = None
        if self._leave_after_id is not None:
            try:
                self.widget.after_cancel(self._leave_after_id)
            except tk.TclError:
                pass
            self._leave_after_id = None

    def _pointer_inside_widget(self) -> bool:
        try:
            if not self.widget.winfo_exists() or not self.widget.winfo_viewable():
                return False
            px, py = self.widget.winfo_pointerxy()
            x0 = self.widget.winfo_rootx()
            y0 = self.widget.winfo_rooty()
            x1 = x0 + self.widget.winfo_width()
            y1 = y0 + self.widget.winfo_height()
            return x0 <= px <= x1 and y0 <= py <= y1
        except tk.TclError:
            return False

    def _on_enter(self, _event: tk.Event | None = None) -> None:  # type: ignore[type-arg]
        if self._leave_after_id is not None:
            try:
                self.widget.after_cancel(self._leave_after_id)
            except tk.TclError:
                pass
            self._leave_after_id = None
        if self._tip_window is not None or self._show_after_id is not None:
            return
        try:
            self._show_after_id = self.widget.after(self.delay_ms, self.show)
        except tk.TclError:
            self._show_after_id = None

    def _on_leave(self, _event: tk.Event | None = None) -> None:  # type: ignore[type-arg]
        if self._leave_after_id is not None:
            try:
                self.widget.after_cancel(self._leave_after_id)
            except tk.TclError:
                pass
        try:
            self._leave_after_id = self.widget.after(70, self._check_leave)
        except tk.TclError:
            self.hide()

    def _check_leave(self) -> None:
        self._leave_after_id = None
        if not self._pointer_inside_widget():
            self.hide()

    def _on_dismiss(self, _event: tk.Event | None = None) -> None:  # type: ignore[type-arg]
        self.hide()

    def _on_destroy(self, event: tk.Event | None = None) -> None:  # type: ignore[type-arg]
        if event is None or event.widget == self.widget:
            self.hide()

    def show(self) -> None:
        """Muestra el tooltip posicionado junto al widget y dentro de la pantalla."""
        self._show_after_id = None
        if self._tip_window is not None:
            return
        try:
            if not self.widget.winfo_exists() or not self.widget.winfo_viewable():
                return
        except tk.TclError:
            return

        text = self.get_text()
        if not text:
            return

        if QuickHint._active_hint is not None and QuickHint._active_hint is not self:
            QuickHint._active_hint.hide()

        try:
            tip = tk.Toplevel(self.widget)
            tip.withdraw()
            tip.wm_overrideredirect(True)
            try:
                tip.wm_attributes("-topmost", True)
            except tk.TclError:
                pass

            border = tk.Frame(tip, bg="#38BDF8", bd=0, padx=1, pady=1)
            border.pack(fill="both", expand=True)

            body = tk.Frame(border, bg="#0F172A", bd=0, padx=10, pady=7)
            body.pack(fill="both", expand=True)

            lbl = tk.Label(
                body,
                text=text,
                bg="#0F172A",
                fg="#E2E8F0",
                justify="left",
                wraplength=self.wraplength,
                font=("Segoe UI", 9),
            )
            lbl.pack()

            tip.update_idletasks()
            tip_w = tip.winfo_reqwidth()
            tip_h = tip.winfo_reqheight()
            screen_w = self.widget.winfo_screenwidth()
            screen_h = self.widget.winfo_screenheight()

            wx = self.widget.winfo_rootx()
            wy = self.widget.winfo_rooty()
            wh = self.widget.winfo_height()

            x = wx + 8
            y = wy + wh + 6

            if x + tip_w > screen_w - 10:
                x = max(10, screen_w - tip_w - 10)
            if y + tip_h > screen_h - 14:
                y = max(10, wy - tip_h - 6)

            tip.wm_geometry(f"+{x}+{y}")
            tip.deiconify()
            self._tip_window = tip
            QuickHint._active_hint = self
        except tk.TclError:
            self.hide()

    def hide(self) -> None:
        """Oculta el tooltip y cancela temporizadores pendientes."""
        self._cancel_timers()
        if self._tip_window is not None:
            try:
                self._tip_window.destroy()
            except tk.TclError:
                pass
            self._tip_window = None
        if QuickHint._active_hint is self:
            QuickHint._active_hint = None


def attach_hint(
    widget: tk.Misc,
    translator: Translator,
    topic: str | Callable[[], str],
    *,
    kwargs_provider: KwargsProvider | None = None,
    delay_ms: int = 380,
    wraplength: int = 340,
) -> QuickHint:
    """Asocia una ayuda rápida localizada a un widget resolviendo el idioma al mostrarse."""

    def _resolve() -> str:
        resolved_topic = topic() if callable(topic) else topic
        kwargs = kwargs_provider() if kwargs_provider is not None else {}
        return translator.get_hint(resolved_topic, **kwargs)

    return QuickHint(widget, _resolve, delay_ms=delay_ms, wraplength=wraplength)


def _is_section_heading(line: str) -> bool:
    stripped = line.strip()
    if not stripped or len(stripped) > 68:
        return False
    if stripped.startswith(("•", "-", "1.", "2.", "3.", "4.", "5.")):
        return False
    if stripped.endswith("."):
        return False
    return True


class HelpDialog(ctk.CTkToplevel):
    """Ventana modal desplazable que muestra la ayuda extensa localizada de una entrada."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        translator: Translator,
        topic: str,
        kwargs_provider: KwargsProvider | None = None,
    ) -> None:
        super().__init__(parent)
        self.translator = translator
        self.topic = topic
        kwargs = kwargs_provider() if kwargs_provider is not None else {}

        self.help_title, self.help_body = translator.get_help(topic, **kwargs)
        self.help_summary = translator.get_hint(topic, **kwargs)
        if self.help_summary == f"hint.{topic}":
            self.help_summary = ""

        self.title(translator.t("dialog.help.window_title", title=self.help_title))
        width, height = 600, 470
        self.geometry(f"{width}x{height}")
        self.minsize(480, 340)
        apply_window_icon(self)

        toplevel = parent.winfo_toplevel()
        self.transient(toplevel)
        self.grab_set()

        self.configure(fg_color="#0B1220")
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # Cabecera con insignia "?" y título localizado
        header = ctk.CTkFrame(self, fg_color="#0F172A", corner_radius=10)
        header.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
        header.grid_columnconfigure(1, weight=1)

        badge = ctk.CTkLabel(
            header,
            text="?",
            width=30,
            height=30,
            corner_radius=15,
            fg_color="#1F6AA5",
            text_color="#F8FAFC",
            font=ctk.CTkFont(size=15, weight="bold"),
        )
        badge.grid(row=0, column=0, padx=(12, 10), pady=10, sticky="w")

        self.title_label = ctk.CTkLabel(
            header,
            text=self.help_title,
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color="#F8FAFC",
            anchor="w",
            justify="left",
            wraplength=500,
        )
        self.title_label.grid(row=0, column=1, padx=(0, 12), pady=10, sticky="ew")

        # Bloque de resumen rápido (reutiliza `hint.<tema>` para coherencia)
        if self.help_summary:
            summary_box = ctk.CTkFrame(self, fg_color="#111C33", corner_radius=8)
            summary_box.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 8))
            summary_box.grid_columnconfigure(0, weight=1)

            ctk.CTkLabel(
                summary_box,
                text=translator.t("dialog.help.summary_label"),
                font=ctk.CTkFont(size=11, weight="bold"),
                text_color="#38BDF8",
                anchor="w",
            ).grid(row=0, column=0, sticky="ew", padx=12, pady=(8, 2))

            self.summary_label = ctk.CTkLabel(
                summary_box,
                text=self.help_summary,
                font=ctk.CTkFont(size=12),
                text_color="#CBD5E1",
                anchor="w",
                justify="left",
                wraplength=530,
            )
            self.summary_label.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 8))

        # Cuerpo desplazable para textos extensos en cualquier idioma
        self.scroll = ctk.CTkScrollableFrame(self, fg_color="#0F172A", corner_radius=10)
        self.scroll.grid(row=2, column=0, sticky="nsew", padx=16, pady=(0, 10))
        self.scroll.grid_columnconfigure(0, weight=1)

        self._render_body_sections()

        # Botón de cierre
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=3, column=0, sticky="e", padx=16, pady=(0, 14))

        self.close_btn = ctk.CTkButton(
            footer,
            text=translator.t("btn.close"),
            width=120,
            height=30,
            command=self.destroy,
        )
        self.close_btn.pack(side="right")

        self.bind("<Escape>", lambda _e: self.destroy())
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self._center_over(toplevel, width, height)

    def _render_body_sections(self) -> None:
        blocks = [b.strip() for b in self.help_body.split("\n\n") if b.strip()]
        row_idx = 0
        for idx, block in enumerate(blocks):
            lines = block.splitlines()
            top_pad = (6, 2) if idx == 0 else (10, 2)
            if len(lines) >= 2 and _is_section_heading(lines[0]):
                heading = lines[0].strip()
                content = "\n".join(lines[1:]).strip()
                ctk.CTkLabel(
                    self.scroll,
                    text=heading,
                    font=ctk.CTkFont(size=13, weight="bold"),
                    text_color="#7DD3FC",
                    anchor="w",
                    justify="left",
                    wraplength=520,
                ).grid(row=row_idx, column=0, sticky="ew", padx=12, pady=top_pad)
                row_idx += 1

                ctk.CTkLabel(
                    self.scroll,
                    text=content,
                    font=ctk.CTkFont(size=12),
                    text_color="#E2E8F0",
                    anchor="w",
                    justify="left",
                    wraplength=520,
                ).grid(row=row_idx, column=0, sticky="ew", padx=12, pady=(0, 4))
                row_idx += 1
            else:
                ctk.CTkLabel(
                    self.scroll,
                    text=block,
                    font=ctk.CTkFont(size=12),
                    text_color="#E2E8F0",
                    anchor="w",
                    justify="left",
                    wraplength=520,
                ).grid(row=row_idx, column=0, sticky="ew", padx=12, pady=(6, 4))
                row_idx += 1

    def _center_over(self, parent: tk.Misc, width: int, height: int) -> None:
        try:
            self.update_idletasks()
            px = parent.winfo_rootx()
            py = parent.winfo_rooty()
            pw = parent.winfo_width()
            ph = parent.winfo_height()
            if pw > 100 and ph > 100:
                x = px + max(0, (pw - width) // 2)
                y = py + max(0, (ph - height) // 2)
                screen_w = self.winfo_screenwidth()
                screen_h = self.winfo_screenheight()
                x = max(12, min(x, screen_w - width - 12))
                y = max(12, min(y, screen_h - height - 40))
                self.geometry(f"{width}x{height}+{x}+{y}")
        except tk.TclError:
            pass


class HelpButton(ctk.CTkButton):
    """Botón compacto `?` que abre la ayuda extensa localizada y muestra un hint al pasar el ratón."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        *,
        translator: Translator,
        topic: str,
        kwargs_provider: KwargsProvider | None = None,
        size: int = 22,
    ) -> None:
        self.translator = translator
        self.topic = topic
        self.kwargs_provider = kwargs_provider
        self._open_dialog: HelpDialog | None = None

        super().__init__(
            master,
            text="?",
            width=size,
            height=size,
            corner_radius=size // 2,
            fg_color="#1E293B",
            hover_color="#1F6AA5",
            border_width=1,
            border_color="#334155",
            text_color="#38BDF8",
            font=ctk.CTkFont(size=max(10, size - 10), weight="bold"),
            command=self.open_help,
        )

        self.quick_hint = QuickHint(
            self,
            self._build_hover_hint,
            delay_ms=320,
            wraplength=320,
        )

    def _build_hover_hint(self) -> str:
        kwargs = self.kwargs_provider() if self.kwargs_provider is not None else {}
        title = self.translator.get_help_title(self.topic, **kwargs)
        return self.translator.t("help.button_hint", title=title)

    def open_help(self) -> HelpDialog:
        """Abre (o enfoca si ya está abierta) la ventana modal de ayuda extensa."""
        self.quick_hint.hide()
        if self._open_dialog is not None:
            try:
                if self._open_dialog.winfo_exists():
                    self._open_dialog.lift()
                    self._open_dialog.focus_force()
                    return self._open_dialog
            except tk.TclError:
                self._open_dialog = None

        dlg = HelpDialog(
            self.winfo_toplevel(),
            translator=self.translator,
            topic=self.topic,
            kwargs_provider=self.kwargs_provider,
        )
        self._open_dialog = dlg
        return dlg
