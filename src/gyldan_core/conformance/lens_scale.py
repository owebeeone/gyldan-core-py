"""The scaled lens fixture and a provider-neutral cost measurement.

`scaled_lens_data(copies)` repeats the lens fixture `copies` times. Each copy
is self-contained: its references name records of the same copy. Copy 0 keeps
the fixture's names and copy k > 0 suffixes each name with `~k`. Two kinds of
growth follow from one dataset:

- The director lens scans every project, so its selection grows with the
  number of copies.
- The manager and reviewer lenses are anchored in copy 0, so their selections
  stay the same size while the database around them grows.

`measure_lens_scale(handle, copies)` builds the scaled fixture, checks each
role lens against the `LensGraph` oracle, then applies a fixed series of
commits. After each commit it advances every lens incrementally and computes
the same change as a full `delta`, requires the two to agree, and times both.
It returns plain metrics; it sets no speed limits.
"""

import copy
from time import perf_counter

from gyldan_core import PropertyType as T
from gyldan_core import PropertyValue as V
from gyldan_core.graph import advance, delta, evaluate, evaluate_tracked

from .lens_cases import director_lens, fixture_params, manager_lens, reviewer_lens
from .lens_fixture import LensGraph, _check, build_lens_fixture, load_lens_data

ROLE_LENSES = (
    ("director", director_lens),
    ("manager", manager_lens),
    ("reviewer", reviewer_lens),
)


def scaled_name(name, copy_index):
    return name if copy_index == 0 else f"{name}~{copy_index}"


def scaled_lens_data(copies, data=None):
    """The lens fixture repeated `copies` times; see the module docstring."""
    if copies < 1:
        raise ValueError("copies must be at least 1")
    data = load_lens_data() if data is None else data
    records = []
    for index in range(copies):
        for record in data["records"]:
            values = {
                prop: ({"ref": scaled_name(value["ref"], index)}
                       if isinstance(value, dict) else value)
                for prop, value in record["values"].items()
            }
            records.append({
                "id": scaled_name(record["id"], index),
                "concept": record["concept"],
                "values": values,
            })
    scaled = {key: copy.deepcopy(value) for key, value in data.items() if key != "records"}
    scaled["description"] = f"{data.get('description', 'Lens fixture')} ({copies} copies)"
    scaled["records"] = records
    _check(scaled)
    return scaled


def _committed(handle, work):
    handle.start_transaction()
    try:
        work()
        handle.commit()
    except BaseException:
        if handle.in_transaction():
            handle.rollback()
        raise


def _commits(fixture, copies):
    """The measured commits as (label, work). Far commits need a second copy."""
    far = copies - 1
    ref = lambda name: V(fixture.id(name), T.CONCEPT_INSTANCE)  # noqa: E731

    def retitle(name, title):
        def work(handle):
            handle.get_instance(fixture.id(name)).set_property("title", V(title, T.STRING))
        return work

    def link(handle):
        identity = handle.get_instance(fixture.concepts["TaskComponent"]).create_instance()
        instance = handle.get_instance(identity)
        instance.set_property("task", ref("index_store"))
        instance.set_property("component", ref("auth"))
        instance.set_property("effect", V("changes", T.STRING))

    def project(handle):
        identity = handle.get_instance(fixture.concepts["Project"]).create_instance()
        handle.get_instance(identity).set_property("title", V("Cascade", T.STRING))

    commits = []
    if far:
        # Outside every lens except, for the second, the director's.
        commits.append(("far_issue_retitle",
                        retitle(scaled_name("iss_ui_flicker", far), "Far flicker")))
        commits.append(("far_blocking_retitle",
                        retitle(scaled_name("iss_login_block", far), "Far login block")))
    commits += [
        # A projected field of a record in the manager's selection.
        ("near_issue_retitle", retitle("iss_ui_flicker", "List flickers")),
        # Moves the manager's focus: iss_auth_expiry enters.
        ("focus_move", link),
        # A new record that the director's project scan picks up.
        ("new_project", project),
    ]
    return commits


def _details(names, result):
    return {names[identity]: level.name.lower() for identity, level in result.details().items()}


def measure_lens_scale(handle, copies, clock=perf_counter):
    """Build the scaled fixture in `handle` and measure the role lenses on it.

    `handle` must be empty apart from the provider's own schema. Returns a
    JSON-ready dict. Raises AssertionError if a lens disagrees with the
    oracle or an advance disagrees with the full delta.
    """
    data = scaled_lens_data(copies)
    started = clock()
    fixture = build_lens_fixture(handle, data)
    metrics = {
        "copies": copies,
        "records": len(data["records"]),
        "values": sum(len(record["values"]) for record in data["records"]),
        "build_seconds": clock() - started,
        "lenses": {},
        "commits": [],
    }
    graph = LensGraph(data)
    names = {identity: name for name, identity in fixture.records.items()}

    lenses = {}
    for label, define in ROLE_LENSES:
        expected, selection, by_name = define(graph)
        params = fixture_params(fixture, by_name)
        started = clock()
        result = evaluate(handle, selection, params)
        evaluate_seconds = clock() - started
        found = _details(names, result)
        if found != expected:
            missing = sorted(set(expected.items()) - set(found.items()))
            extra = sorted(set(found.items()) - set(expected.items()))
            raise AssertionError((label, copies, missing[:10], extra[:10]))
        started = clock()
        tracked = evaluate_tracked(handle, selection, params)
        tracked_seconds = clock() - started
        lenses[label] = [selection, params, tracked]
        metrics["lenses"][label] = {
            "selected": len(expected),
            "evaluate_seconds": evaluate_seconds,
            "evaluate_tracked_seconds": tracked_seconds,
        }

    for label, work in _commits(fixture, copies):
        started = clock()
        _committed(handle, lambda: work(handle))
        entry = {"commit": label, "commit_seconds": clock() - started, "lenses": {}}
        now = handle.get_version()
        for lens_label, state in lenses.items():
            selection, params, tracked = state
            start = tracked.result.version
            started = clock()
            moved = advance(handle, tracked)
            advance_seconds = clock() - started
            started = clock()
            full = delta(handle, selection, start, now, params)
            delta_seconds = clock() - started
            if (dict(moved.delta.added) != dict(full.added)
                    or moved.delta.removed != full.removed
                    or dict(moved.delta.updated) != dict(full.updated)):
                raise AssertionError((lens_label, label, copies, "advance differs from delta"))
            state[2] = moved.tracked
            entry["lenses"][lens_label] = {
                "affected": moved.affected,
                "added": len(full.added),
                "removed": len(full.removed),
                "updated": len(full.updated),
                "advance_seconds": advance_seconds,
                "delta_seconds": delta_seconds,
                "work": None if moved.work is None else list(moved.work),
            }
        metrics["commits"].append(entry)
    return metrics
