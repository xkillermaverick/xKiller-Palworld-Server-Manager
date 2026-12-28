"""Puts each landscape together: its sky, what stands in it, and what moves through it.

A scene is a list of sheets from far to near. `scene` builds it, `picture` gives one that stands still.
A new landscape is a function here, a name in `core/skin.py`, and nothing else.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient

from . import bits, shapes
from .layers import SPARE, Sheet, sheet, soft_sheet
from .moods import BRIGHT, DEEP, MOODS, Mood

CLEAR = QColor(0, 0, 0, 0)
# The color of the ground in each landscape, and how much of it the hills take on.
SOIL = {
    "hills": ("#2F9F5B", 0.4),
    "snow": ("#DCEBFA", 0.46),
    "desert": ("#D8894A", 0.56),
    "volcano": ("#7A2B22", 0.36),
    "aurora": ("#BCD3EE", 0.2),
    "sea": ("#1F7F8C", 0.22),
}


@dataclass(slots=True)
class Flying:
    """What flies through a part of the scene, by its name in `bits.ALL`."""

    strWhat: str
    recArea: QRectF


@dataclass(slots=True)
class Scene:
    """One landscape, ready to be painted at any moment."""

    strLandscape: str
    objLook: Mood
    intWide: int
    intHigh: int
    dblRatio: float
    intPlayers: int = 0
    strAccent: str = "#0A84FF"
    lstLayers: list[Sheet | Flying] = field(default_factory=list)

    @property
    def small(self) -> bool:
        """Says if it is one of the little pictures, where only the large shapes count."""
        return self.intHigh < 150

    @property
    def area(self) -> QRectF:
        """The whole picture."""
        return QRectF(0, 0, self.intWide, self.intHigh)

    @property
    def rise(self) -> float:
        """How high the hills are."""
        return min(self.intHigh * 0.2, 46) if self.intHigh <= 320 else self.intHigh * 0.12

    @property
    def ground(self) -> float:
        """Where the near hill is."""
        return self.intHigh - (6 if self.small else 26)

    @property
    def tall(self) -> float:
        """The height that a mountain or the tree is measured by. In a whole window they do not grow without end."""
        return min(self.intHigh, 460)

    def tint(self, dblNear: float) -> QColor:
        """The color of a hill, paler when it is further away."""
        strSoil, dblShare = SOIL[self.strLandscape]
        clrPlain = shapes.blend(QColor(self.objLook.strFar), QColor(self.objLook.strNear), dblNear)
        clrSoil = shapes.blend(clrPlain, QColor(strSoil), dblShare * (1 if self.objLook.blnLights else 0.35))
        return shapes.blend(clrSoil, QColor("#FFFFFF"), self.objLook.dblMist) if self.objLook.dblMist else clrSoil

    def band(self, dblTop: float, dblBottom: float | None = None) -> QRectF:
        """A strip from edge to edge, with some to spare at the sides."""
        dblEnd = self.intHigh + 6 if dblBottom is None else dblBottom
        return QRectF(-SPARE, dblTop, self.intWide + 2 * SPARE, max(1.0, dblEnd - dblTop))

    def add(self, objLayer: Sheet | Flying) -> None:
        """Puts something in front of what is there."""
        self.lstLayers.append(objLayer)

    def paint(self, pntCanvas: QPainter, dblTime: float = 0.0, posLook: QPointF | None = None, blnBits: bool = True) -> None:
        """Paints the scene as it is at this moment."""
        posPointer = posLook or QPointF()
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        pntCanvas.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for objLayer in self.lstLayers:
            if isinstance(objLayer, Sheet):
                objLayer.paint(pntCanvas, dblTime, posPointer)
            elif blnBits:
                pntCanvas.setPen(Qt.PenStyle.NoPen)
                bits.ALL[objLayer.strWhat](pntCanvas, objLayer.recArea, dblTime)


# The sky

STORMS = tuple(dicMoods["storm"] for dicMoods in (MOODS, DEEP, BRIGHT))
EVENINGS = tuple(dicMoods["evening"] for dicMoods in (MOODS, DEEP, BRIGHT))


def _fade(posAt: QPointF, dblReach: float, clrShade: QColor, *tupSteps: tuple[float, int]) -> QRadialGradient:
    """A light that gets weaker towards its edge."""
    brsFade = QRadialGradient(posAt, dblReach)
    for dblPlace, intStrength in tupSteps:
        clrStep = QColor(clrShade)
        clrStep.setAlpha(intStrength)
        brsFade.setColorAt(dblPlace, clrStep)
    return brsFade


def _stars(pntCanvas: QPainter, recArea: QRectF, intCount: int, dblStrength: float, dblSeed: float = 0.0) -> None:
    """Many small stars, always at the same places."""
    for intIndex in range(intCount):
        dblBright = 0.35 + 0.65 * bits.share(intIndex, 0.5698402909)
        posAt = QPointF(
            recArea.left() + (bits.share(intIndex, 0.6180339887) + dblSeed) % 1 * recArea.width(),
            recArea.top() + bits.share(intIndex, 0.7548776662) ** 1.3 * recArea.height(),
        )
        pntCanvas.setBrush(QColor(255, 255, 255, round(210 * dblStrength * dblBright)))
        pntCanvas.drawEllipse(posAt, 0.5 + 0.7 * dblBright, 0.5 + 0.7 * dblBright)


def _light(objScene: Scene, dblFloor: float) -> QPointF:
    """Where the sun or the moon stands."""
    objLook, intWide = objScene.objLook, objScene.intWide
    if objLook.dblSun:
        return QPointF(intWide - max(250, intWide * 0.38), dblFloor - objLook.dblSun * dblFloor * 0.95)
    return QPointF(intWide - max(90, intWide * 0.1), objScene.intHigh * 0.3)


def _sky(objScene: Scene, dblFloor: float) -> QPointF:
    """The sky with its stars and its light, all on one sheet, as they are too far away to move. Gives the light's place."""
    objLook, recAll = objScene.objLook, objScene.area
    posLight = _light(objScene, dblFloor)

    def draw(pntCanvas: QPainter) -> None:
        """Draws the sky from top to bottom."""
        brsFill = QLinearGradient(0, 0, 0, dblFloor)
        for dblPlace, strShade in zip((0.0, 0.5, 1.0), objLook.tupSky, strict=True):
            brsFill.setColorAt(dblPlace, QColor(strShade))
        pntCanvas.fillRect(recAll, brsFill)
        if objLook.dblStars:
            intCount = round(min(320, 110 * max(1.0, recAll.height() / 300)))
            _stars(pntCanvas, QRectF(0, 0, recAll.width(), dblFloor * 0.8), intCount, objLook.dblStars)
        if objLook.strGlow:
            dblReach = min(recAll.height(), 520) * (1.5 if objLook.dblSun else 0.9)
            pntCanvas.fillRect(recAll, _fade(posLight, dblReach, QColor(objLook.strGlow), (0, 150), (0.25, 70), (1, 0)))
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        dblSize = 13.0 if objScene.small else 21.0
        if objLook.dblSun:
            pntCanvas.setBrush(QColor(objLook.strGlow).lighter(106))
            pntCanvas.drawEllipse(posLight, dblSize, dblSize)
        elif objLook.blnMoon and not objScene.small:
            shpMoon, shpBite = QPainterPath(), QPainterPath()
            shpMoon.addEllipse(posLight, dblSize * 0.86, dblSize * 0.86)
            shpBite.addEllipse(posLight + QPointF(-dblSize * 0.42, -dblSize * 0.2), dblSize * 0.78, dblSize * 0.78)
            pntCanvas.setBrush(QColor("#EEF2FF"))
            pntCanvas.drawPath(shpMoon.subtracted(shpBite))

    objScene.add(sheet(recAll, objScene.dblRatio, draw))
    if objLook.dblStars > 0.3 and not objScene.small:
        objScene.add(Flying("twinkle", QRectF(0, 0, recAll.width(), dblFloor)))
        objScene.add(Flying("falling_star", QRectF(0, 0, recAll.width(), dblFloor)))
    return posLight


