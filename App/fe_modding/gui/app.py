"""Main application window: the launcher (create or open a project), then the
project workspace (``shell.py``).

The workspace has no permanent sidebar. A top bar leads to six sections -
Home, Chapters, Characters, Game Data, Assets, Disc & Patch - and Ctrl+K
searches all of them. A chapter page gathers the chapter's map, deployment, dialogue and
script; a character page gathers the character's record, portrait, models and
every place they appear (``project_index.py`` joins the formats for that).
Every editor is an embedded ``EditorPanel`` created on first use and kept for
the whole session, so moving around never loses work.
"""

from __future__ import annotations

import tkinter as tk
import sys
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .. import __version__, config
from ..exceptions import ProjectError
from ..project import ModProject
from . import theme
from .changelog import ChangeLog
from .new_project_dialog import NewProjectDialog
from .patch_dialog import ApplyPatchDialog
from .settings_dialog import SettingsDialog
from .pages import ASSET_TOOLS, PAGE_FACTORIES, tool_applies
from .shell import NAV, Shell
from .widgets import Card, CardGrid, ScrollFrame, disable_wheel_value_changes


APP_NAME = "Tellius Modding"
REPOSITORY_URL = "https://github.com/klg-tellius/TelliusModding"


def window_title(project_name: str | None = None) -> str:
    """The main window's title: the app name and version (``fe_modding.__version__``),
    after the open project's name when there is one."""
    title = f"{APP_NAME} {__version__}"
    return f"{project_name} - {title}" if project_name else title


def about_text() -> str:
    return (f"{APP_NAME}\nVersion {__version__}\n\n"
            "Modding toolkit for Fire Emblem: Path of Radiance and Radiant Dawn.\n\n"
            "Code released under the MIT License; the wiki under CC BY-SA 4.0.\n"
            f"{REPOSITORY_URL}")


