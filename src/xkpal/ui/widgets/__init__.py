"""Controls shared by the pages. Import them from here: which file one is in does not matter outside."""

from __future__ import annotations

from .basics import EDGE, GAP, Broad, Icon, Index, Mark, Tile, button, clear, corner, label, paint_card, row, set_role
from .cards import Banner, Card, Empty, Group, Panel, Section
from .charts import Chart
from .dialogs import Ask
from .lines import Door, Line
from .navigation import ICON, NOTE, SHADE, Nav, NavDelegate, Tab, Tabs
from .sheets import Bar, Page, Pane, Panes, SaveBar
from .switches import Option, Radio, Switch
from .tables import FACE, Column, Picked, Rows, Search, Table

__all__ = [
    "EDGE",
    "FACE",
    "GAP",
    "ICON",
    "NOTE",
    "SHADE",
    "Ask",
    "Banner",
    "Bar",
    "Broad",
    "Card",
    "Chart",
    "Column",
    "Door",
    "Empty",
    "Group",
    "Icon",
    "Index",
    "Line",
    "Mark",
    "Nav",
    "NavDelegate",
    "Option",
    "Page",
    "Pane",
    "Panel",
    "Panes",
    "Picked",
    "Radio",
    "Rows",
    "SaveBar",
    "Search",
    "Section",
    "Switch",
    "Tab",
    "Table",
    "Tabs",
    "Tile",
    "button",
    "clear",
    "corner",
    "label",
    "paint_card",
    "row",
    "set_role",
]