def _clouds(objScene: Scene) -> None:
    """Clouds, each on its own sheet, so that each has its own speed."""
    objLook, intWide = objScene.objLook, objScene.intWide
    if not objLook.strClouds:
        return
    blnHeavy = objLook in STORMS
    # The middle across and down and the width as shares of the picture, and the speed in dots per second.
    tupSpots = (
        ((0.3, 0.1, 0.62, 4.0), (0.72, 0.16, 0.7, 6.0), (1.05, 0.08, 0.58, 8.0))
        if blnHeavy
        else ((0.68, 0.17, 0.46, 2.6), (0.24, 0.09, 0.3, 1.8), (0.98, 0.3, 0.36, 3.8))
    )
    clrShade = QColor(objLook.strClouds)
    clrShade.setAlpha(64 if blnHeavy else 46)
    for intCloud, (dblX, dblY, dblPart, dblSpeed) in enumerate(tupSpots[: 2 if objScene.small and not blnHeavy else 3]):
        dblWide = dblPart * intWide
        dblHigh = objScene.intHigh * 0.24 if blnHeavy else min(dblWide * 0.16, objScene.intHigh * 0.2)
        recPlace = QRectF(dblX * intWide - dblWide / 2, dblY * objScene.intHigh - dblHigh / 2, dblWide, dblHigh)
        objScene.add(
            soft_sheet(
                recPlace,
                lambda pntCanvas, recPlace=recPlace, intCloud=intCloud: shapes.cloud(
                    pntCanvas, recPlace, 11 * intCloud + 3, clrShade, blnHeavy=blnHeavy
                ),
                intLess=3,
                dblDrift=dblSpeed,
                dblRound=intWide + recPlace.width(),
                dblNear=0.12,
            )
        )


