"""The world tools as the rest of the app uses them: look into a world, move it, hand characters over, repair it.

Every job here keeps the same three promises. The world it came from is only read. The work happens on a copy beside the
place it goes to. And before that place changes, what was there is backed up.
"""

from __future__ import annotations

import contextlib
import shutil
import tempfile
import time
import zipfile
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from xkpal.core import account, backup, catalog, ownwork, saves
from xkpal.core.events import Kind, Level
from xkpal.core.files import fingerprint, folder_size, replace_with_retry
from xkpal.core.heldback import ScanChanged
from xkpal.core.rest import RestError
from xkpal.core.worlds import check, editing, moves, options, sources, xbox
from xkpal.core.worlds.edit import Change
from xkpal.core.worlds.moves import Report
from xkpal.core.worlds.options import Options
from xkpal.core.worlds.people import HOST_ID, LEVEL, LOCAL, OPTIONS, WorldInfo, look
from xkpal.core.worlds.savefile import SaveError, open_file
from xkpal.core.worlds.sources import Found, Place

if TYPE_CHECKING:
    from xkpal.core.engine import Engine
    from xkpal.core.layout import ServerLayout
    from xkpal.core.tasks import Task

# Room that has to stay free on the disk.
_SPARE = 256 * 1024**2


@dataclass(frozen=True, slots=True)
class Opened:
    """What is in a world, for the user to choose from."""

    objFound: Found
    objWorld: WorldInfo
    objOptions: Options | None


@dataclass(frozen=True, slots=True)
class Target:
    """A place a world can go to."""

    enmPlace: Place
    # The folder of the account, or any folder. Not needed for the server.
    pthFolder: Path | None = None

    @property
    def strShown(self) -> str:
        """What to call the place."""
        strName = self.pthFolder.name if self.pthFolder else ""
        return {
            Place.SERVER: "This server",
            Place.STEAM: f"Palworld from Steam, account {strName}",
            Place.XBOX: f"Palworld from the Xbox app, account {strName[:8]}",
            Place.FOLDER: str(self.pthFolder),
        }[self.enmPlace]


@dataclass(frozen=True, slots=True)
class Older:
    """An older copy of a world, with what helps to choose one."""

    objCopy: check.Copy
    intPlayers: int
    intSize: int


@dataclass(slots=True)
class Outcome:
    """What the last job did, in sentences."""

    strTitle: str = ""
    lstText: list[str] = field(default_factory=list)
    # Where the world is now.
    pthWorld: Path | None = None


def progress(objTask: Task, dblFrom: float = 0, dblTo: float = 100) -> Callable[[str, float], None]:
    """Shows a tool's progress as a part of a job. A cancelled job stops at the next step."""

    def show(strWhat: str, dblDone: float) -> None:
        """One step."""
        objTask.check()
        objTask.update(strWhat, dblFrom + (dblTo - dblFrom) * dblDone)

    return show


def targets() -> list[Target]:
    """The games on this computer that a world can be put into."""
    return [Target(Place.STEAM, pthAccount) for pthAccount in sources.steam_accounts()] + [
        Target(Place.XBOX, pthAccount) for pthAccount in xbox.accounts()
    ]


def put(pthStaging: Path, pthWorld: Path) -> None:
    """Swaps a finished copy in. Files this app does not know, and the game's own copies, stay in the world."""
    pthAside = pthWorld.with_name(f".replaced-{pthWorld.name}")
    ownwork.turned(ownwork.WORLD)
    backup.recover(pthWorld, pthAside)
    if pthWorld.exists():
        replace_with_retry(pthWorld, pthAside)
    try:
        replace_with_retry(pthStaging, pthWorld)
    except OSError:
        backup.recover(pthWorld, pthAside)
        raise
    if pthAside.is_dir():
        for pthOther in pthAside.iterdir():
            if pthOther.name in moves.KNOWN:
                continue
            with contextlib.suppress(OSError):
                replace_with_retry(pthOther, pthWorld / pthOther.name)
        shutil.rmtree(pthAside, ignore_errors=True)
    ownwork.turned(ownwork.WORLD)


