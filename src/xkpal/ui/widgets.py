"""Controls shared by the pages."""

from __future__ import annotations

import itertools
from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import Property as QtProperty
from PySide6.QtCore import (
    QAbstractTableModel,
    QEasingCurve,
    QEvent,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFontMetrics, QKeyEvent, QLinearGradient, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QScroller,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from . import theme

Index = QModelIndex | QPersistentModelIndex
# Room around each row of a panel: left, top, right, bottom.
EDGE = (16, 10, 16, 10)
# How round a card is.
ROUND = 12.0


def label(text: str = "", role: str = "", *, wrap: bool = True) -> QLabel:
    item = QLabel(text)
    if role:
        item.setProperty("role", role)
    item.setWordWrap(wrap)
    if wrap:
        item.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        item.setMinimumWidth(40)
    return item


def set_role(item: QWidget, role: str) -> None:
    """Change a label's look. Skipped when nothing changed, because restyling is slow."""
    if item.property("role") != role:
        item.setProperty("role", role)
        item.style().unpolish(item)
        item.style().polish(item)


def button(text: str, action: Callable[[], object] | None = None, kind: str = "") -> QPushButton:
    item = QPushButton(text)
    if kind:
        item.setProperty("kind", kind)
    item.setCursor(Qt.CursorShape.PointingHandCursor)
    if action is not None:
        item.clicked.connect(lambda: action())
    return item


def row(*items: QWidget | int, spacing: int = 8) -> QHBoxLayout:
    """Widgets side by side. A number adds that much stretch."""
    layout = QHBoxLayout()
    layout.setSpacing(spacing)
    for item in items:
        if isinstance(item, int):
            layout.addStretch(item)
        else:
            layout.addWidget(item)
    return layout


def paint_card(widget: QWidget, corner: float = ROUND, shade: str = "panel") -> QPainter:
    """The rounded card that everything sits on. The painter is given back for what goes on top."""
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(theme.color("hair"), 1))
    painter.setBrush(theme.color(shade))
    painter.drawRoundedRect(QRectF(widget.rect()).adjusted(0.5, 0.5, -0.5, -0.5), corner, corner)
    return painter


def clear(layout: Any) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if (widget := item.widget()) is not None:
            widget.setParent(None)
            widget.deleteLater()
        elif (inner := item.layout()) is not None:
            clear(inner)


class Switch(QAbstractButton):
    """An on and off switch that works with the mouse, keyboard and screen readers."""

    def __init__(self, name: str, on: bool = False) -> None:
        super().__init__()
        self.setCheckable(True)
        self.setChecked(on)
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._place = 1.0 if on else 0.0
        self._move = QPropertyAnimation(self, b"place", self)
        self._move.setDuration(120)
        self._move.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._slide)

    def sizeHint(self) -> QSize:
        return QSize(44, 28)

    def _slide(self, on: bool) -> None:
        self._move.stop()
        if not self.isVisible():
            self.place = 1.0 if on else 0.0
            return
        self._move.setEndValue(1.0 if on else 0.0)
        self._move.start()

    def _get_place(self) -> float:
        return self._place

    def _set_place(self, value: float) -> None:
        self._place = value
        self.update()

    place = QtProperty(float, _get_place, _set_place)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(2, 3, 40, 22)
        on = self.isChecked()
        painter.setOpacity(1.0 if self.isEnabled() else 0.4)
        # The outline keeps an off switch visible to people who cannot tell the grays apart.
        painter.setPen(Qt.PenStyle.NoPen if on else QPen(theme.color("faint"), 1))
        painter.setBrush(theme.color("accent" if on else "raised"))
        painter.drawRoundedRect(box if on else box.adjusted(0.5, 0.5, -0.5, -0.5), 11, 11)
        painter.setPen(Qt.PenStyle.NoPen)
        spot = QPointF(13 + 18 * self._place, 14)
        painter.setBrush(QColor(0, 0, 0, 50))
        painter.drawEllipse(spot + QPointF(0, 0.8), 9.4, 9.4)
        painter.setBrush(theme.color("on_accent") if on else QColor("#FFFFFF"))
        painter.drawEllipse(spot, 9, 9)
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(theme.color("ink"), 2))
            painter.drawRoundedRect(QRectF(1, 1, 42, 26), 13, 13)


