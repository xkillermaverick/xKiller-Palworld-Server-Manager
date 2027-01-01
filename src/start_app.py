"""The first file of the finished program. The small program made from packaging/starter.c runs it.

It lies beside the package and not inside it, so that Python finds the app in this folder.
"""

import sys
from pathlib import Path

# The small program starts Python in its careful mode, in which it looks in no folder that it was not told about.
strHere = str(Path(__file__).resolve().parent)
sys.strProgramFolder = str(Path(strHere).parents[1])
if strHere not in sys.path:
    sys.path.insert(0, strHere)

from xkpal.start import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