def _room_for(pthFolder: Path, intSize: int) -> None:
    """Refuses a job that would fill the disk."""
    if shutil.disk_usage(pthFolder).free < intSize + _SPARE:
        raise SaveError(f"There is not enough free space in {pthFolder}.")


class WorldTools:
    """Does the jobs on the World tools page."""

    def __init__(self, objEngine: Engine) -> None:
        """Remembers whose server this is."""
        self._objEngine = objEngine
        self.objOutcome = Outcome()

    def _begin(self, strName: str, fncWork: Callable[[Task], None]) -> Task:
        """Starts a job that changes a world, unless the world tools were disabled because they do damage."""

        def work(objTask: Task) -> None:
            """Looks if that is still so, then does the job itself."""
            objTask.update("Getting ready")
            self._objEngine.objWebsite.look_before()
            if strRefusal := account.refusal(self._objEngine, "page.worldtools"):
                raise SaveError(strRefusal)
            fncWork(objTask)

        return self._objEngine.begin(strName, work)

    # Looking

    def find(self) -> list[Found]:
        """Every world on this computer, with the server's own first."""
        objLayout = self._objEngine.objLayout
        return sources.find(objLayout.worlds, saves.active_world(objLayout)) if objLayout else sources.find()

    def open(self, objFound: Found) -> Opened:
        """Looks into a world. It is copied first, because a running game may write it at any moment."""
        with self._copy_of(objFound) as pthCopy:
            objWorld = look(pthCopy)
            objOptions = options.options_of(pthCopy)
        return Opened(objFound, objWorld, objOptions)

    def check(self, objFound: Found) -> check.Result:
        """Checks a world and changes nothing."""
        with self._copy_of(objFound) as pthCopy:
            objResult = self._look_over(objFound, pthCopy)
            self._ask_scanners(pthCopy, objResult)
        return objResult

    def _look_over(
        self,
        objFound: Found,
        pthCopy: Path,
        fncShow: moves.Show = lambda _strWhat, _dblDone: None,
        *,
        blnRules: bool = True,
    ) -> check.Result:
        """Checks a copy of a world, and the folder it came from."""
        objResult = check.check_world(pthCopy, blnServer=blnRules and objFound.enmPlace is Place.SERVER, fncShow=fncShow)
        if objFound.enmPlace not in (Place.XBOX, Place.ZIP):
            fncTrusted = self._objEngine.objHeld.trusted
            for objOne in check.check_beside(objFound.pthFrom):
                # What the user let back in from the closed folder stays.
                with contextlib.suppress(OSError):
                    if not fncTrusted(fingerprint(objFound.pthFrom / objOne.strFile)):
                        objResult.lstFindings.append(objOne)
        return objResult

    def _ask_scanners(self, pthCopy: Path, objResult: check.Result) -> None:
        """Has the chosen virus scanners look at the saves unpacked. Packed, they could not see what is in them.

        A scanner may take a save for something it is not, and going back to an older world costs play time. So this only
        tells what was said, and the user decides.
        """
        objScanner = self._objEngine.objFeatures.get("virus_scanner")
        if objScanner is None:
            return
        with tempfile.TemporaryDirectory(prefix="xkpal-", ignore_cleanup_errors=True) as strFolder:
            dicFiles: dict[str, str] = {}
            for intAt, pthFile in enumerate(sorted(pthCopy.rglob("*.sav"))):
                with contextlib.suppress(SaveError, OSError):
                    objSave = open_file(pthFile)
                    pthOpen = Path(strFolder, f"{intAt}.bin")
                    _room_for(pthOpen.parent, len(objSave.bytData))
                    pthOpen.write_bytes(objSave.bytData + objSave.bytAfter)
                    dicFiles[pthOpen.name] = pthFile.relative_to(pthCopy).as_posix()
            for strFile, strScanner, strThreat in objScanner.look_into(Path(strFolder)):
                strText = (
                    f"{strScanner} warns about what is in this save: {strThreat}. A save cannot run by itself, and scanners "
                    "can be wrong about one. To be sure, go back to an older copy."
                )
                objResult.lstFindings.append(check.Finding(dicFiles.get(strFile, strFile), check.Health.BAD, strText))

    @contextlib.contextmanager
    def _copy_of(self, objFound: Found) -> Iterator[Path]:
        """A copy to look at, which is gone afterwards."""
        with tempfile.TemporaryDirectory(prefix="xkpal-", ignore_cleanup_errors=True) as strFolder:
            self.copy_to(objFound, Path(strFolder))
            yield Path(strFolder)

    def copy_to(self, objFound: Found, pthFolder: Path) -> None:
        """Puts a fresh copy of a world into an empty folder."""
        self._save_first(objFound)
        _room_for(pthFolder, objFound.intSize)
        sources.fetch(objFound, pthFolder)

    def _runs(self, objFound: Found) -> bool:
        """Says if the server has this world open right now."""
        objProcess = self._objEngine.objProcess
        return objFound.enmPlace is Place.SERVER and objFound.blnActive and objProcess is not None and objProcess.running()

    def _save_first(self, objFound: Found) -> None:
        """Has a running server write its world now, so a copy is fresh and nothing is written meanwhile."""
        if self._runs(objFound):
            with contextlib.suppress(RestError):
                self._objEngine.client().save()
                time.sleep(1.5)

    # Moving

    def move(
        self,
        objFound: Found,
        objTarget: Target,
        strHostId: str = "",
        *,
        strName: str = "",
        blnRules: bool = True,
        dicMore: Mapping[str, str] | None = None,
    ) -> Task:
        """Copies a world to another place and makes it fit there.

        For the server, the ID is the one the co-op host gets. For a game, it is the player who becomes the host. Without
        an ID everybody stays who they are.
        """
        if objTarget.enmPlace is Place.SERVER:
            return self._to_server(objFound, strHostId, blnRules, dicMore or {})
        if objTarget.enmPlace in (Place.STEAM, Place.XBOX) and sources.game_open():
            raise SaveError("Close Palworld first. It reads its list of worlds only when it starts.")
        return self._to_game(objFound, objTarget, strHostId, strName, blnRules)

    def _to_server(self, objFound: Found, strHostId: str, blnRules: bool, dicMore: Mapping[str, str]) -> Task:
        """Brings a world to this server and has the server load it."""
        if objFound.enmPlace is Place.SERVER:
            raise SaveError("This world is already on the server. Choose it under Backups to use it.")
        objEngine = self._objEngine

        def work(objTask: Task) -> None:
            """The job itself. The server only stops for the last step, when the copy is ready."""
            objLayout, _objProcess, objSettings = objEngine.need_server()
            strWorld = objFound.strWorldId.upper()
            if not saves.valid_id(strWorld) or (objLayout.worlds / strWorld).exists():
                strWorld = saves.new_id()
            with _staging(objLayout.worlds, strWorld, objFound.intSize) as pthStaging:
                objTask.update("Copying the world", 2)
                sources.fetch(objFound, pthStaging)
                objRules = options.options_of(pthStaging) if blnRules else None
                objReport = moves.to_server(pthStaging, strHostId, progress(objTask, 5, 80))
                objTask.update("Putting the world on the server", 85, blnCanCancel=False)
                with objEngine.pause(objTask, "Another world is being loaded"):
                    self._back_up(objLayout, "import", objTask)
                    put(pthStaging, objLayout.worlds / strWorld)
                    saves.set_active_world(objLayout, strWorld)
                    dicRules = dict(objRules.dicWorld if objRules else {}) | dict(dicMore)
                    if dicRules:
                        objSettings.write(dicRules)
            lstText = [*_said(objReport), "The server loads it now."]
            if objRules and objRules.dicWorld:
                lstText.append(f"{len(objRules.dicWorld)} rules of the world are in World settings now.")
            self._done("The world is on the server", lstText, objLayout.worlds / strWorld)

        return self._begin("Moving a world to the server", work)

    def _to_game(self, objFound: Found, objTarget: Target, strHostId: str, strName: str, blnRules: bool) -> Task:
        """Makes a co-op world for a game on this computer, or in a folder."""
        objEngine = self._objEngine
        blnXbox = objTarget.enmPlace is Place.XBOX
        pthPlace = objEngine.objPaths.pthRoot if blnXbox else objTarget.pthFolder
        if pthPlace is None or not pthPlace.is_dir():
            raise SaveError("This folder is not there any more.")

        def work(objTask: Task) -> None:
            """The job itself."""
            strWorld = objFound.strWorldId.upper() if saves.valid_id(objFound.strWorldId) else saves.new_id()
            pthOld = pthPlace / strWorld
            objIndex = xbox.read_index(objTarget.pthFolder) if blnXbox and objTarget.pthFolder else None
            blnTaken = strWorld in xbox.worlds(objIndex) if objIndex else pthOld.exists()
            if blnTaken:
                strWorld = saves.new_id()
            self._save_first(objFound)
            with _staging(pthPlace, strWorld, objFound.intSize) as pthStaging:
                objTask.update("Copying the world", 2)
                sources.fetch(objFound, pthStaging)
                objReport = moves.to_coop(pthStaging, strHostId or HOST_ID, strName, progress(objTask, 5, 85))
                self._add_rules(objFound, pthStaging, blnRules)
                if not (pthStaging / LOCAL).is_file() and (pthOld / LOCAL).is_file():
                    # The part of the map this account uncovered when it played here before.
                    shutil.copyfile(pthOld / LOCAL, pthStaging / LOCAL)
                objTask.update("Putting the world in its place", 90, blnCanCancel=False)
                if objIndex and objTarget.pthFolder:
                    strStamp = f"{datetime.now():%Y-%m-%d %H-%M-%S}"
                    xbox.keep_copy(objTarget.pthFolder, objEngine.backup_folder / "Xbox app" / strStamp)
                    xbox.put_in(objIndex, pthStaging, strWorld)
                else:
                    put(pthStaging, pthPlace / strWorld)
            lstText = _said(objReport)
            if blnTaken:
                lstText.append("The world that was there before is still there, so you may see two.")
            self._done(f"The world is ready in {objTarget.strShown}", lstText, None if blnXbox else pthPlace / strWorld)

        return self._begin("Making a co-op world", work)

    def _add_rules(self, objFound: Found, pthStaging: Path, blnRules: bool) -> None:
        """Gives a co-op world the server's settings as its own rules, or takes its rules away."""
        if not blnRules:
            (pthStaging / OPTIONS).unlink(missing_ok=True)
            return
        objSettings = self._objEngine.objWorld
        if objFound.enmPlace is Place.SERVER and objSettings is not None:
            bytLike = open_file(pthStaging / LEVEL).bytData
            options.write_options(bytLike, objSettings.raw()).write(pthStaging / OPTIONS)

    # Changing a world where it is

    def hand_over(self, objFound: Found, dicMoves: Mapping[str, str]) -> Task:
        """Gives characters to other players in a world, where it is."""

        def work(objTask: Task, pthStaging: Path) -> tuple[str, list[str]]:
            """The job itself."""
            objReport = moves.change_people(pthStaging, dicMoves, progress(objTask, 15, 85))
            return "The characters were transferred", _said(objReport)

        return self._in_place(objFound, "Handing characters over", work)

    def repair(self, objFound: Found, objCopy: check.Copy | None = None) -> Task:
        """Repairs a world where it is. With a copy, the world is replaced by that one first."""

        def work(objTask: Task, pthStaging: Path) -> tuple[str, list[str]]:
            """The job itself."""
            return self._mend(objFound, objCopy, objTask, pthStaging)

        def try_copy(objTask: Task) -> None:
            """Opens the older copy while the server still runs. A damaged one is no reason to stop it."""
            if objCopy is not None:
                objTask.update("Scanning the older copy")
                with tempfile.TemporaryDirectory(prefix="xkpal-", ignore_cleanup_errors=True) as strFolder:
                    check.replace_world(Path(strFolder), objCopy)

        strJob = "Repairing the world" if objCopy is None else "Replacing the world"
        return self._in_place(objFound, strJob, work, try_copy)

    def put_right(self, objTask: Task, pthWorld: Path) -> list[str]:
        """Repairs the server's world inside a job that already runs, while the server is off. Says what was done.

        A world that is fine is only read. Its co-op settings are left alone, because they are a choice and no damage.
        """
        objFound = sources.describe(pthWorld, Place.SERVER, blnActive=True)
        objResult = check.check_world(pthWorld, fncShow=progress(objTask))
        if objResult.blnGood or not objResult.blnFixable:
            return []
        return self._work_on(objTask, objFound, lambda *tupGiven: self._mend(objFound, None, *tupGiven, blnRules=False))[1]

    def _mend(
        self, objFound: Found, objCopy: check.Copy | None, objTask: Task, pthStaging: Path, *, blnRules: bool = True
    ) -> tuple[str, list[str]]:
        """Repairs a copied world, and says how it went. Without a whole world at the end, nothing may be swapped in."""
        lstText: list[str] = []
        if objCopy is not None:
            objTask.update("Bringing the older copy in", 15)
            lstText = check.replace_world(pthStaging, objCopy)
        objResult = self._look_over(objFound, pthStaging, progress(objTask, 15, 45), blnRules=blnRules)
        objTask.update("Repairing", 50)
        lstOlder = self._older(objFound)
        if objCopy is not None:
            # What the copy lacks may only come from copies that are older still. Newer players would not fit to it.
            lstOlder = [objOne for objOne in lstOlder if objOne.dblMadeAt <= objCopy.dblMadeAt]
        lstText += check.repair_world(pthStaging, objResult, lstOlder)
        lstText += self._put_away(objFound, objResult)
        objAfter = self._look_over(objFound, pthStaging, progress(objTask, 60, 85), blnRules=blnRules)
        lstLeft = [objOne for objOne in objAfter.lstFindings if objOne.enmHealth is check.Health.BAD]
        if any(objOne.strFile == LEVEL for objOne in lstLeft):
            raise SaveError("The world could not be repaired, so it was left as it was.")
        strTitle = "The world is repaired" if objCopy is None else "The world was replaced with an older copy"
        strTitle = "The world is partly repaired" if lstLeft else strTitle
        return strTitle, lstText or ["There was nothing to repair."]

    def _put_away(self, objFound: Found, objResult: check.Result) -> list[str]:
        """Moves programs out of the world's folder into the closed folder. They can come back from there."""
        lstText = []
        for objOne in objResult.lstFindings:
            if objOne.enmFix is not check.Fix.HOLD:
                continue
            pthFile = objFound.pthFrom / objOne.strFile
            lstSaid = [["This app", "found", objOne.strText]]
            try:
                self._objEngine.objHeld.add(pthFile, pthFile.name, str(pthFile.parent), lstSaid, strTarget=str(pthFile))
            except OSError as excWhy:
                lstText.append(f"{pthFile.name} could not be moved away: {excWhy.strerror or excWhy}.")
            else:
                lstText.append(f"{pthFile.name} is in the closed folder now. The Protection page shows it.")
        if lstText:
            self._objEngine.objBus.publish(ScanChanged())
        return lstText

    def older(self, objFound: Found) -> list[Older]:
        """The older copies of a world to choose from, the newest first. One that does not open is left out."""
        lstOlder = []
        for objCopy in self._older(objFound):
            with contextlib.suppress(OSError, zipfile.BadZipFile):
                intPlayers = sum("_dps" not in strFile for strFile in objCopy.players())
                blnFolder = objCopy.pthFrom.is_dir()
                intSize = folder_size(objCopy.pthFrom) if blnFolder else objCopy.pthFrom.stat().st_size
                lstOlder.append(Older(objCopy, intPlayers, intSize))
        return lstOlder

    def _older(self, objFound: Found) -> list[check.Copy]:
        """The older copies of a world: the game's own, and this app's backups of the same world."""
        lstMade: list[tuple[Path, float]] = []
        if objFound.enmPlace is Place.SERVER:
            for objBackup in backup.list_backups(self._objEngine.backup_folder):
                with contextlib.suppress(backup.BackupError):
                    if backup.world_in(objBackup.pthLocation).upper() == objFound.strWorldId.upper():
                        lstMade.append((objBackup.pthLocation, objBackup.dblMadeAt))
        return check.copies(objFound.pthFrom, lstMade)

    def _in_place(
        self,
        objFound: Found,
        strJob: str,
        fncWork: Callable[[Task, Path], tuple[str, list[str]]],
        fncBefore: Callable[[Task], None] = lambda _objTask: None,
        fncAfter: Callable[[], None] = lambda: None,
    ) -> Task:
        """Changes a world where it is: stop, back up, work on a copy, swap it in, start again."""
        if objFound.enmPlace in (Place.XBOX, Place.ZIP):
            raise SaveError("Move this world to the server or to a folder first. It can be changed there.")
        if objFound.enmPlace is not Place.SERVER and sources.game_open():
            raise SaveError("Close Palworld first. It writes its worlds again when it closes.")
        objEngine = self._objEngine

        def work(objTask: Task) -> None:
            """The job itself."""
            fncBefore(objTask)
            blnActive = objFound.enmPlace is Place.SERVER and objFound.blnActive
            with objEngine.pause(objTask, "Work on the world") if blnActive else contextlib.nullcontext():
                strTitle, lstText = self._work_on(objTask, objFound, fncWork)
            self._done(strTitle, lstText, objFound.pthFrom)
            fncAfter()

        return self._begin(strJob, work)

    def _work_on(
        self, objTask: Task, objFound: Found, fncWork: Callable[[Task, Path], tuple[str, list[str]]]
    ) -> tuple[str, list[str]]:
        """Backs a world up, works on a copy and swaps it in. The server must not have it open."""
        strKept, pthWorld = self._keep(objFound, objTask), objFound.pthFrom
        with _staging(pthWorld.parent, pthWorld.name, objFound.intSize) as pthStaging:
            objTask.update("Copying the world", 10)
            moves.copy_world(pthWorld, pthStaging, blnWhole=False)
            strTitle, lstText = fncWork(objTask, pthStaging)
            objTask.update("Restoring the world", 90, blnCanCancel=False)
            put(pthStaging, pthWorld)
        return strTitle, [*lstText, strKept]

    def change_people(self, objTask: Task, objFound: Found, dicMoves: Mapping[str, str]) -> list[str]:
        """Hands characters over inside a job that already runs, while the server is off."""

        def work(objTask: Task, pthStaging: Path) -> tuple[str, list[str]]:
            """The job itself."""
            return "", _said(moves.change_people(pthStaging, dicMoves, progress(objTask, 15, 85)))

        return self._work_on(objTask, objFound, work)[1]

    def _keep(self, objFound: Found, objTask: Task) -> str:
        """Keeps a copy of a world before it changes, and says where."""
        objEngine = self._objEngine
        if objFound.enmPlace is Place.SERVER and objEngine.objLayout is not None:
            try:
                backup.create(objEngine.objLayout, objEngine.backup_folder, "tools", objTask, objFound.pthFrom)
            except backup.BackupError:
                # A backup refuses an empty world file. That is exactly what a repair is for, so a plain copy is made.
                pass
            else:
                return "A backup from before is in your list."
        pthKept = objEngine.backup_folder / "Other worlds" / f"{objFound.strShown[:40]} {datetime.now():%Y-%m-%d %H-%M-%S}"
        pthKept = pthKept.with_name("".join(strOne if strOne not in '<>:"/\\|?*' else "_" for strOne in pthKept.name))
        pthKept.parent.mkdir(parents=True, exist_ok=True)
        strName = pthKept.name
        for intTry in range(2, 100):
            # Two jobs within one second would otherwise want the same folder.
            if not pthKept.exists():
                break
            pthKept = pthKept.with_name(f"{strName} ({intTry})")
        _room_for(pthKept.parent, folder_size(objFound.pthFrom))
        objTask.update("Keeping a copy")
        shutil.copytree(objFound.pthFrom, pthKept)
        return f"A copy from before is in {pthKept}."

    def _back_up(self, objLayout: ServerLayout, strReason: str, objTask: Task) -> None:
        """Backs up the world in use, if there is one."""
        if saves.list_worlds(objLayout):
            backup.create(objLayout, self._objEngine.backup_folder, strReason, objTask)

    def edit(self, objFound: Found, lstChanges: list[Change], fncSaved: Callable[[], None]) -> Task:
        """Makes the changes of the save editor on the world as it is when the server has stopped."""

        def work(objTask: Task, pthStaging: Path) -> tuple[str, list[str]]:
            """The job itself. The copy is read, changed, written and read again."""
            objTask.update("Changing the world", 20)
            objEdit, lstLeft = editing.redo(pthStaging, lstChanges)
            intDone = len(objEdit.lstChanges)
            if not intDone:
                raise SaveError("None of the changes is possible any more, so the world was left as it was.")
            objTask.update("Checking the world", 60)
            objEdit.write(pthStaging)
            self._objEngine.objEditing.lstTold = editing.told(intDone, lstLeft)
            return "The world was changed", self._objEngine.objEditing.lstTold

        return self._in_place(objFound, "Changing the world", work, fncAfter=fncSaved)

    # Files

    def convert(self, pthFrom: Path, pthTo: Path) -> Task:
        """Turns a save into text or back."""

        def work(objTask: Task) -> None:
            """The job itself."""
            from xkpal.core.worlds.convert import convert_file

            convert_file(pthFrom, pthTo, progress(objTask))
            self._done("The file is converted", [f"It is in {pthTo}."], pthTo)

        return self._begin("Converting a save", work)

    def _done(self, strTitle: str, lstText: list[str], pthWorld: Path | None) -> None:
        """Remembers what was done, and writes it into the history."""
        self.objOutcome = Outcome(strTitle, lstText, pthWorld)
        self._objEngine.announce_event(Kind.NOTE, strTitle, " ".join(lstText)[:600], Level.GOOD)


