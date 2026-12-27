"""Rows that read and write the app's own settings."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import QTime
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QFileDialog, QHBoxLayout, QLineEdit, QSpinBox, QVBoxLayout, QWidget

from ..core.settings import LIMITS
from .bridge import Bridge
from .widgets import Group, Line, Panel, Switch, button, label


class NoWheel:
    """Scrolling the page must never change a value the pointer happens to be over."""

    def wheelEvent(self, event: Any) -> None:
        if self.hasFocus():  # type: ignore[attr-defined]
            super().wheelEvent(event)  # type: ignore[misc]
        else:
            event.ignore()


class Number(NoWheel, QSpinBox):
    pass


class Decimal(NoWheel, QDoubleSpinBox):
    def textFromValue(self, value: float) -> str:
        text = super().textFromValue(value)
        point = self.locale().decimalPoint()
        return text.rstrip("0").rstrip(point) if point in text else text


class Choice(NoWheel, QComboBox):
    pass


class Form(Group):
    """A group whose rows save themselves."""

    def __init__(self, bridge: Bridge, title: str = "", text: str = "", *, plain: bool = False) -> None:
        super().__init__(title, text, plain=plain)
        self.bridge = bridge

    def _set(self, target: Any, name: str, value: Any, after: Callable[[Any], None] | None) -> None:
        if getattr(target, name) == value:
            return
        setattr(target, name, value)
        self.bridge.save_soon()
        if after is not None:
            after(value)

    def switch(self, title: str, text: str, target: Any, name: str, after: Callable[[Any], None] | None = None) -> Switch:
        item = Switch(title, bool(getattr(target, name)))
        item.toggled.connect(lambda on: self._set(target, name, on, after))
        self.add(Line(title, text, item))
        return item

    def number(self, title: str, text: str, target: Any, name: str, unit: str = "", *, zero: str = "") -> Number | Decimal:
        low, high = LIMITS[(type(target), name)]
        value = getattr(target, name)
        item: Number | Decimal
        if isinstance(value, float):
            item = Decimal()
            item.setDecimals(1)
            item.setSingleStep(0.5)
            item.setRange(low, high)
        else:
            item = Number()
            item.setRange(int(low), int(high))
        if unit:
            item.setSuffix(f" {unit}")
        if zero:
            item.setSpecialValueText(zero)
        item.setValue(value)
        item.setFixedWidth(148)
        item.setKeyboardTracking(False)
        item.valueChanged.connect(lambda new: self._set(target, name, new, None))
        self.add(Line(title, text, item))
        return item

    def text(
        self, title: str, text: str, target: Any, name: str, hint: str = "", *, wide: bool = False, limit: int = 500
    ) -> QLineEdit:
        item = QLineEdit(str(getattr(target, name)))
        item.setPlaceholderText(hint)
        item.setMaxLength(limit)
        item.editingFinished.connect(lambda: self._set(target, name, item.text().strip(), None))
        if not wide:
            item.setFixedWidth(270)
        self.add(Line(title, text, item, stacked=wide))
        return item

    def choice(
        self,
        title: str,
        text: str,
        target: Any,
        name: str,
        options: Sequence[tuple[str, str]],
        after: Callable[[Any], None] | None = None,
    ) -> Choice:
        item = Choice()
        for value, words in options:
            item.addItem(words, value)
        item.setCurrentIndex(max(0, item.findData(getattr(target, name))))
        item.setMinimumWidth(200)
        item.currentIndexChanged.connect(lambda _index: self._set(target, name, item.currentData(), after))
        self.add(Line(title, text, item))
        return item

    def secret(self, title: str, text: str, name: str, hint: str = "") -> QLineEdit:
        """Never shows a saved secret again. It can only be replaced or removed."""
        secrets = self.bridge.engine.secrets
        box = QWidget()
        layout = QHBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        item = QLineEdit()
        item.setEchoMode(QLineEdit.EchoMode.Password)
        item.setMaxLength(1000)
        item.setAccessibleName(title)
        save, remove = button("Save"), button("Remove")

        def show() -> None:
            saved = secrets.has(name)
            item.setPlaceholderText("Saved. Paste a new one to replace it." if saved else hint)
            remove.setVisible(saved)
            save.setEnabled(bool(item.text().strip()))

        def store(value: str) -> None:
            if not self.bridge.attempt(lambda: secrets.set(name, value)):
                return
            item.clear()
            self.bridge.save_soon()
            show()

        item.textChanged.connect(lambda _text: save.setEnabled(bool(item.text().strip())))
        item.returnPressed.connect(lambda: store(item.text().strip()) if item.text().strip() else None)
        save.clicked.connect(lambda: store(item.text().strip()))
        remove.clicked.connect(lambda: store(""))
        layout.addWidget(item, 1)
        layout.addWidget(save)
        layout.addWidget(remove)
        show()
        self.add(Line(title, text, box, stacked=True))
        return item

    def folder(self, title: str, text: str, shown: str, pick: Callable[[str], None], action: str = "Change") -> QLineEdit:
        box = QWidget()
        layout = QHBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        item = QLineEdit(shown)
        item.setReadOnly(True)
        item.setAccessibleName(title)

        def choose() -> None:
            folder = QFileDialog.getExistingDirectory(self.window(), title, item.text())
            if folder:
                item.setText(folder)
                pick(folder)

        layout.addWidget(item, 1)
        layout.addWidget(button(action, choose))
        self.add(Line(title, text, box, stacked=True))
        return item


class Fold(Panel):
    """Something that can be on or off: its switch, and its choices only while it is on."""

    def __init__(self, bridge: Bridge, title: str, text: str, on: bool, changed: Callable[[bool], None]) -> None:
        super().__init__()
        self.power = Switch(title, on)
        self.power.setAccessibleDescription(text)
        head = Line(title, text, self.power)
        head.name.setProperty("role", "fold")
        self.add(head)
        self.inside = Form(bridge, plain=True)
        self.inside.setVisible(on)
        self.add(self.inside, joined=True)

        def flip(now: bool) -> None:
            changed(now)
            self.inside.setVisible(now)
            bridge.save_soon()

        self.power.toggled.connect(flip)


class FeatureForm(Fold):
    """An optional part of the app."""

    def __init__(
        self, bridge: Bridge, feature_id: str, after: Callable[[bool], None] | None = None, title: str = ""
    ) -> None:
        from ..core.features import BY_ID

        feature = BY_ID[feature_id]
        features = bridge.engine.settings.features

        def flip(on: bool) -> None:
            features[feature_id] = on
            if after is not None:
                after(on)

        super().__init__(bridge, title or feature.title, feature.help, bool(features.get(feature_id)), flip)


class Steps(Group):
    """Things to do in order."""

    def __init__(self, title: str, steps: Sequence[str]) -> None:
        super().__init__(title)
        for number, words in enumerate(steps, 1):
            count = label(str(number), "reading", wrap=False)
            count.setFixedWidth(22)
            self.add_row(count, label(words), spacing=10, joined=False).setStretch(1, 1)


class Lines(QWidget):
    """An editable list, one item to a row."""

    def __init__(self, items: Sequence[str], hint: str, changed: Callable[[list[str]], None], add: str) -> None:
        super().__init__()
        self._hint = hint
        self._changed = changed
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)
        self._rows = QVBoxLayout()
        self._rows.setSpacing(6)
        outer.addLayout(self._rows)
        self._fields: list[QLineEdit] = []
        for item in items:
            self._add(item)
        more = button(add, lambda: self._add("").setFocus())
        line = QHBoxLayout()
        line.addWidget(more)
        line.addStretch(1)
        outer.addLayout(line)

    def _add(self, text: str) -> QLineEdit:
        box = QWidget()
        layout = QHBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        field = QLineEdit(text)
        field.setPlaceholderText(self._hint)
        field.setAccessibleName(self._hint)
        field.setMaxLength(300)
        field.editingFinished.connect(self._tell)

        def remove() -> None:
            self._fields.remove(field)
            box.setParent(None)
            box.deleteLater()
            self._tell()

        layout.addWidget(field, 1)
        layout.addWidget(button("Remove", remove))
        self._rows.addWidget(box)
        self._fields.append(field)
        return field

    def _tell(self) -> None:
        self._changed([text for field in self._fields if (text := field.text().strip())])


def to_time(text: str) -> QTime:
    value = QTime.fromString(text, "HH:mm")
    return value if value.isValid() else QTime(4, 0)