# Land


def _hill(objScene: Scene, dblBase: float, dblRise: float, dblSeed: float, clrShade: QColor, dblNear: float) -> QPainterPath:
    """One line of hills from edge to edge."""
    shpHill = shapes.ridge(objScene.intWide + 2 * SPARE, dblBase, dblRise, dblSeed).translated(-SPARE, 0)

    def draw(pntCanvas: QPainter) -> None:
        """Fills the shape."""
        pntCanvas.setBrush(clrShade)
        pntCanvas.drawPath(shpHill)
        # Whatever is below the hill belongs to it.
        pntCanvas.drawRect(objScene.band(dblBase + dblRise * 2))

    objScene.add(sheet(objScene.band(dblBase - dblRise * 1.1), objScene.dblRatio, draw, dblNear=dblNear))
    return shpHill


def _landmark(objScene: Scene, dblBase: float) -> None:
    """What the landscape is known for: the tree, the mountains, the rocks or the volcano."""
    objLook, intWide, dblTall, blnSmall = objScene.objLook, objScene.intWide, objScene.tall, objScene.small
    blnLit = objLook.blnLights
    clrSnow = shapes.blend(objScene.tint(0.1), QColor("#FFFFFF"), 0.62 if blnLit else 0.25)
    dblAcross = intWide * 0.5 if blnSmall else intWide - max(150, intWide * 0.2)

    def draw(pntCanvas: QPainter) -> None:
        """Draws the one that belongs here."""
        match objScene.strLandscape:
            case "snow" | "aurora":
                shapes.peaks(pntCanvas, intWide, dblBase, dblTall, objScene.tint(0.3), clrSnow, blnSmall)
            case "desert":
                shapes.mesas(pntCanvas, intWide, dblBase, dblTall, objScene.tint(0.32), blnSmall)
            case "volcano":
                shapes.volcano(pntCanvas, intWide, dblBase, dblTall, objScene.tint(0.4), blnLit, blnSmall)
            case _:
                posFoot = QPointF(dblAcross, dblBase - objScene.rise * 0.6)
                shapes.tree(pntCanvas, posFoot, dblTall * (0.62 if blnSmall else 0.66), objScene.tint(0.28))

    dblTop = max(-6.0, dblBase - dblTall * 1.05)
    objScene.add(sheet(objScene.band(dblTop, dblBase + dblTall * 0.12), objScene.dblRatio, draw, dblNear=0.3))


