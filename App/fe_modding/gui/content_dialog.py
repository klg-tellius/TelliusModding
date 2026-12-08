"""Share content between projects: export a content pack (``.tcontent``) from chosen items, or install one.

See ``fe_modding/content``: the exporter follows the items' references and keeps what differs from vanilla; the
installer previews every operation, lets the user settle conflicts (skip, overwrite, rename) and writes everything in
one transaction. :class:`InstalledPacksDialog` lists the installed packs and removes one; installing a pack
whose other version is installed updates it."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable, Optional

from ..content import export as E
from ..content import install as I
from ..content import ops as O
from ..content import remove as R
from ..content.pack import EXTENSION, Pack, PackError, read_pack, write_pack
from ..formats import fe8data
from ..games import Game


def _text_box(parent, height=14) -> tk.Text:
    frame = ttk.Frame(parent)
    frame.pack(fill="both", expand=True, pady=(8, 0))
    text = tk.Text(frame, height=height, width=90, wrap="none")
    bar = ttk.Scrollbar(frame, command=text.yview)
    text.configure(yscrollcommand=bar.set, state="disabled")
    text.pack(side="left", fill="both", expand=True)
    bar.pack(side="right", fill="y")
    return text


def _show(text: tk.Text, content: str) -> None:
    text.configure(state="normal")
    text.delete("1.0", "end")
    text.insert("1.0", content)
    text.configure(state="disabled")


class ExportContentDialog(tk.Toplevel):
    """Pick items, preview what the pack would hold, save it."""

    def __init__(self, parent: tk.Misc, project):
        super().__init__(parent)
        self.title("Export content pack")
        self.transient(parent.winfo_toplevel())
        self.project = project
        self._result: Optional[E.ExportResult] = None
        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Export content pack", style="Subtitle.TLabel").pack(anchor="w")
        ttk.Label(body, text="Pick items; their names, icons, effects and effect files come with them. Only what "
                             "differs from the original game goes in the pack.", style="Muted.TLabel",
                  wraplength=640, justify="left").pack(anchor="w", pady=(2, 10))

        fields = ttk.Frame(body)
        fields.pack(fill="x")
        self._id, self._title, self._version = tk.StringVar(), tk.StringVar(), tk.StringVar(value="1.0")
        for row, (label, var) in enumerate((("Pack id", self._id), ("Title", self._title),
                                             ("Version", self._version))):
            ttk.Label(fields, text=label).grid(row=row, column=0, sticky="w", padx=(0, 8), pady=2)
            ttk.Entry(fields, textvariable=var, width=40).grid(row=row, column=1, sticky="w", pady=2)

        self._changed_only = tk.BooleanVar(value=True)
        ttk.Checkbutton(body, text="Only items that differ from the original game", variable=self._changed_only,
                        command=self._fill).pack(anchor="w", pady=(10, 2))
        lists = ttk.Frame(body)
        lists.pack(fill="both", expand=True)
        self._items = tk.Listbox(lists, selectmode="extended", height=12, width=40, exportselection=False)
        bar = ttk.Scrollbar(lists, command=self._items.yview)
        self._items.configure(yscrollcommand=bar.set)
        self._items.pack(side="left", fill="both", expand=True)
        bar.pack(side="left", fill="y")
        self._preview = _text_box(body)

        footer = ttk.Frame(body)
        footer.pack(fill="x", pady=(10, 0))
        ttk.Button(footer, text="Close", command=self.destroy).pack(side="right")
        self._save = ttk.Button(footer, text="Save pack...", style="Accent.TButton", command=self._save_pack,
                                state="disabled")
        self._save.pack(side="right", padx=(0, 8))
        ttk.Button(footer, text="Preview", command=self._run_preview).pack(side="right", padx=(0, 8))
        self._fill()
        self.bind("<Escape>", lambda e: self.destroy())

    def _item_values(self) -> tuple[dict, dict]:
        """Every item of the project and of the disc, as comparable values."""
        files = self.project.files
        rel = O.logical_rel_of(self.project, "game_data")
        here, there = files.read_or_none(rel), files.vanilla(rel)
        if self.project.game is Game.RADIANT_DAWN:
            from ..content import ops_rd as RD
            from ..formats import fe10data, lz10

            def table(data):
                data = lz10.decompress(data)
                return {r.id: RD.record_values(data, "item", r.index) for r in fe10data.read_table(data, "item")
                        if r.id}
        else:
            def table(data):
                return {i.iid: E.item_fields(i) for i in fe8data.read_fe8data(data).items if i.iid}
        return table(here), (table(there) if there else {})

    def _fill(self) -> None:
        here, vanilla = self._item_values()
        self._iids = [iid for iid, values in here.items()
                      if not self._changed_only.get() or values != vanilla.get(iid)]
        self._items.delete(0, "end")
        for iid in self._iids:
            self._items.insert("end", iid + ("" if iid in vanilla else "   (new)"))

    def _roots(self) -> list[tuple[str, str]]:
        return [("item", self._iids[i]) for i in self._items.curselection()]

    def _run_preview(self) -> Optional[E.ExportResult]:
        self._result = None
        self._save.configure(state="disabled")
        if not self._roots():
            _show(self._preview, "Pick at least one item.")
            return None
        try:
            self._result = E.export(self.project, self._roots(), self._id.get().strip() or "my-content",
                                    title=self._title.get().strip(), version=self._version.get().strip() or "1.0")
        except (PackError, ValueError, OSError) as exc:
            _show(self._preview, f"Cannot export: {exc}")
            return None
        _show(self._preview, self._result.summary())
        self._save.configure(state="normal")
        return self._result

    def _save_pack(self) -> None:
        result = self._run_preview()
        if result is None:
            return
        path = filedialog.asksaveasfilename(parent=self, defaultextension=EXTENSION,
                                            initialfile=f"{result.pack.id}{EXTENSION}",
                                            filetypes=[("Content pack", f"*{EXTENSION}")])
        if not path:
            return
        try:
            write_pack(path, result.pack)
        except (PackError, OSError) as exc:
            messagebox.showerror("Could not save the pack", str(exc), parent=self)
            return
        messagebox.showinfo("Pack saved", f"Saved {Path(path).name}.", parent=self)


class InstallContentDialog(tk.Toplevel):
    """Open a pack, preview it against the project, settle conflicts, install."""

    def __init__(self, parent: tk.Misc, project, on_installed: Callable[[], None]):
        super().__init__(parent)
        self.title("Install content pack")
        self.transient(parent.winfo_toplevel())
        self.project = project
        self._on_installed = on_installed
        self._pack: Optional[Pack] = None
        self._plan: Optional[I.InstallPlan] = None
        self._resolutions: dict[str, str] = {}
        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Install content pack", style="Subtitle.TLabel").pack(anchor="w")
        row = ttk.Frame(body)
        row.pack(fill="x", pady=(10, 0))
        self._path = tk.StringVar()
        ttk.Entry(row, textvariable=self._path, width=70).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse...", command=self._browse).pack(side="left", padx=(8, 0))

        self._tree = ttk.Treeview(body, columns=("status", "what", "note"), show="headings", height=14)
        for column, title, width in (("status", "Status", 90), ("what", "Operation", 300), ("note", "Note", 360)):
            self._tree.heading(column, text=title)
            self._tree.column(column, width=width, anchor="w")
        self._tree.pack(fill="both", expand=True, pady=(10, 0))
        self._tree.bind("<Double-1>", self._resolve)
        self._problems = ttk.Label(body, text="", style="Caption.TLabel", wraplength=740, justify="left")
        self._problems.pack(anchor="w", pady=(6, 0))
        ttk.Label(body, text="Double-click a conflict to skip it, overwrite the project's version, or rename the "
                             "pack's.", style="Muted.TLabel").pack(anchor="w")
        footer = ttk.Frame(body)
        footer.pack(fill="x", pady=(10, 0))
        ttk.Button(footer, text="Close", command=self.destroy).pack(side="right")
        self._install = ttk.Button(footer, text="Install", style="Accent.TButton", command=self._run,
                                   state="disabled")
        self._install.pack(side="right", padx=(0, 8))
        self.bind("<Escape>", lambda e: self.destroy())

    def _browse(self) -> None:
        path = filedialog.askopenfilename(parent=self, filetypes=[("Content pack", f"*{EXTENSION}")])
        if not path:
            return
        self._path.set(path)
        try:
            self._pack = read_pack(path)
        except (PackError, OSError) as exc:
            messagebox.showerror("Not a content pack", str(exc), parent=self)
            return
        self._resolutions = {}
        self._refresh()

    def _refresh(self) -> None:
        if self._pack is None:
            return
        installed = I.installed_packs(self.project).get(self._pack.id)
        self._updating = installed is not None and installed.get("version") != self._pack.version
        try:
            if self._updating:
                self._plan = R.prepare_update(self.project, self._pack, self._resolutions)
            else:
                self._plan = I.prepare(self.project, self._pack, self._resolutions)
        except (PackError, ValueError, OSError) as exc:
            messagebox.showerror("Cannot install", str(exc), parent=self)
            return
        self._tree.delete(*self._tree.get_children())
        for n, item in enumerate(self._plan.items):
            status = item.status + (f" ({item.resolution})" if item.resolution else "")
            note = item.message + (f" (renamed from {item.renamed_from})" if item.renamed_from else "")
            self._tree.insert("", "end", iid=str(n), values=(status, item.op.describe(), note))
        lines = [f"Updates {self._pack.id} {installed['version']} to {self._pack.version}: the old version is "
                 f"removed first."] if self._updating else []
        if self._updating:
            lines += [f"Old version: {k.kind} {k.target} stays ({k.message})" for k in self._plan.removal.kept]
        lines += [f"Allocated @{ref}: {a['kind'].replace('_', ' ')} {a['number']}"
                  for ref, a in self._plan.allocations.items()]
        lines += self._plan.problems
        lines += [f"Warning: {w}" for w in self._plan.warnings]
        self._problems.configure(text="\n".join(lines))
        self._install.configure(state="normal" if self._plan.ok else "disabled")

    def _resolve(self, _event) -> None:
        if self._plan is None or not self._tree.selection():
            return
        item = self._plan.items[int(self._tree.selection()[0])]
        if item.status != O.CONFLICT:
            return
        target = item.op.target
        choice = _ResolutionDialog(self, target, item.message).result
        if choice is None:
            return
        self._resolutions[item.renamed_from or target] = choice
        self._refresh()

    def _run(self) -> None:
        if self._plan is None or not self._plan.ok:
            return
        try:
            written = I.install(self.project, self._plan)
        except (PackError, ValueError, OSError) as exc:
            messagebox.showerror("Install failed", f"Nothing was changed.\n\n{exc}", parent=self)
            return
        messagebox.showinfo("Pack installed", f"{self._pack.title or self._pack.id} {self._pack.version} is installed "
                                              f"({len(written)} files written).", parent=self)
        self.destroy()
        self._on_installed()


class InstalledPacksDialog(tk.Toplevel):
    """The packs installed in the project; remove one (what was edited since stays, and is listed first)."""

    def __init__(self, parent: tk.Misc, project, on_changed: Callable[[], None]):
        super().__init__(parent)
        self.title("Installed content packs")
        self.transient(parent.winfo_toplevel())
        self.project = project
        self._on_changed = on_changed
        self._changed = False
        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Installed content packs", style="Subtitle.TLabel").pack(anchor="w")
        ttk.Label(body, text="Removing a pack puts back the files it changed. Where a file was edited since, only "
                             "the pack's own records are taken out; anything edited since stays.",
                  style="Muted.TLabel", wraplength=640, justify="left").pack(anchor="w", pady=(2, 10))
        self._tree = ttk.Treeview(body, columns=("id", "version", "title", "when"), show="headings", height=8)
        for column, title, width in (("id", "Pack", 160), ("version", "Version", 70), ("title", "Title", 240),
                                     ("when", "Installed", 170)):
            self._tree.heading(column, text=title)
            self._tree.column(column, width=width, anchor="w")
        self._tree.pack(fill="both", expand=True)
        self._report = _text_box(body, height=10)
        footer = ttk.Frame(body)
        footer.pack(fill="x", pady=(10, 0))
        ttk.Button(footer, text="Close", command=self._close).pack(side="right")
        ttk.Button(footer, text="Remove...", command=self._remove).pack(side="right", padx=(0, 8))
        self._fill()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<Escape>", lambda e: self._close())

    def _fill(self) -> None:
        self._tree.delete(*self._tree.get_children())
        for pack_id, record in I.installed_packs(self.project).items():
            self._tree.insert("", "end", iid=pack_id, values=(pack_id, record.get("version", ""),
                                                              record.get("title", ""), record.get("installed_at", "")))

    def _remove(self, *, confirm: Callable[[str], bool] = None) -> Optional[R.RemovalPlan]:
        if not self._tree.selection():
            return None
        pack_id = self._tree.selection()[0]
        try:
            plan = R.prepare_remove(self.project, pack_id)
        except (PackError, ValueError, OSError) as exc:
            _show(self._report, f"Cannot remove {pack_id}: {exc}")
            return None
        _show(self._report, plan.summary())
        if not plan.ok:
            return None
        question = f"Remove {pack_id}?"
        if plan.kept:
            question += (f"\n\n{len(plan.kept)} of its changes were edited since and stay in the project "
                         f"(listed in the window).")
        ask = confirm or (lambda text: messagebox.askyesno("Remove content pack", text, parent=self))
        if not ask(question):
            return None
        try:
            R.remove(self.project, plan)
        except (PackError, ValueError, OSError) as exc:
            messagebox.showerror("Remove failed", f"Nothing was changed.\n\n{exc}", parent=self)
            return None
        self._changed = True
        self._fill()
        return plan

    def _close(self) -> None:
        self.destroy()
        if self._changed:
            self._on_changed()


class _ResolutionDialog(tk.Toplevel):
    def __init__(self, parent, target: str, why: str):
        super().__init__(parent)
        self.title("Conflict")
        self.transient(parent)
        self.result: Optional[str] = None
        body = ttk.Frame(self, padding=14)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=f"{target}: {why}", wraplength=420).pack(anchor="w")
        self._choice = tk.StringVar(value="skip")
        for value, label in (("skip", "Keep the project's version"), ("overwrite", "Use the pack's version"),
                             ("rename", "Install the pack's under a new name:")):
            ttk.Radiobutton(body, text=label, value=value, variable=self._choice).pack(anchor="w", pady=1)
        self._new_name = tk.StringVar(value=f"{target}_2")
        ttk.Entry(body, textvariable=self._new_name, width=36).pack(anchor="w", padx=(20, 0))
        footer = ttk.Frame(body)
        footer.pack(fill="x", pady=(10, 0))
        ttk.Button(footer, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(footer, text="OK", style="Accent.TButton", command=self._ok).pack(side="right", padx=(0, 8))
        self.grab_set()
        self.wait_window()

    def _ok(self) -> None:
        choice = self._choice.get()
        if choice == "rename":
            name = self._new_name.get().strip()
            if not name:
                return
            choice = f"rename:{name}"
        self.result = choice
        self.destroy()
