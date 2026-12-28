"""What the landscapes are made of: hills, mountains, clouds, the great tree and the camp of the players.

Every shape is drawn from its size and place alone, so it is sharp on any screen and needs no picture file.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient

from .bits import share
from .moods import Mood


def blend(clrFirst: QColor, clrSecond: QColor, dblShare: float) -> QColor:
    """Mixes two colors."""
    return QColor.fromRgbF(
        *(
            dblFirst * (1 - dblShare) + dblSecond * dblShare
            for dblFirst, dblSecond in zip(clrFirst.getRgbF(), clrSecond.getRgbF(), strict=True)
        )
    )


def ridge(dblWide: float, dblBase: float, dblRise: float, dblSeed: float) -> QPainterPath:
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


def tree(pntCanvas: QPainter, posFoot: QPointF, dblTall: float, clrShade: QColor) -> None:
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


def cloud(pntCanvas: QPainter, recPlace: QRectF, intSeed: int, clrShade: QColor, blnHeavy: bool = False) -> None:
    """Paints one cloud without edges: long streaks in good weather, a thick bank of puffs in a storm."""
    pntCanvas.setPen(Qt.PenStyle.NoPen)
    intPuffs = 26 if blnHeavy else 9
    for intPuff in range(intPuffs):
        dblAcross, dblDown = share(intSeed + intPuff, 0.618), share(intSeed + intPuff, 0.7548)
        # Thick in the middle and thin at both ends. Under a bank of clouds everything is level.
        dblMiddle = 1 - abs(dblAcross - 0.5) * 1.5
        dblWide = (
            recPlace.width() * ((0.12 + 0.1 * dblDown) if blnHeavy else (0.2 + 0.22 * dblDown)) * (0.6 + 0.4 * dblMiddle)
        )
        dblHigh = dblWide * (0.5 if blnHeavy else 0.085)
        posAt = QPointF(
            recPlace.left() + dblWide + dblAcross * (recPlace.width() - 2 * dblWide),
            recPlace.bottom() - dblHigh - dblDown * dblMiddle * max(0.0, recPlace.height() - 2 * dblHigh),
        )
        pntCanvas.save()
        pntCanvas.translate(posAt)
        pntCanvas.scale(1.0, dblHigh / dblWide)
        brsPuff = QRadialGradient(QPointF(), dblWide)
        for dblStep, dblPart in ((0.0, 1.0), (0.35, 0.66), (0.7, 0.2), (1.0, 0.0)):
            clrStep = QColor(clrShade)
            clrStep.setAlphaF(clrShade.alphaF() * dblPart)
            brsPuff.setColorAt(dblStep, clrStep)
        pntCanvas.setBrush(brsPuff)
        pntCanvas.drawEllipse(QPointF(), dblWide, dblWide)
        pntCanvas.restore()


def peaks(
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


def mesas(pntCanvas: QPainter, dblWide: float, dblGround: float, dblHigh: float, clrShade: QColor, blnSmall: bool) -> None:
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


def volcano(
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


def camp(pntCanvas: QPainter, shpHill: QPainterPath, intWide: int, objLook: Mood, clrShade: QColor, intPlayers: int) -> None:
    """The base on the near hill: its windows are lit while the server runs, with a lantern for each player."""

    def top(dblX: float) -> float:
        """The height of the hill at one point, so that things stand on it."""
        # The hill is drawn from left to right, one point every six pixels.
        intPoint = round((dblX - shpHill.elementAt(1).x) / 6) + 1
        objPoint = shpHill.elementAt(min(shpHill.elementCount() - 3, max(1, intPoint)))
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