def _land(objScene: Scene) -> None:
    """Three lines of hills, what stands behind them, and the camp in front."""
    dblGround, dblRise = objScene.ground, objScene.rise
    _sky(objScene, objScene.intHigh)
    if objScene.strLandscape == "aurora":
        _curtains(objScene)
    _clouds(objScene)
    _hill(objScene, dblGround - dblRise * 0.9, dblRise * 1.1, 1.0, objScene.tint(0.0), 0.18)
    _landmark(objScene, dblGround - dblRise * 0.6)
    _hill(objScene, dblGround - dblRise * 0.25, dblRise * 0.95, 3.4, objScene.tint(0.5), 0.55)
    shpFront = _hill(objScene, dblGround + dblRise * 0.35, dblRise * 0.8, 5.1, objScene.tint(1.0), 1.0)
    if objScene.small:
        return
    dblTop = dblGround - dblRise - 40
    objScene.add(
        sheet(
            objScene.band(dblTop, dblGround + 20),
            objScene.dblRatio,
            lambda pntCanvas: shapes.camp(
                pntCanvas, shpFront, objScene.intWide, objScene.objLook, objScene.tint(1.0), objScene.intPlayers
            ),
            dblNear=1.0,
        )
    )
    _weather(objScene)


def _weather(objScene: Scene) -> None:
    """What the air is full of in this landscape."""
    objLook, recAll = objScene.objLook, objScene.area
    if objLook in STORMS:
        objScene.add(Flying("snow" if objScene.strLandscape in ("snow", "aurora") else "rain", recAll))
        return
    match objScene.strLandscape:
        case "snow":
            objScene.add(Flying("snow", recAll))
        case "desert":
            objScene.add(Flying("dust", recAll))
        case "volcano" if objLook.blnLights:
            objScene.add(Flying("sparks", QRectF(recAll.width() * 0.45, 0, recAll.width() * 0.55, recAll.height())))
        case "hills" if objLook.dblStars or objLook in EVENINGS:
            objScene.add(Flying("fireflies", recAll))


def _curtains(objScene: Scene) -> None:
    """Northern lights: three curtains of light that sway and fade against each other."""
    recAll = objScene.area
    # The colors at the foot and at the top, how far down they hang, and where they start.
    for intIndex, (strFoot, strTop, dblFoot, dblSeed) in enumerate(
        (("#4DFFB0", "#7A5CFF", 0.5, 0.4), ("#39E6C8", "#4E7BFF", 0.62, 2.2), ("#8CFF9E", "#D35CFF", 0.4, 4.1))
    ):

        def draw(pntCanvas: QPainter, strFoot=strFoot, strTop=strTop, dblFoot=dblFoot, dblSeed=dblSeed) -> None:
            """Draws thin upright strips along a wave."""
            dblX = -float(SPARE)
            while dblX < recAll.width() + SPARE:
                dblAt = dblX / 120 + dblSeed
                dblLow = recAll.height() * (dblFoot + 0.1 * math.sin(dblAt * 0.9) + 0.035 * math.sin(dblAt * 2.7))
                dblLong = recAll.height() * (0.34 + 0.08 * math.sin(dblAt * 1.7))
                dblStrong = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(dblAt * 1.15 + dblSeed)) * (0.7 + 0.3 * math.sin(dblAt * 7))
                brsStrip = QLinearGradient(0, dblLow, 0, dblLow - dblLong)
                clrFoot, clrTop = QColor(strFoot), QColor(strTop)
                clrFoot.setAlpha(round(150 * dblStrong))
                clrTop.setAlpha(round(70 * dblStrong))
                for dblPlace, clrStep in ((0.0, CLEAR), (0.1, clrFoot), (0.5, clrTop), (1.0, CLEAR)):
                    brsStrip.setColorAt(dblPlace, clrStep)
                pntCanvas.fillRect(QRectF(dblX, dblLow - dblLong, 5, dblLong), brsStrip)
                dblX += 5

        objScene.add(
            soft_sheet(
                objScene.band(-6, recAll.height() * 0.8),
                draw,
                4,
                dblSway=10 + 3 * intIndex,
                dblPeriod=17 + 6 * intIndex,
                dblPulse=0.55,
                dblStart=intIndex * 2.1,
                dblNear=0.1,
            )
        )


