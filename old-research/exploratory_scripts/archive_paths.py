"""Shared paths for archived experiments, runnable from the repository root.

Archived outputs stay under old-research. Original competition data and the
active WR movement exports remain shared inputs in the main project.
"""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = ROOT.parent
SOURCE = REPOSITORY_ROOT / 'nfl-big-data-bowl-2027'
ACTIVE_DATA = REPOSITORY_ROOT / 'data'

# Several historical WR studies reuse the active movement extractor. Append so
# archived sibling modules retain precedence when scripts are run directly.
active_scripts = str(REPOSITORY_ROOT / 'exploratory_scripts')
if active_scripts not in sys.path:
    sys.path.append(active_scripts)