class Line(QWidget):
    """A setting: its name and explanation on the left, its control on the right."""

    def __init__(self, title: str, text: str = "", control: QWidget | None = None, *, stacked: bool = False) -> None:
        super().__init__()
        self.control = control
        words = QVBoxLayout()
        words.setSpacing(1)
        self.name = label(title, "name")
        words.addWidget(self.name)
        self.help = label(text, "soft")
        self.help.setVisible(bool(text))
        words.addWidget(self.help)
        if stacked:
            outer: QHBoxLayout | QVBoxLayout = QVBoxLayout(self)
            outer.setSpacing(7)
            outer.addLayout(words)
            if control is not None:
                outer.addWidget(control)
        else:
            outer = QHBoxLayout(self)
            outer.setSpacing(24)
            outer.addLayout(words, 1)
            if control is not None:
                outer.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.setContentsMargins(*EDGE)
        if control is not None:
            self.name.setBuddy(control)
            if not control.accessibleName():
                control.setAccessibleName(title)
            if text:
                control.setAccessibleDescription(text)


class Icon(QLabel):
    """A small drawing that follows the theme. Screen readers skip it, because the words beside it say the same."""

    def __init__(self, name: str, shade: str = "soft", size: int = 20) -> None:
        super().__init__()
        self._name, self._shade, self._size = name, shade, size
        self.setFixedSize(size, size)

    def paintEvent(self, _event: QPaintEvent) -> None:
        QPainter(self).drawPixmap(0, 0, theme.icon(self._name, self._shade, self._size, self.devicePixelRatioF()))


class Tile(QWidget):
    """A white icon on a colored square, as in the Mac's settings. Only for finding things by eye."""

    def __init__(self, name: str, shade: str, size: int = 28) -> None:
        super().__init__()
        self._name, self._shade = name, shade
        self.setFixedSize(size, size)

    def paintEvent(self, _event: QPaintEvent) -> None:
        theme.draw_tile(QPainter(self), QRectF(self.rect()), self._name, self._shade)

    def show_as(self, name: str, shade: str) -> None:
        self._name, self._shade = name, shade
        self.update()