# Water


def _sea(objScene: Scene) -> None:
    """The sea with an island. Lights float on it, one for each player."""
    recAll, objLook = objScene.area, objScene.objLook
    dblLine = recAll.height() * (0.7 if objScene.small else 0.6)
    posLight = _sky(objScene, dblLine)
    _clouds(objScene)
    recWater = QRectF(0, dblLine, recAll.width(), recAll.height() - dblLine)

    def water(pntCanvas: QPainter) -> None:
        """The water, darker towards the shore."""
        brsWater = QLinearGradient(0, dblLine, 0, recAll.height())
        brsWater.setColorAt(0, shapes.blend(objScene.tint(0.0), QColor(objLook.tupSky[2]), 0.35))
        brsWater.setColorAt(1, objScene.tint(1.0))
        pntCanvas.fillRect(recWater, brsWater)
        if objLook.strGlow:
            pntCanvas.setClipRect(recWater)
            posShine = QPointF(posLight.x(), dblLine)
            pntCanvas.fillRect(recWater, _fade(posShine, recWater.height() * 1.6, QColor(objLook.strGlow), (0, 130), (1, 0)))

    objScene.add(sheet(recWater, objScene.dblRatio, water))
    dblTall = objScene.tall * 0.5
    posIsland = QPointF(
        recAll.width() * 0.5 if objScene.small else recAll.width() - max(130, recAll.width() * 0.15), dblLine
    )

    def island(pntCanvas: QPainter) -> None:
        """A flat hill with the tree on it."""
        shapes.tree(pntCanvas, posIsland + QPointF(0, -dblTall * 0.1), dblTall, objScene.tint(0.4))
        shpHill = QPainterPath(posIsland + QPointF(-dblTall * 0.95, 1))
        shpHill.cubicTo(
            posIsland + QPointF(-dblTall * 0.4, -dblTall * 0.24),
            posIsland + QPointF(dblTall * 0.4, -dblTall * 0.24),
            posIsland + QPointF(dblTall * 1.1, 1),
        )
        pntCanvas.setBrush(objScene.tint(0.62))
        pntCanvas.drawPath(shpHill)

    recIsland = QRectF(posIsland.x() - dblTall * 1.15, dblLine - dblTall * 1.15, dblTall * 2.4, dblTall * 1.15 + 2)
    objScene.add(sheet(recIsland, objScene.dblRatio, island, dblNear=0.2))
    if not objScene.small and objLook.strGlow:
        objScene.add(Flying("glints", QRectF(posLight.x() - 200, dblLine + 3, 400, recWater.height() - 6)))
    for intIndex, (dblDown, dblNear) in enumerate(((0.3, 0.5), (0.58, 0.75), (0.86, 1.0))):
        dblAt = dblLine + recWater.height() * dblDown
        dblWave = 3 + 5 * dblDown
        shpWave = shapes.ridge(recAll.width() + 2 * SPARE + 60, dblAt, dblWave, 1.7 * intIndex + 2).translated(
            -SPARE - 30, 0
        )
        clrWave = objScene.tint(0.45 + 0.55 * dblDown)
        clrWave.setAlpha(150)

        def wave(pntCanvas: QPainter, shpWave=shpWave, clrWave=clrWave, dblAt=dblAt, dblWave=dblWave) -> None:
            """One swell and the water below it."""
            pntCanvas.setBrush(clrWave)
            pntCanvas.drawPath(shpWave)
            pntCanvas.drawRect(QRectF(-SPARE - 30, dblAt + dblWave * 2.9, recAll.width() + 2 * SPARE + 60, recAll.height()))
            pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
            pntCanvas.setPen(QPen(QColor(255, 255, 255, 34), 1))
            pntCanvas.drawPath(shpWave)

        recWave = QRectF(
            -SPARE - 30, dblAt - dblWave - 2, recAll.width() + 2 * SPARE + 60, recAll.height() - dblAt + dblWave + 8
        )
        dicMove = {
            "dblSway": 9.0 + 5 * intIndex,
            "dblRise": 1.4,
            "dblPeriod": 8.0 + 1.7 * intIndex,
            "dblStart": intIndex * 1.9,
        }
        objScene.add(sheet(recWave, objScene.dblRatio, wave, dblNear=dblNear, **dicMove))
    if not objScene.small:
        _floating(objScene, dblLine + recWater.height() * 0.5)
        _weather(objScene)


