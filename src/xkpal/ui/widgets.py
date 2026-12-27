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
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPainterPath, QPaintEvent, QPen, QPolygonF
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
    QSizePolicy,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from . import theme

Index = QModelIndex | QPersistentModelIndex
# Room around each row of a panel: left, top, right, bottom.
EDGE = (18, 11, 18, 11)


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
        return QSize(46, 26)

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
        box = QRectF(1.5, 1.5, 43, 23)
        on = self.isChecked()
        painter.setOpacity(1.0 if self.isEnabled() else 0.45)
        painter.setPen(QPen(theme.color("ice" if on else "line"), 1.5))
        painter.setBrush(theme.color("ice") if on else theme.color("field"))
        painter.drawRoundedRect(box, 11.5, 11.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.color("on_ice") if on else theme.color("soft"))
        painter.drawEllipse(QPointF(13 + 20 * self._place, 13), 7.5, 7.5)
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(theme.color("text"), 1.5))
            painter.drawRoundedRect(QRectF(0.75, 0.75, 44.5, 24.5), 12, 12)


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

    def add_row(self, *items: QWidget | int, spacing: int = 8, joined: bool = True) -> QHBoxLayout:
        holder = QWidget()
        layout = row(*items, spacing=spacing)
        layout.setContentsMargins(EDGE[0], 1 if joined else EDGE[1], EDGE[2], EDGE[3] + 2)
        holder.setLayout(layout)
        self.add(holder, joined=joined)
        return layout

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        if not self._plain:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme.color("panel"))
            painter.drawRoundedRect(QRectF(self.rect()), 6, 6)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(QPen(theme.color("raised"), 1))
        shown = [
            item for index in range(self._column.count()) if not (item := self._column.itemAt(index).widget()).isHidden()
        ]
        # Inside another panel the first row also needs a line, to part it from the switch above.
        for item in shown[0 if self._plain else 1 :]:
            if item not in self._joined and item.height():
                painter.drawLine(EDGE[0], item.y(), self.width() - EDGE[2], item.y())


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
        self.setObjectName("strip")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 10, 10, 10)
        layout.setSpacing(12)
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


class Page(QScrollArea):
    """A scrolling page. ``refresh`` runs only while the page is on screen."""

    WIDTH = 940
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
        outer.setContentsMargins(36, 28, 36, 40)
        column = QWidget()
        column.setMaximumWidth(self.WIDTH)
        outer.addWidget(column, 1000)
        outer.addStretch(1)
        self.body = QVBoxLayout(column)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(26)
        self.top = QHBoxLayout()
        self.top.setSpacing(10)
        self.top.addWidget(label(title, "title", wrap=False), 1)
        words = QVBoxLayout()
        words.setSpacing(2)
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


class SaveBar(QWidget):
    """Stays at the bottom of a page while it has changes that are not saved."""

    HEIGHT = 60

    def __init__(self, page: Page, save: Callable[[], object], discard: Callable[[], object]) -> None:
        super().__init__(page)
        self.setObjectName("strip")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self._page = page
        layout = QHBoxLayout(self)
        layout.setContentsMargins(36, 8, 28, 8)
        layout.setSpacing(10)
        self.words = label("", "name")
        layout.addWidget(self.words, 1)
        layout.addWidget(button("Discard", discard))
        layout.addWidget(button("Save changes", save, "primary"))
        page.installEventFilter(self)
        self.hide()

    def show_for(self, text: str) -> None:
        self.words.setText(text)
        self.setVisible(bool(text))
        self._page.setViewportMargins(0, 0, 0, self.HEIGHT if text else 0)
        self._fit()

    def _fit(self) -> None:
        self.setGeometry(0, self._page.height() - self.HEIGHT, self._page.width(), self.HEIGHT)
        self.raise_()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._page and event.type() == QEvent.Type.Resize:
            self._fit()
        return False


ICON = Qt.ItemDataRole.UserRole + 1


