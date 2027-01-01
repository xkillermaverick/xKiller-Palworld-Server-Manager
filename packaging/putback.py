"""Puts the original program files of the app back. It is the first file in original.zip, which holds them all.

    python -I original.zip <the folder of the program>

The small program people open runs it when it found changed files (packaging/checking.h). What was changed is kept in
``app/changed files``, so nobody loses work of their own.
"""

import shutil
import sys
import time
import zipfile
from pathlib import Path

CODE = (".py", ".pyw", ".pyc", ".pyd", ".so", ".js")


def main() -> int:
    """Compares every file, keeps what is different, and puts the original there."""
    pthSource = Path(sys.argv[1]) / "app" / "src"
    pthKept = pthSource.parent / "changed files" / time.strftime("%Y-%m-%d %H.%M.%S")
    with zipfile.ZipFile(sys.argv[0]) as filSpare:
        setNames = {strName.removeprefix("src/") for strName in filSpare.namelist() if strName.startswith("src/")}
        for pthFile in [pthOne for pthOne in pthSource.rglob("*") if pthOne.is_file() and pthOne.suffix in CODE]:
            strName = pthFile.relative_to(pthSource).as_posix()
            # What Python made from a file stays. Python compares it with the file before it uses it.
            if "__pycache__" not in pthFile.parts and strName not in setNames:
                keep(pthFile, pthKept / strName)
                pthFile.unlink()
        for strName in setNames:
            pthFile, bytRight = pthSource / strName, filSpare.read(f"src/{strName}")
            if pthFile.is_file():
                if pthFile.read_bytes() == bytRight:
                    continue
                keep(pthFile, pthKept / strName)
            pthFile.parent.mkdir(parents=True, exist_ok=True)
            pthNew = pthFile.with_name(pthFile.name + ".new")
            pthNew.write_bytes(bytRight)
            pthNew.replace(pthFile)
    return 0


def keep(pthFile: Path, pthCopy: Path) -> None:
    """Keeps a copy of a file that is not the original."""
    pthCopy.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(pthFile, pthCopy)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except OSError as excError:
        print(excError, file=sys.stderr)
        sys.exit(1)
