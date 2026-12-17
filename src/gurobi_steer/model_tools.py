"""Read-only inspection of a loaded gurobipy model, for the agent's observe tools.

Works the same for MPS and code instances because it only looks at the model.
Names are grouped by template: numeric tokens become '#', so
`reserved_capacity_59_997` belongs to group `reserved_capacity_#_#`.
"""
from __future__ import annotations

import fnmatch
import re
from collections import Counter, defaultdict

import numpy as np

from .features import static_features

_NUM = re.compile(r"(?<![A-Za-z])-?\d+(?:\.\d+)?")


def literal_brackets(pattern: str) -> str:
    """Make '[' match itself: model names such as x[r,Client] use brackets, which fnmatch reads as a character set."""
    return pattern.replace("[", "[[]")


def name_template(name: str) -> str:
    return _NUM.sub("#", name)


def _fmt(x: float) -> str:
    return f"{x:.6g}"


def classify_row(coefs: np.ndarray, vtypes: list[str], sense: str, rhs: float) -> str:
    """Simplified MIPLIB-style constraint class of one row."""
    n = len(coefs)
    if n == 0:
        return "empty"
    binary = all(t == "B" for t in vtypes)
    integer = all(t in "BI" for t in vtypes)
    continuous = all(t == "C" for t in vtypes)
    unit = np.all(coefs == 1.0)
    if n == 1:
        return "singleton"
    if n == 2 and any(t == "B" for t in vtypes) and not binary:
        return "variable_bound"
    if binary and unit:
        if rhs == 1:
            return {"=": "set_partitioning", "<": "set_packing", ">": "set_covering"}[sense]
        if float(rhs).is_integer():
            return "cardinality"
    if binary and sense != "=" and np.all(coefs == np.round(coefs)):
        return "binary_knapsack" if np.all(coefs > 0) else "binary_general"
    if integer:
        return "integer_knapsack" if np.all(coefs > 0) else "integer_general"
    if n == 2 and continuous and sorted(np.abs(coefs)) == [1.0, 1.0] and coefs[0] * coefs[1] < 0:
        return "precedence"
    if continuous:
        return "continuous"
    return "mixed_binary" if any(t == "B" for t in vtypes) else "mixed_general"


