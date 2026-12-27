"""Explicit periodic paths through different arms of a single loop."""
from __future__ import annotations

from .editor_edits import EditError
from .editor_latency import bind_sites
from .editor_paths import path_changes
from .editor_scenarios import path_report


# A request can multiply each selected trace's size. Bound expansion while
# keeping ordinary queries independent of the cost of a periodic pattern.
_MAX_ITERATIONS = 64


def _append(report, pattern, scenarios):
    routes = report["paths"]
    head, starts, combined = None, [], []
    for i in pattern:
        if type(i) is not int or not 0 <= i < len(routes):
            raise EditError(f"invalid loop path index {i!r} in pattern")
        route = routes[i]
        if route["scope"] != "loop" or "path" not in route or "pattern" in route:
            raise EditError(f"pattern requires a concrete loop route at path {i}")
        header = route["backedge"][1]
        if head is not None and head != header:
            raise EditError("all paths in a pattern must return to the same loop header")
        head = header
        starts.append(len(combined))
        combined.extend(route["path"])
    route = {"scope": "loop", "path": combined, "iteration_pattern": "periodic",
             "pattern": pattern, "iteration_starts": starts}
    tables = bind_sites(report["rows"], scenarios)
    period = path_report(route, report["rows"], tables)
    return dict(report, paths=[*routes, period])


def with_pattern(report, request):
    """Append one synthetic trace only to this request's view of the image."""
    if "pattern" not in request:
        return report
    if "path" in request:
        raise EditError("choose either path or pattern")
    pattern = request["pattern"]
    if not isinstance(pattern, list) or not 1 <= len(pattern) <= _MAX_ITERATIONS:
        raise EditError(f"pattern needs a list of 1 to {_MAX_ITERATIONS} loop path indices")
    return _append(report, pattern, request.get("scenarios", {}))


def matching_pattern(before, after, scenarios):
    """Map each phase by branch decisions, never by physical layout."""
    paths = before["paths"]
    if not paths or "pattern" not in paths[-1]:
        return after
    changes = path_changes(paths[:-1], after["paths"])
    pattern = [changes[i]["after"] for i in paths[-1]["pattern"]]
    if None in pattern:
        # Preserve the ordinary paths. The period has no unambiguous
        # counterpart so it cannot contribute a cycle estimate or score.
        return after
    return _append(after, pattern, scenarios)
