"""The style sheet for everything Qt draws itself: buttons, boxes, menus, tables and scroll bars.

`theme.py` fills in the colors, corners and fonts. Names in brackets are colors of the palette or sizes of the look.
"""

SHEET = """
* { outline: none; }
QWidget { color: %(text)s; font-family: %(body)s; font-size: 14px; }
QDialogButtonBox { dialogbuttonbox-buttons-have-icons: 0; }
QMainWindow, QDialog { background: %(window)s; border: none; }
QWidget#page, QWidget#content, QScrollArea, QStackedWidget { background: %(ground)s; border: none; }
QDialog QWidget#page, QDialog QWidget#content, QDialog QScrollArea, QDialog QStackedWidget { background: %(window)s; }
QToolTip { background: %(raised)s; color: %(text)s; border: 1px solid %(line)s; padding: 5px 8px; font-size: 13px; }

QLabel { background: transparent; }
QLabel[role="title"] { font-family: %(display)s; font-size: 26px; font-weight: 700; color: %(title)s; }
QLabel[role="section"] { font-family: %(display)s; font-size: 16px; font-weight: 600; color: %(title)s; }
QLabel[role="fold"] { font-size: 15px; font-weight: 600; }
QLabel[role="reading"] { font-family: %(display)s; font-size: 24px; font-weight: 600; }
QLabel[role="name"] { font-weight: 500; }
QLabel[role="changed"] { font-weight: 600; color: %(ink)s; }
QLabel[role="soft"] { color: %(soft)s; font-size: 13px; }
QLabel[role="sky"] { color: #FFFFFF; font-weight: 500; }
QLabel[role="busy"] { color: %(ink)s; }
QLabel[role="good"] { color: %(good)s; }
QLabel[role="warn"] { color: %(warn)s; }
QLabel[role="bad"] { color: %(bad)s; }

/* A corner is never more than half of the height, because Qt draws a square when it is. */
QPushButton, QToolButton {
  background: %(see_button)s; border: 2px solid transparent; border-radius: %(round)spx;
  padding: 4px 15px; min-height: %(pill)spx; max-height: %(pill)spx; font-weight: 500; color: %(button_text)s;
}
QPushButton:hover, QToolButton:hover { background: %(hover)s; }
QPushButton[keys="true"]:focus, QToolButton[keys="true"]:focus { border-color: %(ink)s; }
QPushButton:pressed, QToolButton:pressed { background: %(field)s; }
QPushButton:disabled, QToolButton:disabled { color: %(faint)s; background: %(field)s; }
QPushButton[kind="primary"] { background: %(accent)s; color: %(on_accent)s; font-weight: 600; }
QPushButton[kind="primary"]:hover { background: %(accent_hover)s; }
QPushButton[kind="primary"][keys="true"]:focus { border-color: %(text)s; }
QPushButton[kind="primary"]:disabled { background: %(field)s; color: %(faint)s; }
QPushButton[kind="danger"] { background: transparent; border-color: %(raised)s; color: %(bad)s; font-weight: 600; }
QPushButton[kind="danger"]:disabled { border-color: %(field)s; color: %(faint)s; }
QPushButton[kind="danger"]:hover:enabled { background: %(danger)s; border-color: %(danger)s; color: #FFFFFF; }
QPushButton[kind="danger"][keys="true"]:focus { border-color: %(bad)s; }
QPushButton[kind="destroy"] { background: %(danger)s; color: #FFFFFF; font-weight: 600; }
QPushButton[kind="destroy"]:hover { background: %(danger_hover)s; }
QPushButton[kind="destroy"][keys="true"]:focus { border-color: %(text)s; }
QPushButton[kind="link"] { background: transparent; color: %(ink)s; padding: 4px 0; text-align: left; }
QPushButton[kind="link"]:hover { text-decoration: underline; }
QPushButton[kind="sky"] { background: rgba(14, 18, 30, 120); color: #FFFFFF; font-weight: 600; }
QPushButton[kind="sky"]:hover { background: rgba(14, 18, 30, 170); }
QPushButton[kind="sky"]:pressed { background: rgba(14, 18, 30, 205); }
QPushButton[kind="sky"][keys="true"]:focus { border-color: #FFFFFF; }
QPushButton[kind="sky"]:disabled { background: rgba(14, 18, 30, 70); color: rgba(255, 255, 255, 130); }
QPushButton[kind="sun"] { background: #FFFFFF; color: #10131A; font-weight: 600; padding: 4px 20px; }
QPushButton[kind="sun"]:hover { background: #E6ECF5; }
QPushButton[kind="sun"][keys="true"]:focus { border-color: %(accent)s; }
QPushButton[kind="sun"]:disabled { background: rgba(255, 255, 255, 60); color: rgba(255, 255, 255, 170); }
QPushButton::menu-indicator { width: 0; image: none; }

QLineEdit, QPlainTextEdit, QTextBrowser, QSpinBox, QDoubleSpinBox, QComboBox, QTimeEdit, QDateEdit {
  background: %(see_box)s; border: 1px solid %(line)s; border-radius: %(box)spx; padding: 5px 9px; color: %(field_text)s;
  placeholder-text-color: %(soft)s; selection-background-color: %(accent)s; selection-color: %(on_accent)s;
}
/* Not for the tall boxes: a height here wins over the one a page asks for. */
QLineEdit, QComboBox { min-height: %(pill)spx; }
QSpinBox, QDoubleSpinBox, QTimeEdit, QDateEdit { min-height: %(spin)spx; padding: 4px 9px; }
QLineEdit:focus, QPlainTextEdit:focus, QTextBrowser:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox[keys="true"]:focus, QTimeEdit:focus,
QDateEdit:focus {
  border: 2px solid %(ink)s; padding: 4px 8px;
}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled { color: %(faint)s; border-color: %(hair)s; }
QLineEdit#find { border-color: transparent; background: %(see_button)s; color: %(text)s; }
QLineEdit#find:focus { border-color: %(ink)s; }
QSpinBox::up-button, QDoubleSpinBox::up-button, QTimeEdit::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button, QTimeEdit::down-button {
  width: 22px; border: none; background: transparent;
}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QTimeEdit::up-arrow { image: url("%(up)s"); width: 10px; height: 6px; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QTimeEdit::down-arrow {
  image: url("%(down)s"); width: 10px; height: 6px;
}
QDateEdit::drop-down { border: none; width: 26px; }
QDateEdit::down-arrow { image: url("%(down)s"); width: 10px; height: 6px; }
QCalendarWidget QWidget { background: %(panel)s; alternate-background-color: %(panel)s; color: %(text)s; }
QCalendarWidget QAbstractItemView {
  background: %(panel)s; border: none; selection-background-color: %(accent)s; selection-color: %(on_accent)s;
}
QCalendarWidget QAbstractItemView:disabled { color: %(faint)s; }
QCalendarWidget QToolButton { background: transparent; border: none; border-radius: %(small)spx; padding: 5px 9px; }
QCalendarWidget QToolButton:hover { background: %(hover)s; }
QCalendarWidget QToolButton::menu-indicator { width: 0; image: none; }
QCalendarWidget QSpinBox { min-height: 0; padding: 2px 6px; }
QComboBox { background: %(see_button)s; border-color: transparent; color: %(button_text)s; }
QComboBox:hover { background: %(hover)s; }
QComboBox::drop-down { border: none; width: 26px; }
QComboBox::down-arrow { image: url("%(both)s"); width: 10px; height: 14px; }
QComboBox QAbstractItemView {
  background: %(panel)s; border: 1px solid %(line)s; selection-background-color: %(accent)s;
  selection-color: %(on_accent)s; padding: 4px;
}
QPlainTextEdit, QTextBrowser { background: %(see_card)s; border-color: %(hair)s; border-radius: %(card)spx; padding: 8px 10px; }
QPlainTextEdit:focus, QTextBrowser:focus { padding: 7px 9px; }
QPlainTextEdit#log { font-family: "SF Mono", "Cascadia Mono", "Consolas", "DejaVu Sans Mono", %(others)s, monospace; font-size: 13px; }

QCheckBox { spacing: 9px; min-height: %(tick_row)spx; }
QCheckBox::indicator { width: %(tick)spx; height: %(tick)spx; border: 1px solid %(line)s; border-radius: %(small)spx; background: %(see_box)s; }
QCheckBox::indicator:checked { background: %(accent)s; border-color: %(accent)s; image: url("%(check)s"); }
QCheckBox[keys="true"]::indicator:focus { border: 2px solid %(ink)s; }

QMenu { background: %(panel)s; border: 1px solid %(line)s; padding: 5px; }
QMenu::item { padding: %(menu)spx 26px %(menu)spx 12px; border-radius: %(small)spx; }
QMenu::item:selected { background: %(accent)s; color: %(on_accent)s; }
QMenu::item:disabled { color: %(faint)s; }
QMenu::icon { padding-left: 9px; }
QMenu::separator { height: 1px; background: %(hair)s; margin: 5px 10px; }

QTableView {
  background: %(see_card)s; border: none; border-radius: %(card)spx; gridline-color: transparent;
  selection-background-color: %(chosen)s; selection-color: %(chosen_text)s; alternate-background-color: transparent;
}
QTableView::item { padding: 6px 10px; border: none; }
QTableView::item:selected { background: %(chosen)s; color: %(chosen_text)s; }
QHeaderView { background: transparent; border: none; }
QHeaderView::section {
  background: transparent; color: %(soft)s; border: none; border-bottom: 1px solid %(hair)s;
  font-size: 12px; font-weight: 600; padding: 9px 10px 7px 13px;
}

QProgressBar { background: %(raised)s; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }
QProgressBar::chunk { background: %(accent)s; border-radius: 3px; }
QProgressBar#sky { background: rgba(255, 255, 255, 60); }
QProgressBar#sky::chunk { background: #FFFFFF; }

QSlider { min-height: 28px; background: transparent; }
QSlider::groove:horizontal { height: 4px; border-radius: 2px; background: %(raised)s; }
QSlider::sub-page:horizontal { background: %(accent)s; border-radius: 2px; }
QSlider::handle:horizontal { width: 18px; height: 18px; margin: -8px 0; border-radius: 10px; background: #FFFFFF; border: 1px solid %(line)s; }
QSlider[keys="true"]::handle:horizontal:focus { border: 2px solid %(ink)s; width: 16px; height: 16px; }
QSlider::handle:horizontal:disabled { background: %(faint)s; }
QSlider::sub-page:horizontal:disabled { background: %(line)s; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 2px 1px; }
QScrollBar::handle:vertical { background: %(line)s; border-radius: 4px; min-height: 36px; }
QScrollBar::handle:vertical:hover { background: %(faint)s; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 1px 2px; }
QScrollBar::handle:horizontal { background: %(line)s; border-radius: 4px; min-width: 36px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {
  background: none; border: none; width: 0; height: 0;
}
"""