def rules_file(objEngine: Engine, dicValues: Mapping[str, str], pthTo: Path) -> None:
    """Saves settings as the file a co-op world keeps its rules in. The world in use lends its beginning."""
    objLayout = objEngine.objLayout
    pthLike = objLayout.worlds / saves.active_world(objLayout) / LEVEL if objLayout else None
    if pthLike is None or not pthLike.is_file():
        raise SaveError("Start the server once first. The file is made to fit the version of its world.")
    dicRules = {strKey: strRaw for strKey, strRaw in dicValues.items() if strKey in catalog.BY_KEY}
    options.write_options(open_file(pthLike).bytData, dicRules).write(pthTo)


def _said(objReport: Report) -> list[str]:
    """What a move did, in sentences."""
    lstText = []
    if objReport.lstMoved:
        strNames = ", ".join(dict.fromkeys(strName for strName, _strOld, _strNew in objReport.lstMoved))
        lstText.append(f"Moved: {strNames}, with everything they own. All {objReport.intPalsKept} Pals are still there.")
    return lstText + objReport.lstNotes


@contextlib.contextmanager
def _staging(pthPlace: Path, strWorld: str, intSize: int) -> Iterator[Path]:
    """An empty folder beside the place a world goes to. Whatever is left in it is removed."""
    pthPlace.mkdir(parents=True, exist_ok=True)
    _room_for(pthPlace, 2 * intSize)
    pthStaging = pthPlace / f".adding-{strWorld}"
    shutil.rmtree(pthStaging, ignore_errors=True)
    pthStaging.mkdir()
    try:
        yield pthStaging
    finally:
        shutil.rmtree(pthStaging, ignore_errors=True)
