"""Finds and fixes what is wrong with the settings files, and sets how fast the server runs."""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ...core import doctor, presets, text, tuning
from ...core.layout import WINDOWS
from ..forms import Choice, Form
from ..widgets import EDGE, Ask, Banner, Group, Line, Page, Panel, Switch, Table, Tile, button, label, row

if TYPE_CHECKING:
    from ..window import Window


def words_for(rate: int) -> str:
    if rate in (0, tuning.NORMAL):
        return f"{tuning.NORMAL} (the server's own)" if rate == 0 else f"{rate} (written down)"
    return str(rate)


class Verdict(QWidget):
    """The answer in one line, with the button that deals with it."""

    def __init__(self, fix: Callable[[], object], again: Callable[[], object]) -> None:
        super().__init__()
        across = QHBoxLayout(self)
        across.setContentsMargins(*EDGE)
        across.setSpacing(14)
        self.tile = Tile("search", "gray", 36)
        across.addWidget(self.tile)
        words = QVBoxLayout()
        words.setSpacing(1)
        self.title, self.help = label("Looking", "name"), label("", "soft")
        words.addWidget(self.title)
        words.addWidget(self.help)
        across.addLayout(words, 1)
        across.addWidget(button("Check again", again))
        self.fix = button("Fix all", fix, "primary")
        across.addWidget(self.fix)

    def show_for(self, wrong: int, advice: int) -> None:
        # A single problem has its own button already.
        self.fix.setVisible(wrong > 1)
        if wrong:
            self.tile.show_as("circle-alert", "orange")
            self.title.setText(f"{text.count(wrong, 'thing')} to fix")
            self.help.setText("Your old file is kept beside the new one.")
        else:
            self.tile.show_as("circle-check", "green")
            self.title.setText("The server can read all of your settings")
            self.help.setText("There are suggestions below." if advice else "There is nothing to fix.")