class ModelInspector:
    def __init__(self, model):
        self.model = model
        self.vars = model.getVars()
        self.constrs = model.getConstrs()
        self.vtypes = model.getAttr("VType", self.vars)
        self.var_names = model.getAttr("VarName", self.vars)
        self.con_names = model.getAttr("ConstrName", self.constrs)
        self.senses = model.getAttr("Sense", self.constrs)
        self.rhs = model.getAttr("RHS", self.constrs)
        self.A = model.getA().tocsr()
        self.Ac = self.A.tocsc()
        self._classes = None

    # -- row helpers -------------------------------------------------
    def _row(self, i: int):
        start, end = self.A.indptr[i], self.A.indptr[i + 1]
        return self.A.indices[start:end], self.A.data[start:end]

    def row_classes(self) -> list[str]:
        if self._classes is None:
            self._classes = []
            for i in range(len(self.constrs)):
                cols, coefs = self._row(i)
                self._classes.append(classify_row(coefs, [self.vtypes[j] for j in cols], self.senses[i], self.rhs[i]))
        return self._classes

    # -- tools -------------------------------------------------------
    def summary(self) -> dict:
        out = static_features(self.model)
        out["constraint_classes"] = dict(Counter(self.row_classes()).most_common())
        out["variable_groups"] = len({name_template(n) for n in self.var_names})
        out["constraint_groups"] = len({name_template(n) for n in self.con_names})
        return out

    def groups(self) -> dict:
        """Name-template groups, largest first; at most MAX_GROUPS per kind (the rest summarized)."""
        var_groups: dict[str, list[int]] = defaultdict(list)
        for j, name in enumerate(self.var_names):
            var_groups[name_template(name)].append(j)
        con_groups: dict[str, list[int]] = defaultdict(list)
        for i, name in enumerate(self.con_names):
            con_groups[name_template(name)].append(i)
        lb = np.array(self.model.getAttr("LB", self.vars))
        ub = np.array(self.model.getAttr("UB", self.vars))
        obj = np.array(self.model.getAttr("Obj", self.vars))
        classes = self.row_classes()
        variables = []
        for tpl, idx in sorted(var_groups.items(), key=lambda kv: -len(kv[1])):
            idx_arr = np.array(idx)
            variables.append({
                "template": tpl, "count": len(idx), "example": self.var_names[idx[0]],
                "types": dict(Counter(self.vtypes[j] for j in idx)),
                "lb_range": [_fmt(lb[idx_arr].min()), _fmt(lb[idx_arr].max())],
                "ub_range": [_fmt(ub[idx_arr].min()), _fmt(ub[idx_arr].max())],
                "objective_range": [_fmt(obj[idx_arr].min()), _fmt(obj[idx_arr].max())],
                "nnz_per_column_mean": round(float(np.diff(self.Ac.indptr)[idx_arr].mean()), 2),
            })
        constraints = []
        for tpl, idx in sorted(con_groups.items(), key=lambda kv: -len(kv[1])):
            lengths = [self.A.indptr[i + 1] - self.A.indptr[i] for i in idx]
            constraints.append({
                "template": tpl, "count": len(idx), "example": self.con_names[idx[0]],
                "senses": dict(Counter(self.senses[i] for i in idx)),
                "classes": dict(Counter(classes[i] for i in idx)),
                "terms_per_row": [int(min(lengths)), round(float(np.mean(lengths)), 1), int(max(lengths))],
                "rhs_range": [_fmt(min(self.rhs[i] for i in idx)), _fmt(max(self.rhs[i] for i in idx))],
            })
        return {"variable_groups": _cap_groups(variables), "constraint_groups": _cap_groups(constraints)}

    def show_rows(self, pattern: str, limit: int = 5, max_terms: int = 25) -> list[str]:
        out = []
        for i, name in enumerate(self.con_names):
            if not fnmatch.fnmatchcase(name, literal_brackets(pattern)):
                continue
            cols, coefs = self._row(i)
            terms = [f"{_fmt(c)} {self.var_names[j]}" for j, c in zip(cols[:max_terms], coefs[:max_terms])]
            more = f" + ... ({len(cols) - max_terms} more terms)" if len(cols) > max_terms else ""
            sense = {"<": "<=", ">": ">=", "=": "="}[self.senses[i]]
            out.append(f"{name} [{self.row_classes()[i]}]: {' + '.join(terms)}{more} {sense} {_fmt(self.rhs[i])}")
            if len(out) >= limit:
                break
        return out

    def show_columns(self, pattern: str, limit: int = 5, max_entries: int = 15) -> list[str]:
        out = []
        for j, name in enumerate(self.var_names):
            if not fnmatch.fnmatchcase(name, literal_brackets(pattern)):
                continue
            v = self.vars[j]
            start, end = self.Ac.indptr[j], self.Ac.indptr[j + 1]
            entries = [f"{self.con_names[i]}:{_fmt(c)}" for i, c in zip(self.Ac.indices[start:end][:max_entries], self.Ac.data[start:end][:max_entries])]
            more = f", ... ({end - start - max_entries} more)" if end - start > max_entries else ""
            out.append(f"{name} type={v.VType} bounds=[{_fmt(v.LB)}, {_fmt(v.UB)}] obj={_fmt(v.Obj)} appears in {end - start} rows: {', '.join(entries)}{more}")
            if len(out) >= limit:
                break
        return out


MAX_GROUPS = 40


def _cap_groups(groups: list[dict]) -> list[dict]:
    if len(groups) <= MAX_GROUPS:
        return groups
    rest = groups[MAX_GROUPS:]
    return groups[:MAX_GROUPS] + [{"template": f"... {len(rest)} smaller groups not shown",
                                   "count": sum(g["count"] for g in rest)}]
