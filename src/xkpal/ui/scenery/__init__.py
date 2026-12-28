"""The landscapes behind the app. What the server is doing decides the sky, and the user decides everything else."""

from .moods import MOODS, mood
from .scenes import Scene, picture, scene, shade
from .stage import Stage

__all__ = ["MOODS", "Scene", "Stage", "mood", "picture", "scene", "shade"]
