"""Turn MIPLIB 2017's collection table into a CSV: status, sizes, group and tags of every problem.

    curl -fsSL -o tag_collection.html https://miplib.zib.de/tag_collection.html
    python scripts/problems/miplib_collection_table.py tag_collection.html benchmarks/miplib2017/collection_meta.csv

The tags name the kinds of constraints a problem has (set_partitioning, knapsack, ...); one problem has several.
"""
import csv
import re
import sys
from pathlib import Path

html = Path(sys.argv[1]).read_text()
rows = []
for row in re.findall(r"<tr class=\"(?:odd|even)\">(.*?)</tr>", html, re.S):
    cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
    text = [re.sub(r"<[^>]+>|\s+", " ", c).strip() for c in cells]
    rows.append(dict(instance=text[0], status=text[1], variables=text[2], binaries=text[3], integers=text[4],
                     continuous=text[5], constraints=text[6], group=text[9],
                     tags=" ".join(re.findall(r"label-([a-z_]+)\"", cells[11]))))
with open(sys.argv[2], "w", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
print(f"{len(rows)} problems -> {sys.argv[2]}")
