"""Different world settings on chosen days, put back the day after. Takes effect at the next restart."""

from __future__ import annotations

from datetime import datetime

from .. import catalog, presets
from ..engine import PROBLEMS, Busy, Engine
from ..events import Kind
from ..features import BaseRuntime
from ..files import read_json, write_json
from ..settings import WEEKDAYS


class Themes(BaseRuntime):
    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)
        self._file = engine.paths.root / "theme-day.json"
        saved = read_json(self._file)
        saved = saved if isinstance(saved, dict) else {}
        self.current = str(saved.get("theme") or "")
        self._before: dict[str, str] = dict(saved.get("before") or {})

    def tick(self, now: float) -> None:
        if self.engine.world is None or self.engine.busy:
            return
        today = WEEKDAYS[datetime.fromtimestamp(now).weekday()]
        wanted = self.engine.settings.themes.get(today, "")
        if wanted != self.current:
            self._switch(wanted)

    def _switch(self, name: str) -> None:
        engine = self.engine
        assert engine.world is not None
        values: dict[str, str] = {}
        if name:
            found = [item for item in (*presets.BUILT_IN, *presets.saved(engine.paths.presets)) if item.name == name]
            if not found:
                engine.report_problem("Theme day skipped", f"There is no preset called {name}.")
            else:
                values = dict(found[0].values)
        normal = {**engine.world.raw(), **self._before}
        before = {
            key: normal[key]
            for key, value in values.items()
            if key in normal and not catalog.same(catalog.BY_KEY[key], normal[key], value)
        }
        try:
            changes = {**self._before, **{key: values[key] for key in before}}
            now = engine.change_world_settings(changes) if changes else True
        except (Busy, *PROBLEMS):
            return
        self.current, self._before = name, before
        write_json(self._file, {"theme": name, "before": before})
        if changes:
            title = f"Theme day: {name}" if name else "Theme day over"
            engine.announce_event(Kind.NOTE, title, "" if now else "The settings change at the next restart.")

    def stop(self) -> None:
        # Turned off, not just closing the app.
        if self.current and not self.engine.settings.features.get("theme_days"):
            self._switch("")


def create(engine: Engine) -> Themes:
    return Themes(engine)
