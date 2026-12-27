"""The view behind the server's name. It shows how the server is doing, as a weather app shows the weather.

Running follows the time of day and lights one lantern for each player. Stopped is a quiet night, starting is
dawn, stopping is dusk, and a server that does not answer is under gray cloud. The words say the same.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImageReader, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient

from ..core.engine import State


@dataclass(frozen=True, slots=True)
class Mood:
    """Colors from the top of the sky down to the horizon, and what is in it."""

    tupSky: tuple[str, str, str]
    strFar: str
    strNear: str
    strGlow: str = ""
    dblStars: float = 0.0
    blnMoon: bool = False
    dblSun: float = 0.0
    strClouds: str = ""
    blnLights: bool = False


MOODS = {
    "day": Mood(
        ("#0A4FA8", "#2378CF", "#7DBBEC"), "#2F6FA6", "#17496B", "#FFF3C4", dblSun=0.74, strClouds="#FFFFFF", blnLights=True
    ),
    "morning": Mood(
        ("#1D4C94", "#5F7FBE", "#F6C08E"), "#6C6A97", "#2C3A63", "#FFD9A0", dblSun=0.2, strClouds="#FFE7D2", blnLights=True
    ),
    "evening": Mood(
        ("#2A2A6E", "#9A4778", "#F79A5B"), "#6B3B6C", "#2B2147", "#FFC27A", dblSun=0.14, strClouds="#FFC9A3", blnLights=True
    ),
    "night": Mood(
        ("#0B1744", "#1E3677", "#4F6BB0"), "#24407E", "#101E49", "#9DB7FF", dblStars=0.8, blnMoon=True, blnLights=True
    ),
    "asleep": Mood(("#0D0F1C", "#1B1F36", "#33395A"), "#222742", "#10121F", dblStars=1.0, blnMoon=True),
    "dawn": Mood(("#1F2458", "#6C4482", "#F29A76"), "#4E3A6E", "#211F42", "#FFB98A", dblStars=0.35, dblSun=0.02),
    "dusk": Mood(("#17153C", "#4B2A5E", "#B9566A"), "#38264F", "#17132C", "#E58A7A", dblStars=0.5, dblSun=-0.12),
    "storm": Mood(("#22272E", "#3A424C", "#5C6672"), "#39424C", "#1C2127", strClouds="#8A949F"),
}


# Each landscape's name, and how much of its own ground color the hills take on.
LANDSCAPES = {
    "hills": ("Grassland", "#2F8F5B", 0.24),
    "snow": ("Frozen peaks", "#C9DCF2", 0.3),
    "desert": ("Desert", "#E0A35A", 0.3),
    "volcano": ("Volcano", "#7A2B22", 0.3),
}


def mood(enmState: State, blnAsleep: bool = False, dblHour: float | None = None) -> str:
    """Picks the sky that fits what the server is doing and the time of day."""
    if blnAsleep or enmState in (State.STOPPED, State.NO_SERVER):
        return "asleep"
    if enmState in (State.STARTING, State.INSTALLING):
        return "dawn"
    if enmState is State.STOPPING:
        return "dusk"
    if enmState is State.AWAY:
        return "storm"
    if dblHour is None:
        dtmNow = datetime.now()
        dblHour = dtmNow.hour + dtmNow.minute / 60
    if 5 <= dblHour < 9:
        return "morning"
    if 9 <= dblHour < 17:
        return "day"
    return "evening" if 17 <= dblHour < 20.5 else "night"


def blend(clrFirst: QColor, clrSecond: QColor, dblShare: float) -> QColor:
    """Mixes two colors."""
    return QColor.fromRgbF(
        *(
            dblFirst * (1 - dblShare) + dblSecond * dblShare
            for dblFirst, dblSecond in zip(clrFirst.getRgbF(), clrSecond.getRgbF(), strict=True)
        )
    )


def _ridge(dblWide: float, dblBase: float, dblRise: float, dblSeed: float) -> QPainterPath:
    """Hills that keep their shape while the window changes size."""
    shpPath = QPainterPath(QPointF(0, dblBase + dblRise * 3))
    dblX = 0.0
    while dblX <= dblWide + 12:
        dblBack = (dblWide - dblX) / 100
        dblWave = (
            math.sin(dblBack * 0.62 + dblSeed) * 0.55
            + math.sin(dblBack * 1.31 + dblSeed * 2.3) * 0.3
            + math.sin(dblBack * 2.9 + dblSeed) * 0.1
        )
        shpPath.lineTo(dblX, dblBase - dblRise * (0.5 + 0.5 * dblWave))
        dblX += 6
    shpPath.lineTo(dblWide + 12, dblBase + dblRise * 3)
    shpPath.closeSubpath()
    return shpPath


def _tree(pntCanvas: QPainter, posFoot: QPointF, dblTall: float, clrShade: QColor) -> None:
    """The great tree on the horizon."""
    pntCanvas.setPen(Qt.PenStyle.NoPen)
    pntCanvas.setBrush(clrShade)
    shpTrunk = QPainterPath(posFoot + QPointF(-dblTall * 0.13, dblTall * 0.1))
    shpTrunk.cubicTo(
        posFoot + QPointF(-dblTall * 0.03, -dblTall * 0.05),
        posFoot + QPointF(-dblTall * 0.03, -dblTall * 0.42),
        posFoot + QPointF(-dblTall * 0.12, -dblTall * 0.62),
    )
    shpTrunk.lineTo(posFoot + QPointF(dblTall * 0.12, -dblTall * 0.62))
    shpTrunk.cubicTo(
        posFoot + QPointF(dblTall * 0.03, -dblTall * 0.4),
        posFoot + QPointF(dblTall * 0.03, -dblTall * 0.1),
        posFoot + QPointF(dblTall * 0.15, dblTall * 0.1),
    )
    shpCrown = QPainterPath()
    for dblX, dblY, dblWide, dblHigh in (
        (-0.36, -0.57, 0.34, 0.15),
        (0.37, -0.6, 0.36, 0.16),
        (-0.2, -0.7, 0.4, 0.2),
        (0.2, -0.74, 0.4, 0.2),
        (0.0, -0.82, 0.38, 0.2),
        (0.0, -0.64, 0.56, 0.18),
    ):
        shpBlob = QPainterPath()
        shpBlob.addEllipse(
            posFoot + QPointF(dblX * dblTall, dblY * dblTall), dblWide * dblTall / 1.7, dblHigh * dblTall / 1.5
        )
        shpCrown = shpCrown.united(shpBlob)
    pntCanvas.drawPath(shpTrunk.united(shpCrown))


def _cloud(pntCanvas: QPainter, posAt: QPointF, dblSize: float, clrShade: QColor) -> None:
    """Paints one soft cloud."""
    pntCanvas.setPen(Qt.PenStyle.NoPen)
    pntCanvas.setBrush(clrShade)
    shpOutline = QPainterPath()
    shpOutline.addRoundedRect(
        QRectF(posAt.x() - dblSize, posAt.y(), dblSize * 2, dblSize * 0.42), dblSize * 0.21, dblSize * 0.21
    )
    for dblX, dblRadius in ((-0.42, 0.34), (0.08, 0.46), (0.52, 0.28)):
        shpPuff = QPainterPath()
        shpPuff.addEllipse(
            QPointF(posAt.x() + dblX * dblSize, posAt.y() + dblSize * 0.12), dblRadius * dblSize, dblRadius * dblSize
        )
        shpOutline = shpOutline.united(shpPuff)
    shpCut = QPainterPath()
    shpCut.addRect(QRectF(posAt.x() - dblSize * 1.2, posAt.y() - dblSize, dblSize * 2.4, dblSize * 1.42))
    pntCanvas.drawPath(shpOutline.intersected(shpCut))


def _peaks(
    pntCanvas: QPainter, dblWide: float, dblGround: float, dblHigh: float, clrShade: QColor, clrSnow: QColor, blnSmall: bool
) -> None:
    """Sharp mountains with white tops."""
    dblMiddle = dblWide * 0.5 if blnSmall else dblWide - max(170, dblWide * 0.2)
    pntCanvas.setPen(Qt.PenStyle.NoPen)
    for dblX, dblTall, dblBroad in ((-0.95, 0.4, 0.62), (0.85, 0.46, 0.66), (0.0, 0.68, 0.72)):
        posTop = QPointF(dblMiddle + dblX * dblHigh * 0.8, dblGround - dblTall * dblHigh)
        posLeft, posRight = (
            posTop + QPointF(-dblBroad * dblHigh, dblTall * dblHigh),
            posTop + QPointF(dblBroad * dblHigh, dblTall * dblHigh),
        )
        shpBody = QPainterPath(posTop)
        shpBody.lineTo(posRight)
        shpBody.lineTo(posLeft)
        shpBody.closeSubpath()
        pntCanvas.setBrush(clrShade.lighter(round(100 + 10 * dblTall)))
        pntCanvas.drawPath(shpBody)
        shpCap = QPainterPath(posTop)
        for dblShare, dblDown in ((0.3, 0.3), (0.16, 0.24), (0.06, 0.34), (-0.05, 0.23), (-0.16, 0.33), (-0.3, 0.3)):
            shpCap.lineTo(posTop + QPointF(dblShare * dblBroad * dblHigh, dblDown * dblTall * dblHigh))
        shpCap.closeSubpath()
        pntCanvas.setBrush(clrSnow)
        pntCanvas.drawPath(shpCap)


def _mesas(pntCanvas: QPainter, dblWide: float, dblGround: float, dblHigh: float, clrShade: QColor, blnSmall: bool) -> None:
    """Flat-topped rocks, as in the desert."""
    dblMiddle = dblWide * 0.5 if blnSmall else dblWide - max(150, dblWide * 0.2)
    pntCanvas.setPen(Qt.PenStyle.NoPen)
    for dblX, dblTall, dblBroad, intLighter in ((-1.0, 0.34, 0.3, 112), (0.95, 0.42, 0.34, 112), (0.0, 0.56, 0.42, 100)):
        dblAt, dblRockWide, dblRockHigh = dblMiddle + dblX * dblHigh, dblBroad * dblHigh, dblTall * dblHigh
        shpRock = QPainterPath(QPointF(dblAt - dblRockWide * 0.62, dblGround - dblRockHigh))
        for dblMoveX, dblMoveY in ((0.62, 1), (0.66, 0.8), (0.78, 0.76), (0.84, 0.42), (1.1, 0.34), (1.45, 0)):
            shpRock.lineTo(QPointF(dblAt + dblRockWide * dblMoveX, dblGround - dblRockHigh * dblMoveY))
        for dblMoveX, dblMoveY in ((-1.45, 0), (-1.08, 0.36), (-0.82, 0.44), (-0.76, 0.78), (-0.65, 0.82)):
            shpRock.lineTo(QPointF(dblAt + dblRockWide * dblMoveX, dblGround - dblRockHigh * dblMoveY))
        shpRock.closeSubpath()
        pntCanvas.setBrush(clrShade.lighter(intLighter))
        pntCanvas.drawPath(shpRock)


def _volcano(
    pntCanvas: QPainter, dblWide: float, dblGround: float, dblHigh: float, clrShade: QColor, blnLit: bool, blnSmall: bool
) -> None:
    """A smoking mountain. It glows while the server runs."""
    dblMiddle = dblWide * 0.5 if blnSmall else dblWide - max(170, dblWide * 0.2)
    dblTop = dblGround - dblHigh * 0.6
    pntCanvas.setPen(Qt.PenStyle.NoPen)
    for intIndex in range(5):
        dblReach = dblHigh * (0.07 + 0.035 * intIndex)
        pntCanvas.setBrush(QColor(210, 200, 205, 58 - intIndex * 9))
        pntCanvas.drawEllipse(
            QPointF(dblMiddle + intIndex * dblHigh * 0.13, dblTop - dblHigh * (0.04 + 0.055 * intIndex)),
            dblReach * 1.5,
            dblReach,
        )
    if blnLit:
        brsGlow = QRadialGradient(QPointF(dblMiddle, dblTop), dblHigh * 0.42)
        brsGlow.setColorAt(0, QColor(255, 120, 50, 200))
        brsGlow.setColorAt(1, QColor(255, 90, 40, 0))
        pntCanvas.setBrush(brsGlow)
        pntCanvas.drawEllipse(QPointF(dblMiddle, dblTop), dblHigh * 0.42, dblHigh * 0.42)
    shpCone = QPainterPath(QPointF(dblMiddle - dblHigh * 0.13, dblTop))
    shpCone.lineTo(dblMiddle - dblHigh * 0.05, dblTop + dblHigh * 0.035)
    shpCone.lineTo(dblMiddle + dblHigh * 0.06, dblTop + dblHigh * 0.03)
    shpCone.lineTo(dblMiddle + dblHigh * 0.13, dblTop)
    shpCone.cubicTo(
        dblMiddle + dblHigh * 0.3,
        dblTop + dblHigh * 0.32,
        dblMiddle + dblHigh * 0.5,
        dblGround - dblHigh * 0.12,
        dblMiddle + dblHigh * 0.95,
        dblGround,
    )
    shpCone.lineTo(dblMiddle - dblHigh * 0.95, dblGround)
    shpCone.cubicTo(
        dblMiddle - dblHigh * 0.5,
        dblGround - dblHigh * 0.12,
        dblMiddle - dblHigh * 0.3,
        dblTop + dblHigh * 0.32,
        dblMiddle - dblHigh * 0.13,
        dblTop,
    )
    pntCanvas.setBrush(clrShade)
    pntCanvas.drawPath(shpCone)
    if blnLit:
        pntCanvas.setPen(QPen(QColor("#FF9A4A"), max(1.5, dblHigh * 0.013), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
        for dblX, dblBend, dblDown in ((-0.03, -0.05, 0.3), (0.03, 0.09, 0.22)):
            shpFlow = QPainterPath(QPointF(dblMiddle + dblX * dblHigh, dblTop + dblHigh * 0.035))
            shpFlow.cubicTo(
                QPointF(dblMiddle + (dblX - dblBend * 0.4) * dblHigh, dblTop + dblHigh * dblDown * 0.4),
                QPointF(dblMiddle + (dblX + dblBend * 1.4) * dblHigh, dblTop + dblHigh * dblDown * 0.7),
                QPointF(dblMiddle + (dblX + dblBend) * dblHigh, dblTop + dblHigh * dblDown),
            )
            pntCanvas.drawPath(shpFlow)


def _own(pntCanvas: QPainter, strPath: str, objLook: Mood, intWide: int, intHigh: int, dblRatio: float) -> bool:
    """Your own picture, filling the space. It gets darker while the server is not running."""
    objReader = QImageReader(strPath)
    objReader.setAutoTransform(True)
    sizWhole = objReader.size()
    if not sizWhole.isValid():
        return False
    sizTarget = QSize(round(intWide * dblRatio), round(intHigh * dblRatio))
    # Read at the size it is shown, so a large photo does not fill the memory.
    objReader.setScaledSize(sizWhole.scaled(sizTarget, Qt.AspectRatioMode.KeepAspectRatioByExpanding))
    pixPhoto = QPixmap.fromImage(objReader.read())
    if pixPhoto.isNull():
        return False
    pixPhoto.setDevicePixelRatio(dblRatio)
    pntCanvas.drawPixmap(
        QPointF((intWide - pixPhoto.width() / dblRatio) / 2, (intHigh - pixPhoto.height() / dblRatio) / 2), pixPhoto
    )
    pntCanvas.fillRect(0, 0, intWide, intHigh, QColor(0, 0, 0, 40 if objLook.blnLights else 130))
    return True


# Enough for the large picture and for the small ones of many servers.
@lru_cache(maxsize=40)
def picture(
    strName: str, intWide: int, intHigh: int, intPlayers: int, dblRatio: float, strLandscape: str = "hills", strOwn: str = ""
) -> QPixmap:
    """The whole scene. Kept, so moving the mouse over the buttons does not draw it again."""
    objLook = MOODS[strName]
    pixImage = QPixmap(round(intWide * dblRatio), round(intHigh * dblRatio))
    pixImage.setDevicePixelRatio(dblRatio)
    pntCanvas = QPainter(pixImage)
    pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
    if strLandscape == "own" and strOwn and _own(pntCanvas, strOwn, objLook, intWide, intHigh, dblRatio):
        _shade(pntCanvas, intWide, intHigh, 130)
        pntCanvas.end()
        return pixImage
    _, strSoil, dblShare = LANDSCAPES.get(strLandscape, LANDSCAPES["hills"])
    brsFill = QLinearGradient(0, 0, 0, intHigh)
    for dblPlace, varShade in zip((0.0, 0.5, 1.0), objLook.tupSky, strict=True):
        brsFill.setColorAt(dblPlace, QColor(varShade))
    pntCanvas.fillRect(0, 0, intWide, intHigh, brsFill)

    blnSmall = intHigh < 150
    intGround = intHigh - (6 if blnSmall else 26)
    dblRise = min(intHigh * 0.2, 46)
    posCenter = QPointF(intWide * 0.5 if blnSmall else intWide - max(150, intWide * 0.2), intGround)

    if objLook.dblStars:
        for intIndex in range(110):
            dblX, dblY = (intIndex * 0.6180339887) % 1 * intWide, ((intIndex * 0.7548776662) % 1) ** 1.3 * intHigh * 0.75
            dblBright = 0.35 + 0.65 * ((intIndex * 0.5698402909) % 1)
            pntCanvas.setPen(Qt.PenStyle.NoPen)
            pntCanvas.setBrush(QColor(255, 255, 255, round(210 * objLook.dblStars * dblBright)))
            pntCanvas.drawEllipse(QPointF(dblX, dblY), 0.5 + 0.7 * dblBright, 0.5 + 0.7 * dblBright)
    posLight = QPointF(intWide - max(90, intWide * 0.1), intHigh * 0.3)
    if objLook.dblSun:
        posLight = QPointF(intWide - max(250, intWide * 0.38), intGround - objLook.dblSun * intHigh * 0.85)
    if objLook.strGlow:
        dblReach = intHigh * (1.5 if objLook.dblSun else 0.9)
        brsHalo = QRadialGradient(posLight, dblReach)
        clrGlow = QColor(objLook.strGlow)
        for dblPlace, intStrength in ((0.0, 150), (0.25, 70), (1.0, 0)):
            clrGlow.setAlpha(intStrength)
            brsHalo.setColorAt(dblPlace, clrGlow)
        pntCanvas.fillRect(0, 0, intWide, intHigh, brsHalo)
    dblSize = 13.0 if blnSmall else 21.0
    pntCanvas.setPen(Qt.PenStyle.NoPen)
    if objLook.dblSun:
        pntCanvas.setBrush(QColor(objLook.strGlow).lighter(106))
        pntCanvas.drawEllipse(posLight, dblSize, dblSize)
    elif objLook.blnMoon and not blnSmall:
        shpMoon, shpBite = QPainterPath(), QPainterPath()
        shpMoon.addEllipse(posLight, dblSize * 0.86, dblSize * 0.86)
        shpBite.addEllipse(posLight + QPointF(-dblSize * 0.42, -dblSize * 0.2), dblSize * 0.78, dblSize * 0.78)
        pntCanvas.setBrush(QColor("#EEF2FF"))
        pntCanvas.drawPath(shpMoon.subtracted(shpBite))
    if objLook.strClouds:
        varShade = QColor(objLook.strClouds)
        blnHeavy = strName == "storm"
        tupSpots = (
            ((0.52, 0.24, 46), (0.7, 0.13, 62), (0.92, 0.27, 74), (0.36, 0.1, 40))
            if blnHeavy
            else ((0.55, 0.2, 34), (0.95, 0.2, 44))
        )
        for dblX, dblY, dblReach in tupSpots:
            varShade.setAlpha(90 if blnHeavy else 105)
            _cloud(pntCanvas, QPointF(dblX * intWide, dblY * intHigh), dblReach * (0.45 if blnSmall else 1), varShade)

    def tint(dblNear: float) -> QColor:
        """The color of a hill, paler when it is further away."""
        return blend(
            blend(QColor(objLook.strFar), QColor(objLook.strNear), dblNear),
            QColor(strSoil),
            dblShare * (1 if objLook.blnLights else 0.35),
        )

    pntCanvas.setPen(Qt.PenStyle.NoPen)
    pntCanvas.setBrush(tint(0.0))
    pntCanvas.drawPath(_ridge(intWide, intGround - dblRise * 0.9, dblRise * 1.1, 1.0))
    dblShown, dblBase = intHigh * (0.62 if blnSmall else 0.66), intGround - dblRise * 0.6
    if strLandscape == "snow":
        _peaks(
            pntCanvas,
            intWide,
            dblBase,
            intHigh,
            tint(0.3),
            blend(tint(0.1), QColor("#FFFFFF"), 0.62 if objLook.blnLights else 0.25),
            blnSmall,
        )
    elif strLandscape == "desert":
        _mesas(pntCanvas, intWide, dblBase, intHigh, tint(0.32), blnSmall)
    elif strLandscape == "volcano":
        _volcano(pntCanvas, intWide, dblBase, intHigh, tint(0.4), objLook.blnLights, blnSmall)
    else:
        _tree(pntCanvas, posCenter + QPointF(0, -dblRise * 0.95), dblShown, tint(0.28))
    pntCanvas.setPen(Qt.PenStyle.NoPen)
    pntCanvas.setBrush(tint(0.5))
    pntCanvas.drawPath(_ridge(intWide, intGround - dblRise * 0.25, dblRise * 0.95, 3.4))
    pntCanvas.setBrush(tint(1.0))
    shpFront = _ridge(intWide, intGround + dblRise * 0.35, dblRise * 0.8, 5.1)
    pntCanvas.drawPath(shpFront)
    if not blnSmall:
        _camp(pntCanvas, shpFront, intWide, objLook, tint(1.0), intPlayers)

    _shade(pntCanvas, intWide, intHigh, 108)
    pntCanvas.end()
    return pixImage


def _shade(pntCanvas: QPainter, intWide: int, intHigh: int, intStrength: int) -> None:
    """Keeps white words easy to read on the bright skies."""
    brsShadow = QLinearGradient(0, 0, intWide * 0.72, 0)
    brsShadow.setColorAt(0, QColor(0, 0, 0, intStrength))
    brsShadow.setColorAt(0.6, QColor(0, 0, 0, round(intStrength * 0.85)))
    brsShadow.setColorAt(1, QColor(0, 0, 0, 0))
    pntCanvas.fillRect(0, 0, intWide, intHigh, brsShadow)


def _camp(
    pntCanvas: QPainter, shpHill: QPainterPath, intWide: int, objLook: Mood, clrShade: QColor, intPlayers: int
) -> None:
    """The base on the near hill: its windows are lit while the server runs, with a lantern for each player."""

    def top(dblX: float) -> float:
        """The height of the hill at one point, so that things stand on it."""
        # The hill is drawn from left to right, one point every six pixels.
        objPoint = shpHill.elementAt(min(shpHill.elementCount() - 3, max(1, round(dblX / 6) + 1)))
        return objPoint.y

    clrWarm = QColor("#FFD27A")
    dblStart = intWide - 170.0
    clrWall = clrShade.darker(128)
    for intOffset, intSize in ((0, 26), (38, 19), (68, 23)):
        dblX = dblStart + intOffset
        intHouseWide, dblHouseHigh = intSize, intSize * 0.72
        dblY = top(dblX + intHouseWide / 2) + 3
        shpHouse = QPainterPath(QPointF(dblX, dblY))
        shpHouse.lineTo(dblX, dblY - dblHouseHigh)
        shpHouse.lineTo(dblX + intHouseWide / 2, dblY - dblHouseHigh * 1.75)
        shpHouse.lineTo(dblX + intHouseWide, dblY - dblHouseHigh)
        shpHouse.lineTo(dblX + intHouseWide, dblY)
        shpHouse.closeSubpath()
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        pntCanvas.setBrush(clrWall)
        pntCanvas.drawPath(shpHouse)
        pntCanvas.setBrush(clrWarm if objLook.blnLights else QColor(255, 255, 255, 26))
        dblPane = 4.6
        pntCanvas.drawRoundedRect(QRectF(dblX + intHouseWide * 0.24, dblY - dblHouseHigh * 0.72, dblPane, dblPane), 0.8, 0.8)
        pntCanvas.drawRoundedRect(QRectF(dblX + intHouseWide * 0.58, dblY - dblHouseHigh * 0.72, dblPane, dblPane), 0.8, 0.8)
    if not objLook.blnLights:
        return
    for intIndex in range(min(intPlayers, 32)):
        dblX = dblStart - (16 + intIndex * 15)
        dblY = top(dblX) - 9
        pntCanvas.setPen(QPen(clrWall, 1.4))
        pntCanvas.drawLine(QPointF(dblX, dblY), QPointF(dblX, dblY + 12))
        brsHalo = QRadialGradient(QPointF(dblX, dblY), 11)
        brsHalo.setColorAt(0, QColor(255, 205, 110, 190))
        brsHalo.setColorAt(1, QColor(255, 205, 110, 0))
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        pntCanvas.setBrush(brsHalo)
        pntCanvas.drawEllipse(QPointF(dblX, dblY), 11, 11)
        pntCanvas.setBrush(QColor("#FFE9B8"))
        pntCanvas.drawEllipse(QPointF(dblX, dblY), 2.3, 2.3)