class Panel(QWidget):
    """Rows that belong together, with a thin line between them. A plain one sits inside another panel."""

    def __init__(self, *, plain: bool = False) -> None:
        super().__init__()
        self._plain = plain
        self._column = QVBoxLayout(self)
        self._column.setContentsMargins(0, 0, 0, 0) if plain else self._column.setContentsMargins(0, 3, 0, 3)
        self._column.setSpacing(0)
        self._joined: set[QWidget] = set()

    def add(self, item: QWidget, *, joined: bool = False) -> QWidget:
        """``joined`` leaves out the line above, for something that belongs to the row before it."""
        if isinstance(item, QLabel):
            item.setContentsMargins(EDGE[0], 0 if joined else EDGE[1], EDGE[2], EDGE[3])
        elif isinstance(item, (Table, Picked)):
            item.layout().setContentsMargins(EDGE[0], 0 if joined else EDGE[1], EDGE[2], EDGE[3])
        if joined:
            self._joined.add(item)
        self._column.addWidget(item)
        return item

    def empty(self) -> None:
        self._joined.clear()
        clear(self._column)

    def add_row(self, *items: QWidget | int, spacing: int = 8, joined: bool = True) -> QHBoxLayout:
        holder = QWidget()
        layout = row(*items, spacing=spacing)
        layout.setContentsMargins(EDGE[0], 1 if joined else EDGE[1], EDGE[2], EDGE[3] + 2)
        holder.setLayout(layout)
        self.add(holder, joined=joined)
        return layout

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self) if self._plain else paint_card(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(QPen(theme.color("hair"), 1))
        shown = [
            item for index in range(self._column.count()) if not (item := self._column.itemAt(index).widget()).isHidden()
        ]
        # Inside another panel the first row also needs a line, to part it from the switch above.
        for item in shown[0 if self._plain else 1 :]:
            if item not in self._joined and item.height():
                painter.drawLine(EDGE[0], item.y(), self.width(), item.y())


class Section(QWidget):
    """A heading with rows under it."""

    def __init__(self, title: str = "", text: str = "", side: QWidget | None = None) -> None:
        super().__init__()
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(0, 0, 0, 0)
        self.outer.setSpacing(4)
        if title:
            top = QHBoxLayout()
            top.setSpacing(16)
            top.addWidget(label(title, "section"), 1)
            if side is not None:
                top.addWidget(side)
            self.outer.addLayout(top)
        if text:
            self.outer.addWidget(label(text, "soft"))

    def add(self, item: QWidget) -> QWidget:
        self.outer.addWidget(item)
        return item

    def add_row(self, *items: QWidget | int, spacing: int = 8) -> QHBoxLayout:
        layout = row(*items, spacing=spacing)
        layout.setContentsMargins(0, 6, 0, 6)
        self.outer.addLayout(layout)
        return layout


class Card(Section):
    """A heading and what belongs to it, together on one card."""

    def __init__(self, title: str = "", text: str = "", side: QWidget | None = None) -> None:
        super().__init__(title, text, side)
        self.outer.setContentsMargins(18, 15, 18, 16)
        self.outer.setSpacing(6)

    def paintEvent(self, _event: QPaintEvent) -> None:
        paint_card(self, 16)


class Group(Section):
    """A heading with its rows in a panel."""

    def __init__(self, title: str = "", text: str = "", side: QWidget | None = None, *, plain: bool = False) -> None:
        super().__init__(title, text, side)
        self.panel = Panel(plain=plain)
        if title or text:
            self.outer.addSpacing(6)
        self.outer.addWidget(self.panel)

    def add(self, item: QWidget, *, joined: bool = False) -> QWidget:
        return self.panel.add(item, joined=joined)

    def add_row(self, *items: QWidget | int, spacing: int = 8, joined: bool = True) -> QHBoxLayout:
        return self.panel.add_row(*items, spacing=spacing, joined=joined)


class Banner(QWidget):
    """One thing that needs attention, with the button that deals with it."""

    def __init__(self) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 11, 12, 11)
        layout.setSpacing(12)
        self.icon = Tile("info", "blue")
        layout.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignVCenter)
        self.words = label()
        layout.addWidget(self.words, 1)
        self.first = button("", kind="primary")
        self.second = button("")
        layout.addWidget(self.second)
        layout.addWidget(self.first)
        self._actions: list[Callable[[], object]] = []
        self.first.clicked.connect(lambda: self._actions[0]())
        self.second.clicked.connect(lambda: self._actions[1]())
        self.hide()

    def show_for(self, text: str, *actions: tuple[str, Callable[[], object]]) -> None:
        self.words.setText(text)
        self._actions = [action for _, action in actions]
        for item, choice in zip((self.first, self.second), (*actions, None, None), strict=False):
            item.setVisible(choice is not None)
            if choice is not None:
                item.setText(choice[0])
        self.show()

    def paintEvent(self, _event: QPaintEvent) -> None:
        paint_card(self, 14)


class Page(QScrollArea):
    """A scrolling page. ``refresh`` runs only while the page is on screen."""

    WIDTH = 1240
    unsaved = False

    def __init__(self, title: str, text: str = "") -> None:
        super().__init__()
        self.setObjectName("page")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        holder.setObjectName("content")
        outer = QHBoxLayout(holder)
        outer.setContentsMargins(10, 18, 10, 24)
        column = QWidget()
        column.setMaximumWidth(self.WIDTH)
        QScroller.grabGesture(self.viewport(), QScroller.ScrollerGestureType.TouchGesture)
        outer.addWidget(column, 1000)
        outer.addStretch(1)
        self.body = QVBoxLayout(column)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(26)
        self.top = QHBoxLayout()
        self.top.setSpacing(10)
        self.title = label(title, "title", wrap=False)
        self.top.addWidget(self.title, 1)
        if title:
            words = QVBoxLayout()
            words.setSpacing(3)
            words.addLayout(self.top)
            if text:
                words.addWidget(label(text, "soft"))
            self.body.addLayout(words)
        self.setWidget(holder)

    def add(self, item: QWidget) -> QWidget:
        self.body.addWidget(item)
        return item

    def finish(self) -> None:
        self.body.addStretch(1)

    def shown(self) -> None:
        """The page came on screen."""

    def hidden(self) -> None:
        """The page left the screen, so timers and watchers should stop."""

    def refresh(self) -> None:
        """New readings are available."""

    def show_detail(self, name: str) -> None:
        """A search result was chosen, so bring that part of the page into view."""
        for line in self.findChildren(Line):
            if line.name.text() == name and line.isVisibleTo(self):
                self.widget().layout().activate()
                self.verticalScrollBar().setValue(max(0, line.mapTo(self.widget(), line.rect().topLeft()).y() - 40))
                if line.control is not None:
                    line.control.setFocus(Qt.FocusReason.ShortcutFocusReason)
                return


