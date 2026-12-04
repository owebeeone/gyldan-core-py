import json
from pathlib import Path
from uuid import UUID

import pytest

from gyldan_core import CaptureGraph, CaptureLink, CaptureNode, HandleEnum, LayerChange
from gyldan_core import NotAcceptable, NotThere, Version


def test_portable_capture_graph_corpus():
    fixture = Path(__file__).parent / "fixtures/capture-graph.v1.json"
    cases = json.loads(fixture.read_text(encoding="utf-8"))
    for row in cases["valid"]:
        graph = CaptureGraph([CaptureNode(UUID(n["handle"]).bytes, n["change"],
                                          [CaptureLink(*link) for link in n["links"]])
                              for n in row["nodes"]])
        raw = bytes.fromhex(row["hex"])
        version = Version(graph)
        assert version.to_bytes() == raw, row["name"]
        assert Version.from_bytes(raw) == Version.from_text(version.to_text()) == version
        assert hash(version) == hash(Version(graph))
        graph.nodes.clear()
        assert version.to_bytes() == raw
        parents = [(HandleEnum.COW if link.mode else HandleEnum.OVERLAY, version.subview(link.target))
                   for link in version.graph.nodes[-1].links]
        assert Version.compose(version.layers[0], parents) == version
    for row in cases["invalid"]:
        with pytest.raises(NotAcceptable, match="invalid_version"):
            Version.from_bytes(bytes.fromhex(row["hex"]))


def test_path_projection_and_ambiguity():
    def local(i, change):
        return LayerChange(str(UUID(int=i)), change)

    frozen = Version.compose(local(2, 3), [(HandleEnum.COW, Version.compose(local(1, 2)))])
    live = Version.compose(local(1, 5))
    child = Version.compose(local(3, 1), [(HandleEnum.COW, frozen), (HandleEnum.OVERLAY, live)])
    root = local(1, 0).handle_uuid
    with pytest.raises(NotThere, match="ambiguous_branch") as fault:
        child.ancestor(root)
    assert [b.layer.change_number for b in fault.value.candidates] == [2, 5]
    assert child.ancestor(path=[frozen.layers[0].handle_uuid, root]).layers[0] == local(1, 2)
    assert child.ancestor(path=[root]) == live
    with pytest.raises(NotThere, match="unknown_branch"):
        child.ancestor(path=[root, frozen.layers[0].handle_uuid])
    assert child.ancestor(path=[]) == child


def test_graph_changes_keep_distinct_occurrence_cutoffs():
    from gyldan_core.graph import _layer_changes, _occurrence_ranges

    def local(i, change):
        return LayerChange(str(UUID(int=i)), change)

    def capture(earlier):
        left = Version.compose(local(2, 1), [(HandleEnum.OVERLAY, Version.compose(local(1, earlier)))])
        right = Version.compose(local(3, 1), [(HandleEnum.COW, Version.compose(local(1, 5)))])
        return Version.compose(local(4, 1), [(HandleEnum.OVERLAY, left), (HandleEnum.OVERLAY, right)])

    before, after = capture(2), capture(3)
    assert list(_layer_changes(before, after)) == [local(1, 3)]
    assert _occurrence_ranges(before, after) is not None
    # Coalescing the two root occurrences or rewinding a cutoff cannot use
    # local writes alone to classify the effective-value change.
    assert _occurrence_ranges(after, capture(5)) is None
    assert _occurrence_ranges(after, before) is None
