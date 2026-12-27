"""What the app does by itself. Everything here is off until it is turned on."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QTimeEdit, QVBoxLayout, QWidget

from ...core import presets, text
from ...core.settings import WEEKDAYS
from ..forms import Choice, FeatureForm, Form, Lines, NoWheel, to_time
from ..widgets import Line, Page, button, label

if TYPE_CHECKING:
    from ..window import Window

NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
OFF = "Not set"


class Clock(NoWheel, QTimeEdit):
    pass


class Times(QWidget):
    """The times of day a restart happens."""

    def __init__(self, target, changed) -> None:
        super().__init__()
        self._target, self._changed = target, changed
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)
        self._draw()

    def _draw(self) -> None:
        from ..widgets import clear

        clear(self._layout)
        for index, moment in enumerate(self._target.times):
            field = Clock(to_time(moment))
            field.setDisplayFormat("h:mm AP")
            field.setKeyboardTracking(False)
            field.setAccessibleName(f"Restart time {index + 1}")
            field.setFixedWidth(112)
            field.timeChanged.connect(lambda time, index=index: self._set(index, time.toString("HH:mm")))
            self._layout.addWidget(field)
            if len(self._target.times) > 1:
                remove = button("Remove", lambda index=index: self._remove(index), "link")
                remove.setAccessibleName(f"Remove restart time {index + 1}")
                self._layout.addWidget(remove)
        if len(self._target.times) < 4:
            self._layout.addWidget(button("Add a time", self._add))
        self._layout.addStretch(1)

    def _set(self, index: int, value: str) -> None:
        self._target.times[index] = value
        self._changed()

    def _add(self) -> None:
        self._target.times.append("16:00")
        self._changed()
        self._draw()

    def _remove(self, index: int) -> None:
        del self._target.times[index]
        self._changed()
        self._draw()


class Automation(Page):
    def __init__(self, window: Window) -> None:
        super().__init__("Automation", "Parts that are off use no memory. Changes here save by themselves.")
        self.window_, self.engine, self.bridge = window, window.engine, window.bridge
        builders = (
            self._crash,
            self._backups,
            self._restarts,
            self._updates,
            self._memory,
            self._saves,
            self._sleep,
            self._messages,
            self._themes,
        )
        if self.engine.distant:
            builders = (self._messages,)
            self.add(label("Backups, restarts and updates have to be set up on the computer that runs the server.", "soft"))
        # Close together, so what is off reads as one short list.
        self.parts = QVBoxLayout()
        self.parts.setSpacing(10)
        self.body.addLayout(self.parts)
        for build in builders:
            build()
        self.finish()

    def _form(self, feature_id: str) -> Form:
        form = FeatureForm(self.bridge, feature_id)
        self.parts.addWidget(form)
        return form.inside

    def _crash(self) -> None:
        form, options = self._form("crash_restart"), self.engine.settings.crash
        form.number("Give up after", "Stops trying when the server keeps failing.", options, "max_restarts", "restarts")
        form.number("Within", "Only failures in this period count.", options, "window_minutes", "minutes")
        form.number(
            "Restart when it stops answering for",
            "Catches a server that is open but stuck.",
            options,
            "frozen_minutes",
            "minutes",
            zero="Never",
        )
        form.switch(
            "Also restart after a normal close",
            "For example, when an admin uses the shutdown command in the game.",
            options,
            "restart_after_clean_exit",
        )

    def _backups(self) -> None:
        form, options = self._form("backups"), self.engine.settings.backup
        form.number("Back up every", "", options, "every_minutes", "minutes")
        count, days = [], []

        def show(keep: str) -> None:
            for item in (*count, *days):
                item.setVisible(keep == "count")

        form.choice(
            "Keep",
            "The first choice keeps everything from today, then one a day, then one a week.",
            options,
            "keep",
            (("spread", "Fewer as they get older"), ("count", "The newest ones")),
            show,
        )
        count.append(form.number("How many", "", options, "keep_count", "backups").parentWidget())
        days.append(
            form.number(
                "Delete after", "The newest one is always kept.", options, "keep_days", "days", zero="Never"
            ).parentWidget()
        )
        show(options.keep)
        form.switch("Back up before every restart", "", options, "before_restart")
        form.switch("Only while the server is running", "A stopped world does not change.", options, "only_when_running")

    def _restarts(self) -> None:
        form, options = self._form("scheduled_restart"), self.engine.settings.restart
        daily: list[QWidget] = []
        hours: list[QWidget] = []

        def show(mode: str) -> None:
            for item in daily:
                item.setVisible(mode == "daily")
            for item in hours:
                item.setVisible(mode == "interval")

        form.choice("Restart", "", options, "mode", (("daily", "At set times"), ("interval", "Every few hours")), show)
        daily.append(form.add(Line("Times", "", Times(options, self.bridge.save_soon), stacked=True)))
        boxes = QWidget()
        layout = QHBoxLayout(boxes)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        for day in WEEKDAYS:
            box = QCheckBox(day)
            box.setAccessibleName(NAMES[WEEKDAYS.index(day)])
            box.setChecked(day in options.days)
            box.toggled.connect(lambda on, day=day: self._day(day, on))
            layout.addWidget(box)
        layout.addStretch(1)
        daily.append(form.add(Line("Days", "", boxes, stacked=True)))
        hours.append(form.number("Restart every", "", options, "every_hours", "hours").parentWidget())
        form.number(
            "Warn players", "They see a countdown in the game.", options, "warn_minutes", "minutes before", zero="No warning"
        )
        form.switch(
            "Wait until nobody is playing", "The restart happens once the server is empty.", options, "wait_until_empty"
        )
        show(options.mode)

    def _day(self, day: str, on: bool) -> None:
        options = self.engine.settings.restart
        options.days = [name for name in WEEKDAYS if (on if name == day else name in options.days)]
        self.bridge.save_soon()

    def _updates(self) -> None:
        form, options = self._form("server_updates"), self.engine.settings.server_update
        form.switch(
            "Install by itself",
            "When this is off, you are told about an update and choose when to install it.",
            options,
            "install",
        )
        form.number("Check every", "", options, "check_hours", "hours")
        form.number("Warn players", "", options, "warn_minutes", "minutes before", zero="No warning")
        self.build = label("", "soft")
        form.add_row(self.build, button("Check now", self._check), joined=False)

    def _check(self) -> None:
        updates = self.engine.features.get("server_updates")
        if updates is None:
            self.window_.say("Still turning on. Try again in a moment.")
            return
        self.bridge.run(updates.check_now, lambda _: self.refresh(), said="Asked Steam for the newest version.")

    def _memory(self) -> None:
        form, options = self._form("memory_guard"), self.engine.settings.memory
        form.number("Limit", "Palworld needs at least 8 GB, and 16 GB is better.", options, "limit_gb", "GB")
        form.number("Only after it stays above for", "", options, "minutes", "minutes")
        form.number("Warn players", "", options, "warn_minutes", "minutes before", zero="No warning")

    def _saves(self) -> None:
        form, options = self._form("save_watch"), self.engine.settings.save_watch
        form.number("Tell me after", "", options, "minutes", "minutes without a save")
        form.switch("Restart the server too", "Anything since the last good save is lost.", options, "restart")

    def _sleep(self) -> None:
        form, options = self._form("sleep"), self.engine.settings.sleep
        form.number("Close after it is empty for", "", options, "minutes", "minutes")
        form.switch(
            "Wake it when someone tries to join",
            "Their first try fails while the server starts. They can join about a minute later.",
            options,
            "wake_on_join",
        )

    def _messages(self) -> None:
        form, options = self._form("messages"), self.engine.settings.messages
        form.text(
            "Welcome",
            "Leave it empty for no welcome. {name} becomes the player's name.",
            options,
            "welcome",
            wide=True,
            limit=200,
        )
        lines = Lines(options.lines, "Message", lambda new: self._lines(options, "lines", new), "Add a message")
        form.add(Line("Repeat these", "One at a time, in order, while someone is playing.", lines, stacked=True))
        form.number("One message every", "", options, "every_minutes", "minutes")
        if self.engine.distant:
            return
        commands = Lines(options.commands, "Command", lambda new: self._lines(options, "commands", new), "Add a command")
        form.add(
            Line("Run these commands", "They need RCON, which is under World settings, Network.", commands, stacked=True)
        )
        form.number("Run them every", "", options, "command_minutes", "minutes")

    def _lines(self, target, name: str, new: list[str]) -> None:
        if getattr(target, name) != new:
            setattr(target, name, new)
            self.bridge.save_soon()

    def _themes(self) -> None:
        form = self._form("theme_days")
        form.add(
            label("A theme starts and ends with the first restart of the day, so turn on scheduled restarts too.", "soft")
        )
        chosen = self.engine.settings.themes
        found = [item.name for item in (*presets.BUILT_IN, *presets.saved(self.engine.paths.presets))]
        for day, name in zip(WEEKDAYS, NAMES, strict=True):
            box = Choice()
            box.addItem(OFF, "")
            for preset in found:
                box.addItem(preset, preset)
            if chosen.get(day) and chosen[day] not in found:
                box.addItem(f"{chosen[day]} (deleted)", chosen[day])
            box.setCurrentIndex(max(0, box.findData(chosen.get(day, ""))))
            box.setMinimumWidth(200)
            box.currentIndexChanged.connect(lambda _, day=day, box=box: self._theme(day, box.currentData()))
            form.add(Line(name, "", box))

    def _theme(self, day: str, preset: str) -> None:
        if preset:
            self.engine.settings.themes[day] = preset
        else:
            self.engine.settings.themes.pop(day, None)
        self.bridge.save_soon()

    def refresh(self) -> None:
        if self.engine.distant:
            return
        updates = self.engine.features.get("server_updates")
        if updates is None or updates.checked_at is None:
            words = "Not checked yet."
        elif updates.available:
            words = f"Build {updates.available} is out. You have not installed it yet."
        else:
            words = f"Up to date. Last checked {text.when(updates.checked_at)}."
        self.build.setText(words)


create = Automation
