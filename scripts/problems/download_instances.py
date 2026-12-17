"""Download the problems of the experiments into data/raw/.

    python scripts/problems/download_instances.py                                           # all 306 problems
    python scripts/problems/download_instances.py benchmarks/miplib2017/batches/hard_1.txt  # the problems of one list

Files that are already there are skipped. Sources:
- MIPLIB 2017: one file per problem, from miplib.zib.de.
- Distributional MIPLIB: Hugging Face, dataset weiminhu/D-MIPLIB. One CSV file holds a whole test set, so we read
  only its first 40 MB. The number in our file name is the problem's number in that file: GISP_hard_003 is
  problem 3 of GISP/hard.
"""
import ast
import csv
import gzip
import io
import sys
import urllib.request
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIPLIB_URL = "https://miplib.zib.de/WebData/instances/{}"
DMIPLIB_URL = "https://huggingface.co/datasets/weiminhu/D-MIPLIB/resolve/main/{}/{}/test.csv"
DMIPLIB_BYTES = 40_000_000
csv.field_size_limit(1 << 31)  # one CSV cell holds a whole problem


def read_list(path: Path) -> list[Path]:
    lines = [line.strip() for line in path.read_text().splitlines()]
    return [ROOT / line for line in lines if line and not line.startswith("#")]


def download_miplib(target: Path) -> None:
    part = target.with_name(target.name + ".part")  # a stopped download must not look like a finished one
    urllib.request.urlretrieve(MIPLIB_URL.format(target.name), part)
    part.rename(target)


def download_dmiplib(application: str, level: str, targets: list[Path]) -> None:
    request = urllib.request.Request(DMIPLIB_URL.format(application, level),
                                     headers={"Range": f"bytes=0-{DMIPLIB_BYTES - 1}"})
    with urllib.request.urlopen(request) as response:
        text = response.read(DMIPLIB_BYTES).decode("utf-8", errors="replace")
    wanted = {int(t.name.split(".")[0].rsplit("_", 1)[1]): t for t in targets}
    for row in list(csv.reader(io.StringIO(text)))[1:-1]:  # without the header and the last row, which may be cut
        if len(row) >= 2 and row[0].isdigit() and int(row[0]) in wanted:
            problem = ast.literal_eval(row[1])  # the cell is a Python bytes literal
            with gzip.open(wanted[int(row[0])], "wb") as f:
                f.write(problem)


lists = [Path(a) for a in sys.argv[1:]] or sorted((ROOT / "benchmarks").glob("*/batches/*.txt"))
problems = sorted({p for path in lists for p in read_list(path)})
missing = [p for p in problems if not p.exists()]
print(f"{len(problems)} problems, {len(problems) - len(missing)} already there")

dmiplib = defaultdict(list)  # (application, level) -> files to write, because one download gives several problems
for p in missing:
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.parent.name == "dmiplib":
        application, level, _ = p.name.split(".")[0].rsplit("_", 2)
        dmiplib[application, level].append(p)
    else:
        print(p.name, flush=True)
        download_miplib(p)
for (application, level), targets in dmiplib.items():
    print(f"{application}/{level}: {len(targets)} problems", flush=True)
    download_dmiplib(application, level, targets)

failed = [p.name for p in problems if not p.exists()]
print("done" if not failed else f"not found: {failed}")
