# Conveyor inspection and reject line (Allen-Bradley ladder logic)

Parts are checked at an inspection station, their results are tracked in a FIFO,
and failed parts are pushed off at the reject station.

| File | What it is |
|---|---|
| `InspectionLine.L5X` | Program to import into Studio 5000 |
| `LADDER.txt` | Every rung with its comment, plus the tag list |
| `logic.py` | Source of the rungs; `python3 logic.py` rebuilds the two files above |
| `plcsim.py`, `test_logic.py` | Small rung simulator and behaviour checks: `python3 test_logic.py` |

## How it works
- A part passes only if both the height and surface checks are on.
- Results queue in a 20-place FIFO, so several parts can be between the stations.
- Count check: Total = Good + Reject + in transit + removed by hand.
- Fault codes: 1 E-stop, 2 untracked part, 3 tracking full, 4 part lost,
  5 sensor blocked, 6 pusher did not move. A fault needs a manual reset.

## Import
1. Create a CompactLogix project (version 33 or later).
2. Right-click MainTask, Add, Import Program, and pick the `.L5X`.
3. Map the input and output tags to your I/O modules.

## Assumptions and limits
- The pusher is at the reject sensor and can push a part while the belt moves.
- Parts stay in order and are not added or removed between the stations.
- A part coasting onto a sensor after the belt stops is not tracked correctly.
- Tested only with the included simulator, not in Studio 5000, Logix Emulate or on
  a PLC. A real E-stop must also cut power through a safety relay or safety PLC.