class TuneUp(Page):
    def __init__(self, window: Window) -> None:
        super().__init__("Tune-up", "Fix settings that do not work, and choose how fast the server runs.")
        self.window_, self.engine, self.bridge = window, window.engine, window.bridge
        self.findings: list[doctor.Finding] = []
        self._shown: tuple[object, ...] = ()
        self._speeds: tuple[object, ...] = ()

        self.banner = Banner()
        self.add(self.banner)
        self.check = Group("Settings check")
        self.verdict = Verdict(self._fix_all, self._look)
        self.check.add(self.verdict)
        self.wrong = Panel(plain=True)
        self.check.add(self.wrong, joined=True)
        self.add(self.check)
        self.advice = Group("Suggestions", "These can be on purpose, so nothing here changes by itself.")
        self.tips = Panel(plain=True)
        self.advice.add(self.tips)
        self.add(self.advice)

        launch = self.engine.settings.server.launch
        speed = Form(self.bridge, "Server speed")
        self.rate = Choice()
        self.rate.setMinimumWidth(200)
        self.rate.currentIndexChanged.connect(lambda _: self._change(tick_rate=self.rate.currentData()))
        speed.add(
            Line(
                "Ticks each second",
                "How often the server works out the world. 120 can feel smoother, but it needed almost twice the processor "
                "time when it was measured, and it does not cure rubber-banding.",
                self.rate,
            )
        )
        self.data = Switch("Allow more data for each player")
        self.data.toggled.connect(lambda on: self._change(raised_data=on))
        speed.add(
            Line(
                "Allow more data for each player",
                "Some hosts suggest it for rubber-banding while the server's speed stays near 60. Nobody has published "
                "numbers for it, so change this alone and compare.",
                self.data,
            )
        )
        inside = Form(self.bridge, plain=True)

        def flags(on: bool) -> None:
            inside.setVisible(on)
            self._look()

        speed.switch(
            "Use the multithreading options",
            "These helped older versions. Since 1.0, Pocketpair says leaving them out may run better.",
            launch,
            "performance_flags",
            flags,
        )
        inside.number("Worker threads", "", launch, "worker_threads", zero="Automatic")
        inside.setVisible(launch.performance_flags)
        speed.add(inside, joined=True)
        if WINDOWS:
            speed.choice(
                "Priority",
                "How much Windows favors the server over other programs.",
                launch,
                "priority",
                (("normal", "Normal"), ("above", "Above normal"), ("high", "High")),
            )
        speed.number("Processor cores", f"This PC has {os.cpu_count()}.", launch, "cores", zero="All of them")
        smoother = next(item for item in presets.BUILT_IN if item.name == "Smoother")
        speed.add(
            Line(
                "Give the server less to do",
                f"{smoother.help} You can look the settings over before you save them.",
                button("Fill it in", lambda: self._use(smoother)),
            )
        )
        self.add(speed)

        self.log = Group(
            "What each speed did on this PC",
            "Averages from while people played, without the first minutes after a start. Try one speed for an evening, then "
            "another.",
        )
        self.table = Table(
            [
                ("Ticks each second", lambda s: str(s.tick_rate), lambda s: s.tick_rate),
                ("Speed reached", lambda s: f"{s.fps:.0f}", lambda s: s.fps),
                ("Processor", lambda s: f"{s.cpu:.0f}%", lambda s: s.cpu),
                ("Players", lambda s: f"{s.players:.1f}", lambda s: s.players),
                ("Measured for", lambda s: text.duration(s.hours * 3600), lambda s: s.hours),
            ],
            "Nothing measured yet. Numbers appear here after someone has played for a few minutes.",
            icon="gauge",
            name="What each speed did",
        )
        self.log.add(self.table)
        self.over = button("Start over", self._forget)
        self.log.outer.addSpacing(6)
        self.log.outer.addLayout(row(self.over, 1))
        self.add(self.log)
        self.finish()
        self._show_speed()

    def shown(self) -> None:
        self._look()

    # The check

    def _look(self) -> None:
        if self.engine.world is not None:
            self.bridge.run(self.engine.check_settings, self._show)

    def _show(self, findings: list[doctor.Finding]) -> None:
        self.findings = findings
        for panel, advice, action in ((self.wrong, False, "Fix"), (self.tips, True, "Change it")):
            panel.empty()
            items = [item for item in findings if item.advice is advice]
            for index, item in enumerate(items):
                go = button(action, lambda item=item: self._fix([item]))
                go.setAccessibleName(f"{action}: {item.title}")
                panel.add(Line(item.title, item.text, go), joined=advice and not index)
            panel.setVisible(bool(items))
        wrong = sum(not item.advice for item in findings)
        self.verdict.show_for(wrong, len(findings) - wrong)
        self.advice.setVisible(wrong < len(findings))
        self._show_speed()

    def _fix_all(self) -> None:
        self._fix([item for item in self.findings if not item.advice])

    def _fix(self, items: list[doctor.Finding]) -> None:
        # The world's own settings file can only be set aside while the server is closed.
        if any(item.world is not None for item in items) and self.window_.latest.running:
            online = len(self.window_.latest.players)
            who = f" {text.count(online, 'player')} will be disconnected." if online else ""
            if not Ask.sure(
                self.window_,
                "Restart the server?",
                f"This fix closes the server and starts it again.{who}",
                "Fix and restart",
            ):
                return

        def done(now: bool) -> None:
            self.window_.say("Fixed." if now else "Ready. It is put in place at the next restart.", "good")
            # The switches on this page may be what changed.
            self.window_.reload() if any(item.start for item in items) else self._look()

        self.bridge.run(lambda: self.engine.fix_settings(items), done)

    # Speed

    def _show_speed(self) -> None:
        engine = self.engine.tuning
        if engine is None:
            return
        wanted = engine.wanted()
        for item in (self.rate, self.data):
            item.blockSignals(True)
        rates = sorted({*tuning.RATES, wanted.tick_rate, 0} - ({tuning.NORMAL} - {wanted.tick_rate}))
        rates.sort(key=lambda rate: rate or tuning.NORMAL - 0.5)
        if [self.rate.itemData(index) for index in range(self.rate.count())] != rates:
            self.rate.clear()
            for rate in rates:
                self.rate.addItem(words_for(rate), rate)
        self.rate.setCurrentIndex(self.rate.findData(wanted.tick_rate))
        self.data.setChecked(wanted.raised_data)
        self.data.place = float(wanted.raised_data)
        for item in (self.rate, self.data):
            item.blockSignals(False)

    def _change(self, **changes: object) -> None:
        def done(now: bool) -> None:
            self.window_.say("Saved." if now else "Saved. It takes effect at the next restart.", "good")
            self._look()

        self.bridge.run(lambda: self.engine.change_tuning(changes), done, ended=self._show_speed)

    def _use(self, preset: presets.Preset) -> None:
        self.window_.open("world")
        self.window_.page.use(preset)

    def _forget(self) -> None:
        self.engine.speeds.clear()
        self.refresh()

    def refresh(self) -> None:
        now = self.window_.latest
        waiting = now.settings_waiting if now.running else 0
        if waiting:
            self.banner.show_for(
                f"{text.count(waiting, 'setting')} will change at the next restart.",
                ("Restart now", lambda: self.bridge.attempt(self.engine.restart_server)),
            )
        else:
            self.banner.hide()
        # The files are read again when the server starts, stops or takes its waiting changes.
        state = (now.running, waiting, now.state)
        if state != self._shown:
            self._shown = state
            self._look()
        rows = self.engine.speeds.rows()
        seen = tuple((speed.tick_rate, speed.readings) for speed in rows)
        if seen != self._speeds or not seen:
            self._speeds = seen
            self.table.fill(rows)
            self.over.setVisible(bool(rows))


create = TuneUp