def _floating(objScene: Scene, dblAt: float) -> None:
    """A light on the water for each player."""
    if not objScene.objLook.blnLights:
        return
    for intIndex in range(min(objScene.intPlayers, 32)):
        posAt = QPointF(objScene.intWide - 60 - intIndex * 21, dblAt + (intIndex * 13) % 22)

        def draw(pntCanvas: QPainter, posAt=posAt) -> None:
            """A paper lantern and its light."""
            pntCanvas.setBrush(_fade(posAt, 11, QColor(255, 205, 110), (0, 190), (1, 0)))
            pntCanvas.drawEllipse(posAt, 11, 11)
            pntCanvas.setBrush(QColor("#FFE9B8"))
            pntCanvas.drawRoundedRect(QRectF(posAt.x() - 2.6, posAt.y() - 3.4, 5.2, 5.6), 1.4, 1.4)

        recPlace = QRectF(posAt.x() - 12, posAt.y() - 12, 24, 24)
        dicMove = {"dblSway": 3.0, "dblRise": 2.0, "dblPeriod": 5.0 + intIndex % 4, "dblStart": intIndex * 0.9}
        objScene.add(sheet(recPlace, objScene.dblRatio, draw, dblNear=0.8, **dicMove))


# Space and light


def _space(objScene: Scene) -> None:
    """A planet between stars that lie at three depths."""
    recAll, blnLit = objScene.area, objScene.objLook.blnLights
    dblStrong = 1.0 if blnLit else 0.55
    dblStars = 0.5 if objScene.objLook.blnBehind else 1.0

    def deep(pntCanvas: QPainter) -> None:
        """The dark, with clouds of gas in it."""
        brsFill = QLinearGradient(0, 0, recAll.width(), recAll.height())
        for dblPlace, strShade in ((0, "#05060F"), (0.6, "#0D1030"), (1, "#1B1238")):
            brsFill.setColorAt(dblPlace, QColor(strShade))
        pntCanvas.fillRect(recAll, brsFill)
        for dblX, dblY, dblReach, strShade in (
            (0.55, 0.3, 0.7, "#5B3FD0"),
            (0.82, 0.75, 0.8, "#B23A8E"),
            (0.68, 0.1, 0.5, "#1F7FD6"),
        ):
            posAt = QPointF(dblX * recAll.width(), dblY * recAll.height())
            dblFar = dblReach * max(recAll.height(), recAll.width() * 0.4)
            pntCanvas.fillRect(recAll, _fade(posAt, dblFar, QColor(strShade), (0, round(110 * dblStrong)), (1, 0)))
        _stars(pntCanvas, recAll, 150, 0.6 * dblStars)

    objScene.add(sheet(recAll, objScene.dblRatio, deep))
    dblSize = min(recAll.height() * 0.3, 120)
    posPlanet = QPointF(recAll.width() * (0.5 if objScene.small else 0.82), recAll.height() * 0.5)

    def planet(pntCanvas: QPainter) -> None:
        """A round world with a ring, lit from the left."""
        shpBall = QPainterPath()
        shpBall.addEllipse(posPlanet, dblSize, dblSize)
        clrRing = QPen(QColor(230, 215, 255, round(150 * dblStrong)), dblSize * 0.1)

        def ring(dblFrom: float) -> None:
            """Half of the ring, which lies aslant."""
            pntCanvas.save()
            pntCanvas.translate(posPlanet)
            pntCanvas.rotate(-18)
            pntCanvas.setPen(clrRing)
            pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
            recRing = QRectF(-dblSize * 1.7, -dblSize * 0.42, dblSize * 3.4, dblSize * 0.84)
            pntCanvas.drawArc(recRing, round(dblFrom * 16), 180 * 16)
            pntCanvas.restore()

        ring(0)
        brsBall = QRadialGradient(posPlanet + QPointF(-dblSize * 0.5, -dblSize * 0.5), dblSize * 1.9)
        for dblPlace, strShade in ((0, "#FFD9A8"), (0.35, "#E8836B"), (0.7, "#6A2F6B"), (1, "#1A1030")):
            brsBall.setColorAt(dblPlace, QColor(strShade) if blnLit else QColor(strShade).darker(190))
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        pntCanvas.setBrush(brsBall)
        pntCanvas.drawPath(shpBall)
        ring(180)

    for intLayer, (intCount, dblNear) in enumerate(((60, 0.15), (26, 0.45))):
        recStars = objScene.band(-6)
        objScene.add(
            sheet(
                recStars,
                objScene.dblRatio,
                lambda pntCanvas, intCount=intCount, recStars=recStars, dblSeed=0.37 * (intLayer + 1): _stars(
                    pntCanvas, recStars, intCount, 0.95 * dblStars, dblSeed
                ),
                dblNear=dblNear,
                dblSway=5.0 + 4 * intLayer,
                dblPeriod=60.0 + 20 * intLayer,
            )
        )
    recPlanet = QRectF(posPlanet.x() - dblSize * 1.9, posPlanet.y() - dblSize * 1.2, dblSize * 3.8, dblSize * 2.4)
    dicMove = {"dblRise": 3.0, "dblPeriod": 24.0}
    objScene.add(sheet(recPlanet, objScene.dblRatio, planet, dblNear=0.7, **dicMove))
    if not objScene.small:
        objScene.add(Flying("twinkle", QRectF(0, 0, recAll.width(), recAll.height() * 1.6)))
        objScene.add(Flying("falling_star", recAll))


