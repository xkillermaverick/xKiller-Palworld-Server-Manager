"""Backups to go back to, and the worlds on this server."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog

from ...core import addons, backup, saves, text
from ..forms import Form
from ..widgets import Ask, Card, Page, Picked, Section, Table, button, label

if TYPE_CHECKING:
    from ..window import Window


class Backups(Page):
    def __init__(self, window: Window) -> None:
        super().__init__("Backups and worlds")
        self.window_, self.engine, self.bridge = window, window.engine, window.bridge
        engine = self.engine
        self.make = button("Back up now", lambda: self.bridge.attempt(engine.back_up), "primary")
        self.top.addWidget(self.make)

        kept = Section("Backups")
        self.total = label("", "soft")
        kept.add(self.total)
        self.table = Table(
            [
                ("Made", lambda b: text.when(b.made_at), lambda b: b.made_at),
                ("Why", lambda b: b.label, lambda b: b.label),
                ("Size", lambda b: text.size(b.size), lambda b: b.size),
            ],
            "No backups yet. Make one now, or turn on scheduled backups under Automation.",
            icon="archive",
            height=360,
            name="Backups",
        )
        kept.add(self.table)
        self.back = button("Restore", self._restore, "primary")
        kept.outer.addSpacing(6)
        kept.add(
            Picked(
                self.table,
                "Choose a backup to restore, check or delete it.",
                self.back,
                button("Check", self._check),
                button("Delete", self._delete, "danger"),
                always=[button("Open folder", lambda: self._open(engine.backup_folder))],
            )
        )
        self.add(kept)

        places = Form(self.bridge, "Where backups go")
        places.folder(
            "Folder",
            "Moving to another folder leaves the old backups where they are.",
            str(engine.backup_folder),
            self._move,
        )
        options = engine.settings.backup
        self.second = places.folder(
            "Second copy",
            "Every backup is also copied here, so one broken disk cannot take both.",
            options.copy_to,
            self._copy_to,
        )
        self.second.setPlaceholderText("Not used")
        self.forget = button("Stop making a second copy", lambda: self._copy_to(""))
        places.add_row(self.forget, 1)
        self.add(places)

        worlds = Section("Worlds", "The world in use is backed up before another one is loaded.")
        self.worlds = Table(
            [
                ("World", lambda w: f"{w.id[:8]} (in use)" if w.active else w.id[:8], lambda w: w.id),
                ("Players", lambda w: w.players, lambda w: w.players),
                ("Size", lambda w: text.size(w.size), lambda w: w.size),
                ("Last saved", lambda w: text.when(w.saved_at), lambda w: w.saved_at),
            ],
            "No worlds yet. The server makes one the first time it runs.",
            icon="globe",
            height=240,
            name="Worlds",
        )
        worlds.add(self.worlds)
        self.load = button("Use this world", self._load)
        worlds.outer.addSpacing(6)
        worlds.add(
            Picked(
                self.worlds,
                "Choose a world to use it or open its folder.",
                self.load,
                button("Open its folder", lambda: self._open(self.worlds.current.folder)),
                always=[button("Add a world", self._add)],
            )
        )
        self.worlds.picked.connect(self._picked)
        self.add(worlds)

        edit = Card(
            "Edit a saved world",
            "PalworldSaveTools can change players, Pals, guilds and bases. The app stops the server, makes a backup, "
            "and keeps the server off until you close the editor.",
        )
        self.where = label("", "soft")
        edit.add(self.where)
        self.edit = button("", self._edit)
        edit.add_row(self.edit, 1)
        self.add(edit)
        self.finish()
        self._listing = False
        self._seen: object = None

    # Showing

    def refresh(self) -> None:
        engine = self.engine
        now = self.window_.latest
        idle = now.task is None
        self.make.setEnabled(idle and engine.layout is not None)
        ready = bool(engine.addons.version(addons.SAVE_TOOLS, engine.layout))
        self.edit.setText(
            "Stop the server and edit" if now.running else "Open the editor" if ready else "Install PalworldSaveTools"
        )
        if now.running and not ready:
            self.edit.setText("Install PalworldSaveTools")
        self.edit.setEnabled(idle and engine.layout is not None)
        self.forget.parentWidget().setVisible(bool(engine.settings.backup.copy_to))
        self._picked()
        state = (engine.backup_folder, engine.layout, idle, tuple(engine.history.recent(1)))
        if state != self._seen and not self._listing:
            self._seen, self._listing = state, True
            layout = engine.layout
            self.bridge.run(
                lambda: (backup.list_backups(engine.backup_folder), saves.list_worlds(layout) if layout else []), self._fill
            )

    def _fill(self, found: tuple[list, list]) -> None:
        self._listing = False
        made, worlds = found
        self.table.fill(made)
        self.worlds.fill(worlds)
        self.total.setText(
            f"{text.count(len(made), 'backup')}, {text.size(sum(item.size for item in made))} in total" if made else ""
        )
        self.total.setVisible(bool(made))
        active = next((world for world in worlds if world.active), None)
        self.where.setText(f"When the editor asks for a file, choose {active.folder / 'Level.sav'}" if active else "")
        self.where.setVisible(active is not None)

    def _picked(self) -> None:
        idle = self.window_.latest.task is None
        self.back.setEnabled(idle)
        world = self.worlds.current
        self.load.setEnabled(world is not None and not world.active and idle)

    def _open(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    # Doing

    def _restore(self) -> None:
        item = self.table.current
        running = "The server restarts, and everyone is disconnected. " if self.window_.latest.running else ""
        if Ask.sure(
            self.window_,
            f"Go back to {text.when(item.made_at)}?",
            f"{running}Your world as it is now is backed up first, so you can undo this.",
            "Restore",
        ):
            self.bridge.attempt(lambda: self.engine.restore(item))

    def _check(self) -> None:
        item = self.table.current

        def show(problem: str) -> None:
            self.window_.say(
                problem or f"The backup from {text.when(item.made_at)} is complete.", "bad" if problem else "good"
            )

        self.bridge.run(lambda: backup.check(item.path), show)

    def _delete(self) -> None:
        item = self.table.current
        if Ask.sure(
            self.window_,
            f"Delete the backup from {text.when(item.made_at)}?",
            "This cannot be undone.",
            "Delete",
            danger=True,
        ):
            self.bridge.run(item.path.unlink, lambda _: self._again())

    def _again(self) -> None:
        self._seen = None
        self.refresh()

    def _move(self, folder: str) -> None:
        self.engine.settings.backup.folder = folder
        self.bridge.save_soon()
        self._again()

    def _copy_to(self, folder: str) -> None:
        self.engine.settings.backup.copy_to = folder
        self.second.setText(folder)
        self.bridge.save_soon()
        self.refresh()

    def _load(self) -> None:
        world = self.worlds.current
        running = "The server restarts, and everyone is disconnected. " if self.window_.latest.running else ""
        if Ask.sure(self.window_, "Use this world?", f"{running}The world in use now is kept.", "Use this world"):
            self.bridge.attempt(lambda: self.engine.switch_world(world.id))

    def _add(self) -> None:
        path = QFileDialog.getExistingDirectory(self.window_, "Choose the world folder with Level.sav in it")
        if path and Ask.sure(
            self.window_,
            "Add this world and use it?",
            "It is copied, so the original is not touched. Someone who hosted it in co-op starts as a new character, "
            "because the game saves the host differently. PalworldSaveTools can move their character.",
            "Add world",
        ):
            self.bridge.attempt(lambda: self.engine.import_world(Path(path)))

    def _edit(self) -> None:
        engine = self.engine
        if not engine.addons.version(addons.SAVE_TOOLS, engine.layout):
            self.window_.open("mods")
            return
        if self.window_.latest.running and not Ask.sure(
            self.window_, "Stop the server to edit its world?", "Players get a 1 minute warning.", "Stop and edit"
        ):
            return
        self.bridge.attempt(lambda: engine.edit_world(60 if self.window_.latest.running else 0))


create = Backups
