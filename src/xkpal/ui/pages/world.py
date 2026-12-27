"""Every world setting, in plain words. Nothing changes until it is saved."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QVBoxLayout,
    QWidget,
)

from ...core import catalog, doctor, ini, presets, saves, text
from ...core.catalog import Setting, Type
from ...core.engine import PROBLEMS
from ..forms import Choice, Decimal, Number
from ..widgets import Ask, Banner, Group, Line, Nav, Page, SaveBar, Search, Switch, button, clear, label

if TYPE_CHECKING:
    from ..window import Window

STACKED = {"ServerDescription", "DenyTechnologyList", "BanListURL"}
TOP = 2_000_000_000


def show_value(setting: Setting, raw: str) -> str:
    value = catalog.to_python(setting, raw)
    if setting.type is Type.SECRET:
        return "set" if value else "empty"
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, list):
        return ", ".join(value) or "none"
    if setting.type is Type.CHOICE:
        return dict(setting.choices).get(str(value), str(value))
    if isinstance(value, float):
        return f"{value:g}"
    return f"{value:,}" if isinstance(value, int) else str(value) or "empty"


def make_control(setting: Setting, raw: str, changed: Callable[[Any], None]) -> QWidget:
    """The right control for one setting."""
    value = catalog.to_python(setting, raw)
    match setting.type:
        case Type.BOOL:
            switch = Switch(setting.label, bool(value))
            switch.toggled.connect(changed)
            return switch
        case Type.INT | Type.RATE:
            low = setting.minimum if setting.minimum is not None else -TOP if float(value) < 0 else 0
            high = setting.maximum if setting.maximum is not None else TOP
            item: Number | Decimal
            if setting.type is Type.INT:
                item = Number()
                item.setRange(int(min(low, value)), int(max(high, value)))
                item.setGroupSeparatorShown(setting.unit != "" or high > 9999)
            else:
                item = Decimal()
                item.setDecimals(4)
                item.setSingleStep(0.1)
                item.setRange(min(low, value), max(high, value))
            if setting.unit:
                item.setSuffix(f" {setting.unit}")
            item.setKeyboardTracking(False)
            item.setValue(value)
            item.setFixedWidth(168)
            item.valueChanged.connect(changed)
            return item
        case Type.CHOICE:
            box = Choice()
            for key, words in setting.choices:
                box.addItem(words, key)
            if box.findData(value) < 0:
                box.addItem(str(value), value)
            box.setCurrentIndex(box.findData(value))
            box.setMinimumWidth(200)
            box.currentIndexChanged.connect(lambda _: changed(box.currentData()))
            return box
        case Type.PLATFORMS:
            holder = QWidget()
            layout = QHBoxLayout(holder)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(14)
            names = [*catalog.PLATFORMS, *(name for name in value if name not in catalog.PLATFORMS)]
            boxes = []
            for name in names:
                tick = QCheckBox(name)
                tick.setChecked(name in value)
                tick.toggled.connect(lambda _: changed([box.text() for box in boxes if box.isChecked()]))
                boxes.append(tick)
                layout.addWidget(tick)
            layout.addStretch(1)
            return holder
    field = QLineEdit(", ".join(value) if isinstance(value, list) else str(value))
    field.setMaxLength(2000)
    if setting.type is Type.LIST:
        field.setPlaceholderText("Technology IDs, with commas between them")
        field.textEdited.connect(lambda words: changed([part.strip() for part in words.split(",") if part.strip()]))
        return field
    field.textEdited.connect(changed)
    if setting.key not in STACKED:
        field.setFixedWidth(300)
    if setting.type is not Type.SECRET:
        return field
    field.setEchoMode(QLineEdit.EchoMode.Password)
    field.setFixedWidth(220)
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    show = button("Show")
    show.setFixedWidth(72)

    def flip() -> None:
        hidden = field.echoMode() == QLineEdit.EchoMode.Password
        field.setEchoMode(QLineEdit.EchoMode.Normal if hidden else QLineEdit.EchoMode.Password)
        show.setText("Hide" if hidden else "Show")

    show.clicked.connect(flip)
    field.setAccessibleName(setting.label)
    layout.addWidget(field)
    layout.addWidget(show)
    return holder


class World(Page):
    WIDTH = 1180

    def __init__(self, window: Window) -> None:
        super().__init__("World settings", "Changes to a running server take effect at its next restart.")
        self.window_, self.engine, self.bridge = window, window.engine, window.bridge
        self.saved: dict[str, str] = {}
        self.draft: dict[str, str] = {}
        self.group = "server"
        self.problems: dict[str, str] = {}
        self._lines: dict[str, Line] = {}

        file_button = button("Copy and paste")
        file_menu = QMenu(file_button)
        file_menu.addAction("Paste settings", self._paste)
        file_menu.addSeparator()
        file_menu.addAction("Copy the finished file", lambda: self._copy(private=True))
        file_menu.addAction("Copy it without passwords", lambda: self._copy(private=False))
        file_menu.addAction("Save a copy", self._write)
        file_button.setMenu(file_menu)
        self.top.addWidget(file_button)
        menu_button = button("Presets")
        self.menu = QMenu(menu_button)
        self.menu.aboutToShow.connect(self._fill_menu)
        menu_button.setMenu(self.menu)
        self.top.addWidget(menu_button)

        self.banner = Banner()
        self.add(self.banner)
        self.override = Banner()
        self.add(self.override)
        self.search = Search("Search all settings")
        self.search.textChanged.connect(lambda _: self._draw())
        self.add(self.search)

        across = QHBoxLayout()
        across.setSpacing(18)
        self.groups = Nav()
        self.groups.setAccessibleName("Groups of settings")
        self.groups.setFixedWidth(178)
        self.groups.chosen.connect(self._pick)
        across.addWidget(self.groups, 0, Qt.AlignmentFlag.AlignTop)
        self.list = QVBoxLayout()
        self.list.setSpacing(20)
        side = QWidget()
        side.setLayout(self.list)
        self.list.setContentsMargins(0, 0, 0, 0)
        across.addWidget(side, 1, Qt.AlignmentFlag.AlignTop)
        self.body.addLayout(across)
        self.finish()
        self.bar = SaveBar(self, self._save, self._discard)
        self._read()

    @property
    def unsaved(self) -> bool:  # type: ignore[override]
        return bool(self.draft)

    # Reading

    def _read(self) -> None:
        if self.engine.world is None:
            self.list.addWidget(label("Set up a server first.", "soft"))
            return
        try:
            self.saved = self.engine.world.raw()
        except PROBLEMS as error:
            self.list.addWidget(label(f"The settings file could not be read. {error}", "bad"))
            return
        self.extra = catalog.unknown(self.saved)
        self.all = [*catalog.SETTINGS, *self.extra]
        self.by_key = {setting.key: setting for setting in self.all}
        names = [group for group in catalog.GROUPS if any(item.group == group[0] for item in self.all)]
        self.groups.fill(names, self.group)
        self.groups.setFixedHeight(sum(self.groups.sizeHintForRow(index) for index in range(self.groups.count())) + 8)
        self._draw()

    def refresh(self) -> None:
        world, layout = self.engine.world, self.engine.layout
        if world is None or layout is None:
            return
        now = world.raw()
        if now != self.saved:
            self.saved = now
            self.draft = {key: raw for key, raw in self.draft.items() if not self._same(key, raw)}
            self._draw()
        waiting = [self.by_key[key].label if key in self.by_key else key for key in world.pending()]
        if waiting and self.window_.latest.running:
            words = ", ".join(waiting[:4]) + (f" and {len(waiting) - 4} more" if len(waiting) > 4 else "")
            self.banner.show_for(
                f"Waiting for the next restart: {words}.",
                ("Restart now", lambda: self.bridge.attempt(self.engine.restart_server)),
                ("Drop these changes", self._drop),
            )
        else:
            self.banner.hide()
        active = saves.active_world(layout)
        folder = layout.worlds / active if saves.valid_id(active) else None
        if folder is not None and world.world_overrides(folder):
            self.override.show_for(
                "This world came from co-op and carries its own settings, so the ones here are ignored.",
                ("Use these settings instead", lambda: self.bridge.attempt(lambda: self.engine.set_options_aside(folder))),
            )
        else:
            self.override.hide()

    def _drop(self) -> None:
        self.engine.world.discard_waiting()
        self.refresh()

    def show_detail(self, name: str) -> None:
        setting = next((item for item in getattr(self, "all", ()) if item.label == name), None)
        if setting is not None:
            self.search.clear()
            self.groups.select(setting.group)
            super().show_detail(name)

    # Drawing

    def _pick(self, group: str) -> None:
        self.group = group
        if self.search.text():
            self.search.clear()
        else:
            self._draw()
        self.verticalScrollBar().setValue(0)

    def _found(self) -> list[tuple[str, list[Setting]]]:
        words = self.search.text().lower().split()
        if not words:
            return [("", [item for item in self.all if item.group == self.group])]
        titles = dict(catalog.GROUPS)
        found = []
        for group, title in catalog.GROUPS:
            items = [
                item
                for item in self.all
                if item.group == group
                and all(word in f"{item.label} {item.help} {item.key} {titles[group]}".lower() for word in words)
            ]
            if items:
                found.append((title, items))
        return found

    def _draw(self) -> None:
        clear(self.list)
        self._lines.clear()
        found = self._found()
        if not found:
            self.list.addWidget(label("No setting matches that.", "soft"))
        for title, items in found:
            section = Group(title)
            for setting in items:
                section.add(self._line(setting))
            self.list.addWidget(section)
        self.list.addStretch(1)
        self._show_draft()

    def _line(self, setting: Setting) -> Line:
        raw = self.draft.get(setting.key, self.saved.get(setting.key, setting.default))
        control = make_control(setting, raw, lambda value: self._change(setting, value))
        line = Line(setting.label, "", control, stacked=setting.key in STACKED or setting.type is Type.PLATFORMS)
        self._lines[setting.key] = line
        self._mark(setting)
        return line

    def _same(self, key: str, raw: str) -> bool:
        setting = self.by_key[key]
        return catalog.same(setting, self.saved.get(key, setting.default), raw)

    def _mark(self, setting: Setting) -> None:
        line = self._lines.get(setting.key)
        if line is None:
            return
        raw = self.draft.get(setting.key, self.saved.get(setting.key, setting.default))
        words = [setting.help] if setting.help else []
        if not setting.documented and not setting.help:
            words.append("Pocketpair does not explain this one.")
        if setting.type not in (Type.SECRET, Type.TEXT) and not catalog.same(setting, raw, setting.default):
            words.append(f"The default is {show_value(setting, setting.default)}.")
        if setting.key in self.draft:
            words.append(f"Not saved. It was {show_value(setting, self.saved.get(setting.key, setting.default))}.")
        line.help.setText(" ".join(words))
        line.help.setVisible(bool(words))
        line.name.setText(setting.label)
        from ..widgets import set_role

        set_role(line.name, "changed" if setting.key in self.draft else "name")

    def _change(self, setting: Setting, value: Any) -> None:
        try:
            raw = catalog.to_raw(setting, value)
        except (ValueError, TypeError) as error:
            self.problems[setting.key] = str(error)
            self._show_draft()
            return
        self.problems.pop(setting.key, None)
        if self._same(setting.key, raw):
            self.draft.pop(setting.key, None)
        else:
            self.draft[setting.key] = raw
        self._mark(setting)
        self._show_draft()

    def _show_draft(self) -> None:
        if self.problems:
            self.bar.show_for(next(iter(self.problems.values())))
        elif self.draft:
            self.bar.show_for(f"{text.count(len(self.draft), 'change')} not saved")
        else:
            self.bar.show_for("")

    # Saving

    def _discard(self) -> None:
        self.draft.clear()
        self.problems.clear()
        self._draw()

    def _save(self) -> None:
        if self.problems:
            self.window_.say(next(iter(self.problems.values())), "bad")
            return
        changes = dict(self.draft)

        def saved(now: bool) -> None:
            self.draft = {key: raw for key, raw in self.draft.items() if changes.get(key) != raw}
            self.saved = self.engine.world.raw()
            self._draw()
            self.window_.say("Saved." if now else "Saved. It takes effect at the next restart.", "good")
            self.refresh()

        self.bridge.run(lambda: self.engine.change_world_settings(changes), saved)

    # The file as text

    def _finished(self, *, private: bool) -> str:
        """The whole settings file with the changes on this page in it."""
        values = {**self.saved, **self.draft}
        if not private:
            values |= {key: '""' for key in catalog.SECRET_KEYS if key in values}
        return ini.render(values)

    def _paste(self) -> None:
        words = QGuiApplication.clipboard().text()[:200_000]
        values = doctor.filled(words, self.saved)
        if not values:
            self.window_.say("Copy some Palworld settings first, from a website or another server's file.", "warn")
            return
        self._use(text.count(len(values), "pasted setting"), values)

    def _copy(self, *, private: bool) -> None:
        QGuiApplication.clipboard().setText(self._finished(private=private))
        self.window_.say("Copied. Your passwords are in it, so do not share it." if private else "Copied.")

    def _write(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self.window_, "Save a copy", "PalWorldSettings.ini", "Settings (*.ini)")
        if path and self.bridge.attempt(lambda: Path(path).write_text(self._finished(private=True), encoding="utf-8")):
            self.window_.say("Saved. Your passwords are in it, so do not share it.", "good")

    # Presets

    def use(self, preset: presets.Preset) -> None:
        self._use(preset.name, preset.values)

    def _fill_menu(self) -> None:
        self.menu.clear()
        mine = presets.saved(self.engine.paths.presets)
        for item in (*presets.BUILT_IN, *mine):
            action = self.menu.addAction(f"Use {item.name}", lambda item=item: self._use(item.name, item.values))
            action.setToolTip(item.help)
        self.menu.setToolTipsVisible(True)
        self.menu.addSeparator()
        self.menu.addAction("Save these settings as a preset", self._keep)
        self.menu.addAction("Use a preset from a file", self._import)
        if mine:
            export, remove = self.menu.addMenu("Export a preset"), self.menu.addMenu("Delete a preset")
            for item in mine:
                export.addAction(item.name, lambda item=item: self._export(item))
                remove.addAction(item.name, lambda item=item: self._delete(item))

    def _use(self, name: str, values: Any) -> None:
        for key, raw in values.items():
            if key not in self.by_key:
                continue
            if self._same(key, raw):
                self.draft.pop(key, None)
            else:
                self.draft[key] = raw
        self._draw()
        self.window_.say(f"Filled in: {name}. Look it over, then save." if self.draft else f"Already in use: {name}.")

    def _keep(self) -> None:
        name = Ask.words(
            self.window_,
            "Save as a preset",
            "Names, passwords and addresses are left out, so it is safe to share.",
            "Save",
            hint="Weekend",
        )
        if name and self.bridge.attempt(lambda: presets.save(self.engine.paths.presets, name, {**self.saved, **self.draft})):
            self.window_.say(f"Saved the preset {name}.", "good")

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self.window_, "Choose a preset", "", "Presets and settings (*.json *.ini)")
        if path:
            self.bridge.attempt(lambda: self._use(Path(path).stem, presets.import_file(Path(path))))

    def _export(self, item: presets.Preset) -> None:
        path, _ = QFileDialog.getSaveFileName(self.window_, "Export a preset", f"{item.name}.json", "Presets (*.json)")
        if path and self.bridge.attempt(lambda: shutil.copyfile(item.path, path)):
            self.window_.say("Preset exported.", "good")

    def _delete(self, item: presets.Preset) -> None:
        if Ask.sure(
            self.window_, f"Delete the preset {item.name}?", "Your world settings stay as they are.", "Delete", danger=True
        ):
            self.bridge.attempt(lambda: item.path.unlink(missing_ok=True))


create = World