class SaveBar(QWidget):
    """Stays at the bottom of a page while it has changes that are not saved."""

    HEIGHT = 54
    GAP = 10

    def __init__(self, page: Page, save: Callable[[], object], discard: Callable[[], object]) -> None:
        super().__init__(page)
        self._page = page
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 8, 12, 8)
        layout.setSpacing(8)
        self.words = label("", "name")
        layout.addWidget(self.words, 1)
        layout.addWidget(button("Discard", discard))
        layout.addWidget(button("Save changes", save, "primary"))
        page.installEventFilter(self)
        self.hide()

    def show_for(self, text: str) -> None:
        self.words.setText(text)
        self.setVisible(bool(text))
        self._page.setViewportMargins(0, 0, 0, self.HEIGHT + self.GAP * 2 if text else 0)
        self._fit()

    def _fit(self) -> None:
        wide = min(self._page.width() - 20, self._page.WIDTH)
        self.setGeometry(10, self._page.height() - self.HEIGHT - self.GAP, wide, self.HEIGHT)
        self.raise_()

    def paintEvent(self, _event: QPaintEvent) -> None:
        paint_card(self, self.HEIGHT / 2, "raised" if theme.current.dark else "panel")

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._page and event.type() == QEvent.Type.Resize:
            self._fit()
        return False


ICON = Qt.ItemDataRole.UserRole + 1
SHADE = Qt.ItemDataRole.UserRole + 2
NOTE = Qt.ItemDataRole.UserRole + 3


class NavDelegate(QStyledItemDelegate):
    """A colored icon and a name. The chosen one is filled with the accent color."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: Index) -> None:
        text = index.data(Qt.ItemDataRole.DisplayRole)
        if not text:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(option.rect).adjusted(0, 1, 0, -1)
        chosen = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if chosen or hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme.color("accent" if chosen else "raised", 255 if chosen else 120))
            painter.drawRoundedRect(box, 9, 9)
        if chosen and self.parent().hasFocus():
            painter.setPen(QPen(theme.color("on_accent"), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(box.adjusted(2.5, 2.5, -2.5, -2.5), 7, 7)
        shade = theme.color("on_accent" if chosen else "text")
        start = 12.0
        if name := index.data(ICON):
            theme.draw_tile(
                painter, QRectF(box.left() + 8, box.center().y() - 11, 22, 22), name, index.data(SHADE) or "gray"
            )
            start = 40.0
        area = box.adjusted(start, 0, -8, 0)
        font = theme.body_font(14, theme.QFont.Weight.DemiBold if chosen else theme.QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(shade)
        words = QFontMetrics(font).elidedText(str(text), Qt.TextElideMode.ElideRight, int(area.width()))
        if note := index.data(NOTE):
            painter.drawText(QRectF(area.left(), box.top() + 4, area.width(), 19), Qt.AlignmentFlag.AlignVCenter, words)
            painter.setFont(theme.body_font(12))
            painter.setPen(shade if chosen else theme.color("soft"))
            painter.drawText(QRectF(area.left(), box.top() + 22, area.width(), 17), Qt.AlignmentFlag.AlignVCenter, note)
        else:
            painter.drawText(area, Qt.AlignmentFlag.AlignVCenter, words)
        painter.restore()

    def sizeHint(self, _option: QStyleOptionViewItem, index: Index) -> QSize:
        if not index.data(Qt.ItemDataRole.DisplayRole):
            return QSize(120, 12)
        return QSize(120, 46 if index.data(NOTE) else 44 if theme.touch else 34)


class Nav(QListWidget):
    chosen = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setItemDelegate(NavDelegate(self))
        self.setMouseTracking(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("QListWidget { background: transparent; border: none; }")
        self.setAccessibleName("Pages")
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        QScroller.grabGesture(self.viewport(), QScroller.ScrollerGestureType.TouchGesture)
        self.currentItemChanged.connect(self._changed)

    def fill(self, entries: Sequence[tuple[str, ...] | None], current: str) -> None:
        """Each entry is its id and name, then if it has them its icon, the icon's color and a line under the name."""
        self.blockSignals(True)
        self.clear()
        for entry in entries:
            item = QListWidgetItem(entry[1] if entry else "")
            if entry:
                item.setData(Qt.ItemDataRole.UserRole, entry[0])
                for role, value in zip((ICON, SHADE, NOTE), entry[2:], strict=False):
                    item.setData(role, value)
            else:
                item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.addItem(item)
        self.blockSignals(False)
        self.select(current)

    def select(self, page_id: str) -> None:
        for index in range(self.count()):
            if self.item(index).data(Qt.ItemDataRole.UserRole) == page_id:
                self.setCurrentRow(index)
                return

    def _changed(self, item: QListWidgetItem | None, _old: object) -> None:
        if item is not None and (page_id := item.data(Qt.ItemDataRole.UserRole)):
            self.chosen.emit(page_id)