def _glow(objScene: Scene) -> None:
    """Large soft lights in the colors around the accent color. Nothing else, for a quiet screen."""
    recAll, clrMain = objScene.area, QColor(objScene.strAccent)
    dblStrong = 1.0 if objScene.objLook.blnLights else 0.5

    def near(intTurn: int, intLight: int) -> QColor:
        """A color a few steps further round the color wheel."""
        return QColor.fromHsl((max(0, clrMain.hslHue()) + intTurn) % 360, max(120, clrMain.hslSaturation()), intLight)

    def base(pntCanvas: QPainter) -> None:
        """The dark ground."""
        brsFill = QLinearGradient(0, 0, recAll.width(), recAll.height())
        brsFill.setColorAt(0, near(10, 24))
        brsFill.setColorAt(1, near(40, 40))
        pntCanvas.fillRect(recAll, brsFill)

    objScene.add(sheet(recAll, objScene.dblRatio, base))
    dblUnit = max(recAll.height(), recAll.width() * 0.36)
    for intIndex, (dblX, dblY, dblReach, intTurn, intLight) in enumerate(
        ((0.62, 0.15, 0.95, 0, 120), (0.9, 0.7, 0.9, 38, 130), (0.42, 1.0, 0.8, 330, 115), (0.12, 0.1, 0.6, 20, 90))
    ):
        posAt, dblFar = QPointF(dblX * recAll.width(), dblY * recAll.height()), dblReach * dblUnit
        recPlace = QRectF(posAt.x() - dblFar, posAt.y() - dblFar, 2 * dblFar, 2 * dblFar)
        clrShade = near(intTurn, intLight)

        def draw(pntCanvas: QPainter, posAt=posAt, dblFar=dblFar, clrShade=clrShade, recPlace=recPlace) -> None:
            """One light."""
            pntCanvas.fillRect(
                recPlace, _fade(posAt, dblFar, clrShade, (0, round(210 * dblStrong)), (0.45, round(90 * dblStrong)), (1, 0))
            )

        dicMove = {
            "dblSway": dblFar * 0.12,
            "dblRise": dblFar * 0.07,
            "dblPeriod": 26.0 + 7 * intIndex,
            "dblPulse": 0.25,
            "dblStart": intIndex * 1.7,
        }
        objScene.add(soft_sheet(recPlace, draw, 8, dblNear=0.2 + 0.2 * intIndex, **dicMove))