class MainWindow(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(window_title())
        self.geometry("1360x860")
        self.state("zoomed")
        self.minsize(960, 600)
        theme.setup(self)
        disable_wheel_value_changes(self)

        self._project: ModProject | None = None
        self._shell: Shell | None = None
        self._container = ttk.Frame(self, style="Page.TFrame")
        self._container.pack(fill="both", expand=True)

        self._build_menu()
        for key in ("<Control-k>", "<Control-K>"):
            self.bind(key, lambda e: self._shell.on_search_key(e) if self._shell else None)
        for key in ("<Control-s>", "<Control-S>"):
            self.bind(key, lambda e: self._save_all())
        self.bind("<F5>", lambda e: self._shell and self._shell.open_play_chapter())
        self.bind("<Control-F5>", lambda e: self._shell and self._shell.play())
        self.bind("<Alt-Left>", lambda e: self._shell and self._shell.back())
        self.bind("<Alt-Right>", lambda e: self._shell and self._shell.forward())
        # The mouse's side buttons: Tk 8.6 on Windows reports them as buttons 4 and 5 (the
        # scroll wheel on X11, so not bound there), Tk 8.7 and later as 8 and 9 everywhere.
        side_buttons = (("<Button-8>", "<Button-9>"),)
        if sys.platform == "win32":
            side_buttons += (("<Button-4>", "<Button-5>"),)
        for back, forward in side_buttons:
            try:
                self.bind_all(back, lambda e: self._mouse_history(e, "back"), add="+")
                self.bind_all(forward, lambda e: self._mouse_history(e, "forward"), add="+")
            except tk.TclError:  # Tk 8.6 has no button 8 or 9
                pass
        self.protocol("WM_DELETE_WINDOW", self._on_app_close)
        self._show_launcher()
        from ..tools import find_wit
        if getattr(sys, "frozen", False) and find_wit() is None and "--self-test" not in sys.argv:
            self.after(200, self._setup_tools)

    # -- menu -----------------------------------------------------------
    def _build_menu(self) -> None:
        menubar = tk.Menu(self)

        file_menu = tk.Menu(menubar, tearoff=False)
        file_menu.add_command(label="New Project...", command=self._new_project)
        file_menu.add_command(label="Open Project...", command=self._open_project)
        file_menu.add_separator()
        file_menu.add_command(label="Save all", accelerator="Ctrl+S", command=self._save_all)
        file_menu.add_command(label="Reload project", command=self._reload_project)
        file_menu.add_separator()
        file_menu.add_command(label="Close Project", command=self._close_project)
        file_menu.add_separator()
        file_menu.add_command(label="Apply patch to a disc...", command=lambda: ApplyPatchDialog(self))
        file_menu.add_command(label="Export content pack...", command=self._export_content)
        file_menu.add_command(label="Install content pack...", command=self._install_content)
        file_menu.add_command(label="Installed content packs...", command=self._installed_content)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self._on_app_close)
        menubar.add_cascade(label="File", menu=file_menu)

        go_menu = tk.Menu(menubar, tearoff=False)
        for key, label in NAV:
            go_menu.add_command(label=label, command=lambda k=key: self._go((k,)))
        go_menu.add_separator()
        go_menu.add_command(label="Search...", accelerator="Ctrl+K",
                            command=lambda: self._shell and self._shell.open_search())
        go_menu.add_command(label="Back", accelerator="Alt+Left", command=lambda: self._shell and self._shell.back())
        go_menu.add_command(label="Forward", accelerator="Alt+Right",
                            command=lambda: self._shell and self._shell.forward())
        menubar.add_cascade(label="Go", menu=go_menu)

        play_menu = tk.Menu(menubar, tearoff=False)
        play_menu.add_command(label="Play chapter in Dolphin...", accelerator="F5",
                              command=lambda: self._shell and self._shell.open_play_chapter())
        play_menu.add_command(label="Build and play disc in Dolphin", accelerator="Ctrl+F5",
                              command=lambda: self._shell and self._shell.play())
        menubar.add_cascade(label="Play", menu=play_menu)

        view_menu = tk.Menu(menubar, tearoff=False)
        view_menu.add_command(label="Changes this session", command=lambda: self._shell and self._shell.toggle_activity())
        menubar.add_cascade(label="View", menu=view_menu)

        settings_menu = tk.Menu(menubar, tearoff=False)
        settings_menu.add_command(label="Preferences...", command=lambda: SettingsDialog(self))
        settings_menu.add_command(label="Disc and media tools...", command=self._setup_tools)
        menubar.add_cascade(label="Settings", menu=settings_menu)

        help_menu = tk.Menu(menubar, tearoff=False)
        help_menu.add_command(label=f"About {APP_NAME}...", command=self._show_about)
        menubar.add_cascade(label="Help", menu=help_menu)

        self.config(menu=menubar)

    def _show_about(self) -> None:
        messagebox.showinfo(f"About {APP_NAME}", about_text(), parent=self)

    def _setup_tools(self):
        from .tool_setup import ToolSetupDialog
        ToolSetupDialog(self)

    def _go(self, route) -> None:
        if self._shell is not None:
            self._shell.navigate(route)

    # -- launcher screen --------------------------------------------------
    def _show_launcher(self) -> None:
        self._project = None
        self._clear_container()

        scroll = ScrollFrame(self._container, padding=(0, 0))
        scroll.pack(fill="both", expand=True)
        column = ttk.Frame(scroll.body, style="Page.TFrame", padding=(48, 56, 48, 32))
        column.pack(anchor="n")

        ttk.Label(column, text="◆  Tellius Modding", style="Title.TLabel").pack(anchor="w")
        ttk.Label(column, text="Modding toolkit for Fire Emblem: Path of Radiance and Radiant Dawn.",
                  style="Muted.TLabel").pack(anchor="w", pady=(4, 0))
        ttk.Label(column, text=f"Version {__version__}", style="Muted.TLabel").pack(anchor="w", pady=(2, 24))

        buttons = ttk.Frame(column, style="Page.TFrame")
        buttons.pack(anchor="w", pady=(0, 32))
        ttk.Button(buttons, text="New project…", style="Accent.TButton", command=self._new_project).pack(side="left")
        ttk.Button(buttons, text="Open project folder…", command=self._open_project).pack(side="left", padx=(8, 0))

        ttk.Label(column, text="Recent projects", style="Subtitle.TLabel").pack(anchor="w", pady=(0, 10))
        recent = config.load_recent_projects()
        if not recent:
            ttk.Label(column, text="No recent projects.", style="Muted.TLabel").pack(anchor="w")
            return
        grid = CardGrid(column, card_width=620, gap=8)
        grid.pack(fill="x")
        for path in recent:
            exists = path.is_dir()
            grid.add(path, Card(grid, title=path.name, subtitle=str(path),
                                caption="" if exists else "Folder not found", width=620,
                                on_click=(lambda p=path: self._load_project(p)) if exists else None))
        grid.done()

    # -- actions ----------------------------------------------------------
    def _new_project(self) -> None:
        if not self._confirm_leave_project():
            return
        dialog = NewProjectDialog(self)
        self.wait_window(dialog)
        if dialog.result is not None:
            self._activate_project(dialog.result)

    def _open_project(self) -> None:
        chosen = filedialog.askdirectory(title="Open Project Folder", parent=self)
        if chosen:
            self._load_project(Path(chosen))

    def _save_all(self) -> None:
        if self._shell is None:
            return
        names = self._shell.unsaved(flush=True)
        if not names:
            self._shell.set_status("Nothing to save")
            return
        failed = self._shell.save_all()
        saved = [name for name in names if name not in failed]
        if failed:
            self._shell.set_status("Could not save " + ", ".join(failed))
        else:
            self._shell.set_status("Saved " + ", ".join(saved))

    def _export_content(self) -> None:
        if self._project is None:
            messagebox.showinfo("No project", "Open a project to export content from.", parent=self)
            return
        from .content_dialog import ExportContentDialog
        ExportContentDialog(self, self._project)

    def _install_content(self) -> None:
        if self._project is None or self._shell is None:
            messagebox.showinfo("No project", "Open the project to install the pack into.", parent=self)
            return
        if not self._shell.confirm_unsaved(" and installing a pack writes the project's files",
                                           "install anyway (the changes are lost)."):
            return
        from .content_dialog import InstallContentDialog
        InstallContentDialog(self, self._project, self._reload_after_content)

    def _installed_content(self) -> None:
        if self._project is None or self._shell is None:
            messagebox.showinfo("No project", "Open the project first.", parent=self)
            return
        if not self._shell.confirm_unsaved(" and removing a pack writes the project's files",
                                           "continue anyway (the changes are lost)."):
            return
        from .content_dialog import InstalledPacksDialog
        InstalledPacksDialog(self, self._project, self._reload_after_content)

    def _reload_after_content(self) -> None:
        """Read the project back after a content pack changed its files, and return to the same page."""
        route = self._shell.route if self._shell is not None else None
        self._activate_project(ModProject.load(self._project.directory))
        if self._shell is not None and route is not None and route != ("home",):
            self._shell.navigate(route)

    def _reload_project(self) -> None:
        """Read the project back from disk (after editing its files outside the app) and
        return to the page that was open."""
        if self._shell is None or self._project is None:
            return
        if not self._shell.confirm_unsaved(" and reloading reads the files back from disk",
                                           "reload anyway (the changes are lost)."):
            return
        route = self._shell.route
        try:
            project = ModProject.load(self._project.directory)
        except ProjectError as exc:
            messagebox.showerror("Could not reload project", str(exc), parent=self)
            return
        self._activate_project(project)
        if self._shell is not None and route is not None and route != ("home",):
            self._shell.navigate(route)

    def _mouse_history(self, event, direction: str) -> None:
        """Back/forward from the mouse's side buttons, for clicks in the main window only
        (an editor window or dialog has no page history)."""
        if self._shell is None or getattr(event.widget, "winfo_toplevel", None) is None:
            return
        try:
            if event.widget.winfo_toplevel() is not self:
                return
        except (tk.TclError, KeyError):
            return
        getattr(self._shell, direction)()

    def _load_project(self, directory: Path) -> None:
        if not self._confirm_leave_project():
            return
        try:
            project = ModProject.load(directory)
        except ProjectError as exc:
            messagebox.showerror("Could not open project", str(exc), parent=self)
            return
        self._activate_project(project)

    def _activate_project(self, project: ModProject) -> None:
        from .extended_recovery import resolve_recovery
        if not resolve_recovery(self, project):
            return
        self._teardown()
        self._project = project
        config.add_recent_project(project.directory)
        self._clear_container()
        changelog = ChangeLog()
        try:  # projects made before discs edited by other tools (Paragon) were read right
            adopted = project.adopt_system_archive() if project.has_extracted_files else []
        except (OSError, ProjectError):
            adopted = []
        for name in adopted:
            changelog.append(name, "Taken from system.cmp, the copy the game reads (the disc's loose file was older)")
        self._shell = Shell(self._container, project, changelog, PAGE_FACTORIES,
                            on_close_project=self._close_project,
                            asset_tools=tuple((key, label) for key, label, *_rest in ASSET_TOOLS
                                              if tool_applies(project, key)))
        self._shell.pack(fill="both", expand=True)
        self._shell.navigate(("home",))
        self.title(window_title(project.name))

    def _confirm_leave_project(self) -> bool:
        """Before closing a project with unsaved edits, offer to save them all."""
        if self._shell is None:
            return True
        return self._shell.confirm_unsaved("", "close without saving (the changes are lost).")

    def _close_project(self) -> None:
        if not self._confirm_leave_project():
            return
        self._teardown()
        self.title(window_title())
        self._show_launcher()

    def _on_app_close(self) -> None:
        if not self._confirm_leave_project():
            return
        self._teardown()
        self.destroy()

    def _teardown(self) -> None:
        if self._shell is not None:
            self._shell.cleanup()
            self._shell = None

    # -- helpers ----------------------------------------------------------
    def _clear_container(self) -> None:
        for child in self._container.winfo_children():
            child.destroy()


def main() -> None:
    app = MainWindow()
    app.mainloop()


if __name__ == "__main__":
    main()