class Tabs(QWidget):
    """A segmented control: a short row of choices that swap what is shown under them."""

    chosen = Signal(int)

    def __init__(self, names: Sequence[str]) -> None:
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        self._buttons: list[Tab] = []
        for index, name in enumerate(names):
            item = Tab(name)
            item.clicked.connect(lambda _on=False, index=index: self.pick(index))
            layout.addWidget(item)
            self._buttons.append(item)
        self._buttons[0].setChecked(True)

    def pick(self, index: int) -> None:
        for position, item in enumerate(self._buttons):
            item.setChecked(position == index)
        self.chosen.emit(index)

    def rename(self, index: int, name: str) -> None:
        if self._buttons[index].text() != name:
            self._buttons[index].setText(name)
            self._buttons[index].updateGeometry()

    @property
    def current(self) -> int:
        return next(index for index, item in enumerate(self._buttons) if item.isChecked())

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.color("field" if theme.current.dark else "raised"))
        painter.drawRoundedRect(QRectF(self.rect()), self.height() / 2, self.height() / 2)


class Tab(QAbstractButton):
    def __init__(self, name: str) -> None:
        super().__init__()
        self.setText(name)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def sizeHint(self) -> QSize:
        width = QFontMetrics(theme.body_font(14, theme.QFont.Weight.DemiBold)).horizontalAdvance(self.text())
        return QSize(width + 32, 38 if theme.touch else 28)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        chosen = self.isChecked()
        painter.setPen(QPen(theme.color("ink"), 2) if self.hasFocus() else Qt.PenStyle.NoPen)
        if chosen:
            painter.setBrush(theme.color("accent"))
        else:
            painter.setBrush(theme.color("hover", 110) if self.underMouse() else Qt.BrushStyle.NoBrush)
        if chosen or self.underMouse() or self.hasFocus():
            painter.drawRoundedRect(box, box.height() / 2, box.height() / 2)
        weight = theme.QFont.Weight.DemiBold if chosen else theme.QFont.Weight.Medium
        painter.setFont(theme.body_font(14, weight))
        painter.setPen(theme.color("on_accent" if chosen else "text"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, self.text())


Column = tuple[str, Callable[[Any], Any], Callable[[Any], Any] | None]


class Rows(QAbstractTableModel):
    """Shows any list of objects. Each column says how to read its text and how to sort it."""

    def __init__(self, columns: Sequence[Column], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._columns = columns
        self.items: list[Any] = []

    def replace(self, items: Sequence[Any]) -> None:
        items = list(items)
        if items == self.items:
            return
        if len(items) == len(self.items):
            self.items = items
            self.dataChanged.emit(self.index(0, 0), self.index(len(items) - 1, len(self._columns) - 1))
        else:
            self.beginResetModel()
            self.items = items
            self.endResetModel()

    def rowCount(self, parent: Index = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.items)

    def columnCount(self, parent: Index = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self._columns)

    def data(self, index: Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        _, text, order = self._columns[index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            return str(text(self.items[index.row()]))
        if role == Qt.ItemDataRole.UserRole:
            return (order or text)(self.items[index.row()])
        return None

    def headerData(self, section: int, way: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if way == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self._columns[section][0]
        if way == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.TextAlignmentRole:
            return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        return None


class Table(QWidget):
    """A sortable list, as tall as its rows until it reaches ``height``. Empty, it says what to do instead."""

    picked = Signal()

    def __init__(self, columns: Sequence[Column], empty: str, *, icon: str, height: int = 320, name: str = "") -> None:
        super().__init__()
        self._most = height
        self.model = Rows(columns, self)
        self.sorted = QSortFilterProxyModel(self)
        self.sorted.setSourceModel(self.model)
        self.sorted.setSortRole(Qt.ItemDataRole.UserRole)
        self.sorted.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.sorted.setFilterKeyColumn(-1)
        self.view = QTableView()
        self.view.setModel(self.sorted)
        self.view.setAccessibleName(name)
        self.view.setSortingEnabled(True)
        self.view.horizontalHeader().setSortIndicatorClearable(True)
        self.view.sortByColumn(-1, Qt.SortOrder.AscendingOrder)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.view.setShowGrid(False)
        self.view.setTabKeyNavigation(False)
        self.view.setWordWrap(False)
        self.view.verticalHeader().hide()
        QScroller.grabGesture(self.view.viewport(), QScroller.ScrollerGestureType.TouchGesture)
        header = self.view.horizontalHeader()
        header.setHighlightSections(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.empty = Empty(icon, empty)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.addWidget(self.view)
        layout.addWidget(self.empty)
        self.view.hide()
        self._measure()
        self.view.selectionModel().selectionChanged.connect(lambda *_: self.picked.emit())

    def paintEvent(self, _event: QPaintEvent) -> None:
        if not isinstance(self.parent(), Panel):
            paint_card(self)

    def _measure(self) -> None:
        high = 50 if theme.touch else 40
        rows = self.view.verticalHeader()
        if rows.defaultSectionSize() != high:
            rows.setDefaultSectionSize(high)
        top = self.view.horizontalHeader().sizeHint().height()
        self.view.setFixedHeight(min(self._most, top + high * len(self.model.items) + 2))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.StyleChange:
            self._measure()

    def fill(self, items: Sequence[Any]) -> None:
        kept = self.current
        self.model.replace(items)
        self._measure()
        self.view.setVisible(bool(items))
        self.empty.setVisible(not items)
        if kept is not None and self.current is None:
            key = getattr(kept, "user_id", None) or getattr(kept, "path", None) or getattr(kept, "id", None)
            for index, item in enumerate(self.model.items):
                other = getattr(item, "user_id", None) or getattr(item, "path", None) or getattr(item, "id", None)
                if key is not None and other == key:
                    self.view.selectRow(self.sorted.mapFromSource(self.model.index(index, 0)).row())
                    return
        self.picked.emit()

    @property
    def current(self) -> Any | None:
        rows = self.view.selectionModel().selectedRows()
        return self.model.items[self.sorted.mapToSource(rows[0]).row()] if rows else None


class Empty(QWidget):
    """Stands where a list would be, and says why there is nothing in it yet."""

    def __init__(self, icon: str, text: str) -> None:
        super().__init__()
        column = QVBoxLayout(self)
        column.setContentsMargins(24, 30, 24, 32)
        column.setSpacing(10)
        column.addWidget(Icon(icon, "faint", size=34), 0, Qt.AlignmentFlag.AlignHCenter)
        self._words = label(text, "soft")
        self._words.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        column.addWidget(self._words)

    def setText(self, text: str) -> None:
        self._words.setText(text)

    def paintEvent(self, _event: QPaintEvent) -> None:
        if not isinstance(self.parent(), (Panel, Table, Card)):
            paint_card(self)


class Picked(QWidget):
    """The buttons for the chosen row of a list. Until one is chosen, a sentence says what choosing one does."""

    def __init__(self, table: Table, hint: str, *items: QWidget, always: Sequence[QWidget] = ()) -> None:
        super().__init__()
        self._table, self._items = table, items
        layout = row(*items, spacing=8)
        layout.setContentsMargins(0, 0, 0, 0)
        self.setLayout(layout)
        self._hint = label(hint, "soft", wrap=False)
        layout.addWidget(self._hint)
        layout.addStretch(1)
        for item in always:
            layout.addWidget(item)
        # The height stays the same, so nothing under it jumps.
        self.setMinimumHeight(36)
        self._always = bool(always)
        table.picked.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        chosen, some = self._table.current is not None, bool(self._table.model.items)
        for item in self._items:
            item.setVisible(chosen)
        self._hint.setVisible(some and not chosen)
        self.setVisible(some or self._always)


class Search(QLineEdit):
    def __init__(self, hint: str) -> None:
        super().__init__()
        self.setPlaceholderText(hint)
        self.setAccessibleName(hint)
        self.setClearButtonEnabled(True)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape and self.text():
            self.clear()
            return
        super().keyPressEvent(event)


class Ask(QDialog):
    """A question whose buttons say exactly what will happen."""

    def __init__(self, parent: QWidget, title: str, text: str, action: str, *, danger: bool = False) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(460)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(26, 22, 26, 20)
        self.body.setSpacing(12)
        self.body.addWidget(label(title, "section"))
        if text:
            self.body.addWidget(label(text, "soft"))
        self.fields = QVBoxLayout()
        self.fields.setSpacing(6)
        self.body.addLayout(self.fields)
        self.problem = label("", "bad")
        self.problem.hide()
        self.body.addWidget(self.problem)
        self.back = back = button("Cancel", self.reject)
        self.go = button(action, self.accept, "destroy" if danger else "primary")
        self.body.addSpacing(6)
        self.body.addLayout(row(1, back, self.go))
        if danger:
            back.setDefault(True)
            back.setFocus()
        else:
            self.go.setDefault(True)

    def exec(self) -> int:
        """Freed once answered, so questions do not pile up in memory."""
        # Qt guesses the height of wrapped text from a narrow window, which leaves gaps in a wide one.
        self.ensurePolished()
        self.body.activate()
        wide = max(self.minimumWidth(), self.body.minimumSize().width())
        self.resize(wide, self.body.heightForWidth(wide) if self.body.hasHeightForWidth() else self.sizeHint().height())
        answer = super().exec()
        self.deleteLater()
        return answer

    @classmethod
    def sure(cls, parent: QWidget, title: str, text: str, action: str, *, danger: bool = False) -> bool:
        return cls(parent, title, text, action, danger=danger).exec() == QDialog.DialogCode.Accepted

    @classmethod
    def words(
        cls, parent: QWidget, title: str, text: str, action: str, start: str = "", hint: str = "", **more: Any
    ) -> str | None:
        """Ask for one line of text. None means the user backed out."""
        dialog = cls(parent, title, text, action, **more)
        field = QLineEdit(start)
        field.setPlaceholderText(hint)
        field.setAccessibleName(title)
        field.setMaxLength(300)
        dialog.fields.addWidget(field)
        field.setFocus()
        return field.text().strip() if dialog.exec() == QDialog.DialogCode.Accepted else None


class Chart(QWidget):
    """A reading with its history under it. It redraws only when it is given new readings."""

    def __init__(self, title: str, shade: str = "blue", icon: str = "", *, whole: bool = False) -> None:
        super().__init__()
        self._title, self._shade, self._icon = title, shade, icon
        self._reading = ""
        self._points: list[tuple[float, float]] = []
        self._top = 1.0
        self._whole = whole
        self._describe: Callable[[float], str] = lambda value: f"{value:g}"
        self.setFixedHeight(132)
        self.setMinimumWidth(150)
        self.setMouseTracking(True)
        self._mouse: float | None = None
        self.setAccessibleName(title)

    def show_values(
        self, points: Sequence[tuple[float, float]], reading: str, top: float, describe: Callable[[float], str]
    ) -> None:
        # Two points for each pixel is plenty, however long the history is.
        step = max(1, len(points) // max(200, self.width() * 2))
        self._points = list(points[::step])
        if points and self._points[-1] != points[-1]:
            self._points.append(points[-1])
        self._reading, self._top, self._describe = reading, max(top, 1e-6), describe
        self.setAccessibleDescription(reading)
        self.update()

    def mouseMoveEvent(self, event: Any) -> None:
        self._mouse = event.position().x()
        self.update()

    def leaveEvent(self, _event: Any) -> None:
        self._mouse = None
        self.update()

    def _line(self, spots: Sequence[QPointF]) -> QPainterPath:
        line = QPainterPath(spots[0])
        for before, spot in itertools.pairwise(spots):
            if self._whole:
                line.lineTo(QPointF(spot.x(), before.y()))
            line.lineTo(spot)
        return line

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = paint_card(self, 16)
        wide, high = self.width(), self.height()
        left = 14.0
        if self._icon:
            theme.draw_tile(painter, QRectF(14, 13, 22, 22), self._icon, self._shade)
            left = 44.0
        plot = QRectF(1, 78, wide - 2, high - 79)
        reading, moment = self._reading, None
        if len(self._points) >= 2:
            first, last = self._points[0][0], self._points[-1][0]
            span = max(last - first, 1.0)
            spots = [
                QPointF(
                    plot.left() + (at - first) / span * plot.width(),
                    plot.bottom() - 3 - min(value / self._top, 1.0) * (plot.height() - 5),
                )
                for at, value in self._points
            ]
            line = self._line(spots)
            area = QPainterPath(line)
            area.lineTo(plot.bottomRight())
            area.lineTo(plot.bottomLeft())
            area.closeSubpath()
            card = QPainterPath()
            card.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 15, 15)
            fill = QLinearGradient(plot.topLeft(), plot.bottomLeft())
            fill.setColorAt(0, theme.color(self._shade, 105))
            fill.setColorAt(1, theme.color(self._shade, 14))
            painter.save()
            painter.setClipPath(card)
            painter.fillPath(area, fill)
            pen = QPen(
                theme.color(self._shade), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin
            )
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(line)
            if self._mouse is not None:
                mouse = self._mouse
                nearest = min(range(len(spots)), key=lambda index: abs(spots[index].x() - mouse))
                moment = self._points[nearest][0]
                reading = self._describe(self._points[nearest][1])
                painter.setPen(QPen(theme.color("text", 120), 1))
                painter.drawLine(QPointF(spots[nearest].x(), plot.top()), QPointF(spots[nearest].x(), plot.bottom()))
                painter.setPen(QPen(theme.color("panel"), 2))
                painter.setBrush(theme.color(self._shade))
                painter.drawEllipse(spots[nearest], 5, 5)
            painter.restore()
        painter.setFont(theme.body_font(13, theme.QFont.Weight.Medium))
        painter.setPen(theme.color("soft"))
        heading = self._title
        if moment is not None:
            from datetime import datetime

            from ..core.text import clock

            heading = clock(datetime.fromtimestamp(moment))
        painter.drawText(QRectF(left, 13, wide - left - 10, 22), Qt.AlignmentFlag.AlignVCenter, heading)
        big, _, small = reading.partition(" ")
        font = theme.display_font(26)
        painter.setFont(font)
        painter.setPen(theme.color("text"))
        painter.drawText(QRectF(14, 40, wide - 28, 32), Qt.AlignmentFlag.AlignVCenter, big)
        after = 14 + QFontMetrics(font).horizontalAdvance(big) + 5
        painter.setFont(theme.body_font(14, theme.QFont.Weight.Medium))
        painter.setPen(theme.color("soft"))
        painter.drawText(QRectF(after, 44, max(0.0, wide - after - 8), 26), Qt.AlignmentFlag.AlignVCenter, small)