BUILD: dict[str, Callable[[Scene], None]] = {"sea": _sea, "space": _space, "glow": _glow}


def scene(
    strMood: str,
    intWide: int,
    intHigh: int,
    intPlayers: int = 0,
    dblRatio: float = 1.0,
    strLandscape: str = "hills",
    strAccent: str = "#0A84FF",
    *,
    strWindow: str = "",
) -> Scene:
    """Draws everything for one landscape in one size. Behind a whole window it has colors for a "dark" or a "light" one."""
    strKey = strLandscape if strLandscape in BUILD or strLandscape in SOIL else "hills"
    if strKey == "aurora" and strMood in ("day", "morning", "evening"):
        strMood = "night"  # Northern lights are only there in the dark.
    objScene = Scene(
        strKey,
        {"dark": DEEP, "light": BRIGHT}.get(strWindow, MOODS)[strMood],
        max(1, intWide),
        max(1, intHigh),
        dblRatio,
        intPlayers,
        strAccent,
    )
    BUILD.get(strKey, _land)(objScene)
    return objScene


def shade(pntCanvas: QPainter, intWide: int, intHigh: int, intStrength: int = 108) -> None:
    """Keeps white words easy to read on the bright skies."""
    brsShadow = QLinearGradient(0, 0, intWide * 0.72, 0)
    brsShadow.setColorAt(0, QColor(0, 0, 0, intStrength))
    brsShadow.setColorAt(0.6, QColor(0, 0, 0, round(intStrength * 0.85)))
    brsShadow.setColorAt(1, CLEAR)
    pntCanvas.fillRect(0, 0, intWide, intHigh, brsShadow)


# Enough for the small pictures of many servers.
@lru_cache(maxsize=40)
def picture(
    strMood: str,
    intWide: int,
    intHigh: int,
    intPlayers: int = 0,
    dblRatio: float = 1.0,
    strLandscape: str = "hills",
    strAccent: str = "#0A84FF",
) -> QPixmap:
    """The scene as a picture that stands still. Kept, so moving the mouse over it does not draw it again."""
    pixImage = QPixmap(round(intWide * dblRatio), round(intHigh * dblRatio))
    pixImage.setDevicePixelRatio(dblRatio)
    pntCanvas = QPainter(pixImage)
    scene(strMood, intWide, intHigh, intPlayers, dblRatio, strLandscape, strAccent).paint(pntCanvas, blnBits=False)
    pntCanvas.end()
    return pixImage
