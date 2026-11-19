"""Reusable public-contract tests. Supply the single storage_factory fixture."""

import math
import random

import pytest

from gyldan_core import (
    ROOT_CONCEPT_ID,
    ROOT_PROPERTY_CONCEPT_ID,
    Bound,
    Condition,
    HandleEnum,
    Look,
    NotAcceptable,
    NotAllowed,
    NotThere,
    PropertyKey,
    TestKind,
)
from gyldan_core import (
    PropertyType as T,
)
from gyldan_core import (
    PropertyValue as V,
)
from gyldan_core import (
    Test as Predicate,
)


def _world(factory):
    storage = factory()
    root = storage.get_handle("root")
    root.start_transaction()
    concept = root.get_concept("concept")
    identity = concept.get_concept_builder("Item").build()
    item = root.get_instance(identity)
    item.define_property("value", T.UNKNOWN, False)
    item.define_property("entries", T.UNKNOWN, False)
    instance = item.create_instance()
    root.commit()
    return storage, root, identity, instance


class ModelCases:
    def test_bootstrap_root_name(self, storage_factory):
        store = storage_factory()
        root = store.get_handle("chosen")
        assert store.get_handle("chosen") is root
        assert root.get_concept("concept").get_instance_id() == ROOT_CONCEPT_ID
        assert (
            root.get_concept("property").get_instance_id() == ROOT_PROPERTY_CONCEPT_ID
        )
        with pytest.raises(NotThere):
            store.get_handle("another")

    def test_required_default_keyed_and_history(self, storage_factory):
        _, root, concept, instance = _world(storage_factory)
        root.start_transaction()
        c = root.get_instance(concept)
        definition = c.define_property("optional", T.NULL, False, V(None, T.NULL))
        c.define_property("required", T.NUMBER, True, V(1, T.NUMBER))
        root.commit()
        old = root.get_version()
        value = root.get_instance(instance)
        assert value.get_property("optional") == V(None, T.NULL)
        with pytest.raises(NotAcceptable):
            value.get_property("required")
        with pytest.raises(NotThere):
            value.get_keyed_property("required", 1)
        root.start_transaction()
        assert c.define_property("optional", T.NULL, False) == definition
        root.commit()
        with pytest.raises(NotThere):
            value.get_property("optional")
        assert root.at(old).get_instance(instance).get_property("optional") == V(
            None, T.NULL
        )

    def test_typed_keys_and_bigints(self, storage_factory):
        _, root, _, instance = _world(storage_factory)
        root.start_transaction()
        obj = root.get_instance(instance)
        for index, key in enumerate((1, 1.0, True, "1", 1 << 300, "a\0b")):
            obj.set_keyed_property("entries", key, V(index, T.BIGINT))
        obj.set_keyed_property("entries", -0.0, V(999, T.BIGINT))
        root.commit()
        for index, key in enumerate((1, 1.0, True, "1", 1 << 300, "a\0b")):
            assert obj.get_keyed_property("entries", key) == V(index, T.BIGINT)
        assert obj.get_keyed_property("entries", 0.0) == V(999, T.BIGINT)
        for key in (float("nan"), (), b"a"):
            with pytest.raises(NotAcceptable):
                obj.get_keyed_property("entries", key)

    def test_transaction_rollback_noop_and_bits(self, storage_factory):
        _, root, _, instance = _world(storage_factory)
        obj = root.get_instance(instance)
        before = root.get_version()
        root.start_transaction()
        obj.set_property("value", V(-0.0, T.NUMBER))
        root.rollback()
        assert root.get_version() == before
        with pytest.raises(NotThere):
            obj.get_property("value")
        root.start_transaction()
        obj.set_property("value", V(-0.0, T.NUMBER))
        negative = root.commit()
        root.start_transaction()
        obj.set_property("value", V(0.0, T.NUMBER))
        assert root.commit() == negative + 1
        root.start_transaction()
        obj.set_property("value", V(3, T.NUMBER))
        obj.set_property("value", V(0.0, T.NUMBER))
        assert root.commit() == negative + 1
        assert (
            math.copysign(
                1, root.record_at(instance, negative).get_property("value").value
            )
            < 0
        )

    def test_commit_revalidates_writes_after_schema_restoration(self, storage_factory):
        _, root, concept, instance = _world(storage_factory)
        owner = root.get_instance(concept)
        record = root.get_instance(instance)
        original = V(1, T.NUMBER)
        root.start_transaction()
        definition = owner.define_property("value", T.NUMBER, False)
        record.set_property("value", original)
        change = root.commit()
        before = root.get_version()

        root.start_transaction()
        owner.define_property("value", T.STRING, False)
        record.set_property("value", V("temporary", T.STRING))
        owner.define_property("value", T.NUMBER, False)
        with pytest.raises(NotAcceptable):
            root.commit()

        assert not root.in_transaction()
        assert root.get_version() == before
        assert record.get_property("value") == original
        assert root.get_instance(definition).get_property("property_type") == V(
            T.NUMBER.value, T.STRING
        )

        root.start_transaction()
        owner.define_property("value", T.STRING, False)
        record.set_property("value", V("temporary", T.STRING))
        owner.define_property("value", T.NUMBER, False)
        replacement = V(2, T.NUMBER)
        record.set_property("value", replacement)
        assert root.commit() == change + 1
        assert record.get_property("value") == replacement

    def test_builder_refusal_is_atomic_and_consumed(self, storage_factory):
        _, root, concept, _ = _world(storage_factory)
        root.start_transaction()
        builder = root.get_instance(concept).get_concept_builder("")
        builder.set_property("undefined", V(1, T.NUMBER))
        before = tuple(root.instances_of(concept))
        with pytest.raises(NotAcceptable):
            builder.build()
        assert [x.get_instance_id() for x in root.instances_of(concept)] == [
            x.get_instance_id() for x in before
        ]
        good = root.get_instance(concept).get_concept_builder("")
        good.set_property("value", V(1 << 1000, T.BIGINT))
        identity = good.build()
        for action in (good.build, lambda: good.set_property("value", V(2, T.NUMBER))):
            with pytest.raises(NotAllowed):
                action()
        root.commit()
        assert root.get_instance(identity).get_property("value").value == 1 << 1000

    @pytest.mark.parametrize("mode", list(HandleEnum))
    def test_child_snapshot_local_counters_merge(self, storage_factory, mode):
        _, root, _, instance = _world(storage_factory)
        root.start_transaction()
        root.get_instance(instance).set_property("value", V(10, T.NUMBER))
        root.commit()
        child = root.create_handle(mode)
        assert child.get_version().layers[0].change_number == 0
        child.start_transaction()
        captured = child.get_version()
        root.start_transaction()
        root.get_instance(instance).set_property("value", V(20, T.NUMBER))
        root.commit()
        assert child.get_version() == captured
        assert child.get_instance(instance).get_property("value") == V(10, T.NUMBER)
        child.get_instance(instance).set_property("value", V(30, T.NUMBER))
        assert child.commit() == 1
        assert child.at(1).get_instance(instance).get_property("value") == V(
            30, T.NUMBER
        )
        number = child.merge()
        assert root.get_instance(instance).get_property("value") == V(30, T.NUMBER)
        assert child.merge() == number

    def test_selected_inherited_cow_value(self, storage_factory):
        _, root, _, instance = _world(storage_factory)
        root.start_transaction()
        root.get_instance(instance).set_property("value", V(10, T.NUMBER))
        root.commit()
        child = root.create_handle(HandleEnum.COW)
        root.start_transaction()
        root.get_instance(instance).set_property("value", V(20, T.NUMBER))
        root.commit()
        child.merge_to_parent({PropertyKey(instance, "value", None)})
        assert root.get_instance(instance).get_property("value") == V(10, T.NUMBER)

    def test_local_history_and_fixed_bounds(self, storage_factory):
        _, root, _, instance = _world(storage_factory)
        written = []
        for n in range(5):
            root.start_transaction()
            root.get_instance(instance).set_property("value", V(n, T.NUMBER))
            written.append(root.commit())
        assert root.previous(instance).get_property("value") == V(3, T.NUMBER)
        assert root.last_change_number(instance) == root.get_version().layers[0]
        history = list(root.iterator_for({PropertyKey(instance, "value", None)}))
        assert [
            h.get_instance(instance).get_property("value").value for h in history
        ] == list(range(5))
        assert history[2].at(written[0]).get_instance(instance).get_property("value").value == 0
        for n in (-1, 999):
            with pytest.raises(NotThere):
                root.at(n)

    def test_nan_numeric_queries_and_no_defaults(self, storage_factory):
        _, root, concept, instance = _world(storage_factory)
        root.start_transaction()
        root.get_instance(concept).define_property(
            "fallback", T.NUMBER, False, V(7, T.NUMBER)
        )
        root.get_instance(instance).set_property("value", V(float("nan"), T.NUMBER))
        root.commit()

        def query(test, name="value"):
            return list(root.find(concept, Condition.leaf(Look(name), test)))

        assert len(query(Predicate(TestKind.EXISTS))) == 1
        with pytest.raises(NotAcceptable, match="no_order"):
            Predicate(TestKind.EQUAL, (V(float("nan"), T.NUMBER),))
        assert not query(Predicate(TestKind.RANGE))
        assert not query(Predicate(TestKind.EXISTS), "fallback")
        root.start_transaction()
        root.get_instance(instance).set_property("value", V((1 << 53) + 1, T.BIGINT))
        root.commit()
        assert not query(Predicate(TestKind.EQUAL, (V(float(1 << 53), T.NUMBER),)))
        assert query(
            Predicate(TestKind.RANGE, lower=Bound(V(float(1 << 53), T.NUMBER), False))
        )

    def test_query_membership_metadata_and_original_handle(self, storage_factory):
        _, root, concept, instance = _world(storage_factory)
        root.start_transaction()
        root.get_instance(instance).set_property("value", V(1, T.NUMBER))
        cursor = root.find(
            concept, Condition.leaf(Look("value"), Predicate(TestKind.EXISTS))
        )
        match = next(iter(cursor))
        metadata = cursor.metadata(match)
        assert match.get_handle() is root
        assert metadata.class_available
        assert metadata.query_view.transaction_uuid is not None
        assert metadata.class_schema_view == root.get_version()
        root.get_instance(concept).define_property("new", T.STRING, False)
        assert "new" not in {p.name for p in metadata.descriptors[concept].properties}
        root.rollback()
        assert len(list(cursor)) == 1
        with pytest.raises(NotThere):
            match.get_property("value")

    def test_new_concept_metadata_unavailable_until_commit(self, storage_factory):
        store = storage_factory()
        root = store.get_handle("root")
        root.start_transaction()
        concept = root.get_concept("concept").get_concept_builder("Pending").build()
        identity = root.get_instance(concept).create_instance()
        cursor = root.instances_of(concept)
        match = next(iter(cursor))
        assert match.get_instance_id() == identity
        assert not cursor.metadata(match).class_available
        root.commit()
        assert not cursor.metadata(match).class_available
        current = root.instances_of(concept)
        assert current.metadata(next(iter(current))).class_available

    @pytest.mark.parametrize("first", list(HandleEnum))
    def test_seven_layer_seeded_oracle(self, storage_factory, first):
        """Independent slot model; frozen parent maps for COW, recursion for overlay."""
        _, root, _, instance = _world(storage_factory)
        handles = [root]
        parents = [None]
        modes = [None]
        local = [{}]
        frozen = [None]
        deleted = object()

        def visible(index):
            if index == 0:
                result = {}
            elif modes[index] is HandleEnum.COW:
                result = dict(frozen[index])
            else:
                result = visible(parents[index])
            result.update(local[index])
            return {key: value for key, value in result.items() if value is not deleted}

        for branch in range(2):
            parent = 0
            for depth in range(3):
                mode = (
                    first
                    if depth == 0
                    else (
                        HandleEnum.OVERLAY
                        if first is HandleEnum.COW
                        else HandleEnum.COW
                    )
                )
                frozen.append(visible(parent))
                handles.append(handles[parent].create_handle(mode))
                parents.append(parent)
                modes.append(mode)
                local.append({})
                parent = len(handles) - 1
        rng = random.Random(91873)
        history = [[] for _ in handles]
        for step in range(350):
            index = rng.randrange(7)
            handle = handles[index]
            if step % 11 == 0 and index:
                handle.merge_to_parent({PropertyKey(instance, "entries", 0)})
                values = visible(index)
                if 0 in values:
                    if visible(parents[index]).get(0) != values[0]:
                        local[parents[index]][0] = values[0]
                elif 0 in visible(parents[index]):
                    local[parents[index]][0] = deleted
            else:
                handle.start_transaction()
                start = visible(index)
                key, value = rng.randrange(4), rng.randrange(10000)
                handle.get_instance(instance).set_keyed_property(
                    "entries", key, V(value, T.BIGINT)
                )
                if step % 9 == 0:
                    handle.rollback()
                else:
                    handle.commit()
                    if start.get(key) != value:
                        local[index][key] = value
                history[index].append((handle.get_version(), visible(index)))
            for reader, h in enumerate(handles):
                expected = visible(reader)
                for key in range(4):
                    try:
                        actual = (
                            h.get_instance(instance)
                            .get_keyed_property("entries", key)
                            .value
                        )
                    except NotThere:
                        assert key not in expected, (step, reader, key)
                    else:
                        assert actual == expected[key], (step, reader, key)
        for index, snapshots in enumerate(history):
            for version, expected in snapshots[::13]:
                fixed = handles[index].at(version)
                for key, value in expected.items():
                    assert (
                        fixed.get_instance(instance)
                        .get_keyed_property("entries", key)
                        .value
                        == value
                    )