class NavDelegate(QStyledItemDelegate):
    """Draws the selected page as a blade: square at the left, slanted at the right."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: Index) -> None:
        text = index.data(Qt.ItemDataRole.DisplayRole)
        if not text:
            return
        from PySide6.QtWidgets import QStyle

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(option.rect).adjusted(0, 2, -10, -2)
        slant = box.height() * 0.38
        shape = QPolygonF(
            [box.topLeft(), box.topRight(), QPointF(box.right() - slant, box.bottom()), QPointF(box.left(), box.bottom())]
        )
        chosen = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        painter.setPen(Qt.PenStyle.NoPen)
        if chosen or hovered:
            painter.setBrush(theme.color("ice" if chosen else "field"))
            painter.drawPolygon(shape)
        if chosen and self.parent().hasFocus():
            painter.setPen(QPen(theme.color("on_ice"), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolygon(QPolygonF([point + QPointF(0, 0) for point in _inset(shape, 3)]))
        font = theme.body_font(16)
        font.setWeight(font.Weight.DemiBold if chosen else font.Weight.Medium)
        painter.setFont(font)
        painter.setPen(theme.color("on_ice" if chosen else "text"))
        start = 22
        if name := index.data(ICON):
            size = 19
            picture = theme.icon(name, "on_ice" if chosen else "soft", size, painter.device().devicePixelRatioF())
            painter.drawPixmap(QPointF(box.left() + 19, box.center().y() - size / 2), picture)
            start = 50
        painter.drawText(box.adjusted(start, 0, -slant, 0), Qt.AlignmentFlag.AlignVCenter, str(text))
        painter.restore()

    def sizeHint(self, _option: QStyleOptionViewItem, index: Index) -> QSize:
        return QSize(200, 40 if index.data(Qt.ItemDataRole.DisplayRole) else 18)


def _inset(shape: QPolygonF, by: float) -> list[QPointF]:
    top_left, top_right, bottom_right, bottom_left = (shape.at(index) for index in range(4))
    return [
        top_left + QPointF(by, by),
        top_right + QPointF(-by * 1.6, by),
        bottom_right + QPointF(-by, -by),
        bottom_left + QPointF(by, -by),
    ]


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
        self.currentItemChanged.connect(self._changed)

    def fill(self, entries: Sequence[tuple[str, ...] | None], current: str) -> None:
        """Each entry is its id, its name and, if it has one, its icon."""
        self.blockSignals(True)
        self.clear()
        for entry in entries:
            item = QListWidgetItem(entry[1] if entry else "")
            if entry:
                item.setData(Qt.ItemDataRole.UserRole, entry[0])
                item.setData(ICON, entry[2] if len(entry) > 2 else None)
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
    """A short row of choices that swap what is shown under them."""

    chosen = Signal(int)

    def __init__(self, names: Sequence[str]) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self._buttons: list[Tab] = []
        for index, name in enumerate(names):
            item = Tab(name)
            item.clicked.connect(lambda _on=False, index=index: self.pick(index))
            layout.addWidget(item)
            self._buttons.append(item)
        layout.addStretch(1)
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


class Tab(QAbstractButton):
    def __init__(self, name: str) -> None:
        super().__init__()
        self.setText(name)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def sizeHint(self) -> QSize:
        from PySide6.QtGui import QFontMetrics

        width = QFontMetrics(theme.body_font(16, theme.QFont.Weight.DemiBold)).horizontalAdvance(self.text())
        return QSize(width + 34, 36)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        slant = box.height() * 0.38
        shape = QPolygonF(
            [
                box.topLeft(),
                box.topRight(),
                QPointF(box.right() - slant, box.bottom()),
                box.bottomLeft(),
            ]
        )
        painter.setPen(QPen(theme.color("ice"), 1.5) if self.hasFocus() and not self.isChecked() else Qt.PenStyle.NoPen)
        painter.setBrush(theme.color("ice" if self.isChecked() else "raised" if self.underMouse() else "field"))
        painter.drawPolygon(shape)
        if self.hasFocus() and self.isChecked():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(theme.color("on_ice"), 1.5))
            painter.drawPolygon(QPolygonF(_inset(shape, 3)))
        painter.setFont(theme.body_font(16, theme.QFont.Weight.DemiBold if self.isChecked() else theme.QFont.Weight.Medium))
        painter.setPen(theme.color("on_ice" if self.isChecked() else "text"))
        painter.drawText(box.adjusted(13, 0, -slant, 0), Qt.AlignmentFlag.AlignVCenter, self.text())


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
    ROW = 40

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
        self.view.verticalHeader().setDefaultSectionSize(self.ROW)
        header = self.view.horizontalHeader()
        header.setHighlightSections(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.empty = Empty(icon, empty)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.view)
        layout.addWidget(self.empty)
        self.view.hide()
        self.view.selectionModel().selectionChanged.connect(lambda *_: self.picked.emit())

    def fill(self, items: Sequence[Any]) -> None:
        kept = self.current
        self.model.replace(items)
        self.view.setFixedHeight(
            min(self._most, self.view.horizontalHeader().sizeHint().height() + self.ROW * len(items) + 2)
        )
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
        column.addWidget(Icon(icon, size=30), 0, Qt.AlignmentFlag.AlignHCenter)
        self._words = label(text, "soft")
        self._words.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        column.addWidget(self._words)

    def setText(self, text: str) -> None:
        self._words.setText(text)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.color("panel"))
        painter.drawRoundedRect(QRectF(self.rect()), 6, 6)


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
        self.setMinimumWidth(440)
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
        self.go = button(action, self.accept, "danger" if danger else "primary")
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
    """A small line chart that redraws only when it is given new readings."""

    def __init__(self, title: str, *, whole: bool = False) -> None:
        super().__init__()
        self._title = title
        self._reading = ""
        self._points: list[tuple[float, float]] = []
        self._top = 1.0
        self._whole = whole
        self._describe: Callable[[float], str] = lambda value: f"{value:g}"
        self.setMinimumHeight(128)
        self.setMinimumWidth(200)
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

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        heading = QRectF(0, 0, self.width(), 24)
        painter.setFont(theme.body_font(15, theme.QFont.Weight.Medium))
        painter.setPen(theme.color("soft"))
        painter.drawText(heading, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._title)
        painter.setFont(theme.display_font(23, theme.QFont.Weight.Medium))
        painter.setPen(theme.color("text"))
        plot = QRectF(0, 32, self.width(), self.height() - 34)
        reading = self._reading
        chosen: tuple[QPointF, float] | None = None
        if len(self._points) >= 2:
            first, last = self._points[0][0], self._points[-1][0]
            span = max(last - first, 1.0)

            def place(point: tuple[float, float]) -> QPointF:
                share = min(point[1] / self._top, 1.0)
                return QPointF(plot.left() + (point[0] - first) / span * plot.width(), plot.bottom() - share * plot.height())

            spots = [place(point) for point in self._points]
            line = QPainterPath(spots[0])
            for before, spot in itertools.pairwise(spots):
                if self._whole:
                    line.lineTo(QPointF(spot.x(), before.y()))
                line.lineTo(spot)
            area = QPainterPath(line)
            area.lineTo(plot.bottomRight())
            area.lineTo(plot.bottomLeft())
            area.closeSubpath()
            painter.fillPath(area, theme.color("band", 46))
            if self._mouse is not None:
                nearest = min(range(len(spots)), key=lambda index: abs(spots[index].x() - (self._mouse or 0)))
                chosen = spots[nearest], self._points[nearest][0]
                reading = self._describe(self._points[nearest][1])
        painter.drawText(heading, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, reading)
        painter.setPen(QPen(theme.color("raised"), 1))
        painter.drawLine(plot.bottomLeft(), plot.bottomRight())
        if len(self._points) >= 2:
            painter.setPen(QPen(theme.color("band"), 1.8))
            painter.drawPath(line)
        if chosen is not None:
            from datetime import datetime

            from ..core.text import clock

            spot, moment = chosen
            painter.setPen(QPen(theme.color("text"), 1))
            painter.drawLine(QPointF(spot.x(), plot.top()), QPointF(spot.x(), plot.bottom()))
            painter.setBrush(theme.color("text"))
            painter.drawEllipse(spot, 3, 3)
            painter.setFont(theme.body_font(13))
            painter.setPen(theme.color("text"))
            at = clock(datetime.fromtimestamp(moment))
            left = min(max(0.0, spot.x() + 6), self.width() - 64.0)
            painter.drawText(QRectF(left, plot.top(), 64, 18), Qt.AlignmentFlag.AlignLeft, at)


def tinted(name: str, alpha: int = 255) -> QColor:
    return theme.color(name, alpha)
