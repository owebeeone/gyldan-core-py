"""Seeded Query conformance against a separate slot/transaction oracle."""

import math
import random

import pytest

from gyldan_core import (
    Bound, Condition, HandleEnum, Look, NotAcceptable, PropertyKey, QueryKey, SortTerm,
    WriterBusy,
)
from gyldan_core import PropertyType as T
from gyldan_core import PropertyValue as V
from gyldan_core import Test as Predicate

from .cases import _world


class QueryCases:
    # Set where a merge into a child also needs the root handle's writer.
    merges_need_root_writer = False

    def test_bytes_compare_and_find_substrings_without_conflating_text_or_missing(self, storage_factory):
        _, root, concept_id, missing = _world(storage_factory)
        root.start_transaction()
        concept = root.get_instance(concept_id)
        concept.define_property("blob", T.BYTES, False)
        concept.define_property("default_blob", T.BYTES, False, V(b"\x00\xff", T.BYTES))
        definition = root.get_instance(concept.define_property("parts", T.UNKNOWN, False))
        definition.set_property("shape", V("list", T.STRING))
        definition.set_property("element_type", V(T.BYTES.value, T.STRING))
        parts = b"\x80\x00\xff"
        rows = {}
        for value in (b"\xff", b"", b"\x7f", b"\x80", parts):
            identity = concept.create_instance()
            row = root.get_instance(identity)
            row.set_property("blob", V(value, T.BYTES))
            rows[value] = identity
        root.get_instance(rows[parts]).set_keyed_property("parts", 0, V(parts, T.BYTES))
        root.get_instance(rows[parts]).set_property("value", V(parts, T.BYTES))
        root.get_instance(rows[b"\x80"]).set_property("value", V("\x00ÿ", T.STRING))
        root.commit()

        def found(condition, *, order=()):
            return [row.get_instance_id() for row in root.find(concept_id, condition, order=order)]

        assert root.get_instance(missing).get_property("default_blob") == V(b"\x00\xff", T.BYTES)
        assert found(Condition.leaf("blob", Predicate.equals(V(b"", T.BYTES)))) == [rows[b""]]
        assert set(found(Condition.leaf("blob", Predicate.substring(V(b"", T.BYTES))))) == set(
            rows.values()
        )
        assert found(Condition.leaf("blob", Predicate.substring(V(b"\x00\xff", T.BYTES)))) == [
            rows[parts]
        ]
        suffix = Predicate.substring(V(b"\xff", T.BYTES))
        assert found(Condition.leaf("parts", Look.entry(0), suffix)) == [rows[parts]]
        assert found(Condition.leaf("value", Predicate.substring(V(b"\x00\xff", T.BYTES)))) == [
            rows[parts]
        ]
        assert found(Condition.leaf("value", Predicate.substring(V("\x00ÿ", T.STRING)))) == [
            rows[b"\x80"]
        ]
        assert found(
            Condition.leaf("blob", Predicate.in_range(Bound(V(b"\x80", T.BYTES)))),
            order=(SortTerm("blob"),),
        ) == [rows[b"\x80"], rows[parts], rows[b"\xff"]]
        assert found(Condition.all_of(), order=(SortTerm("blob"),)) == [
            *(rows[value] for value in sorted(rows)), missing,
        ]
        with pytest.raises(NotAcceptable, match="invalid_condition"):
            found(Condition.leaf("parts", Look.any_entry(), suffix))
        with pytest.raises(NotAcceptable, match="wrong_value_kind"):
            found(Condition.leaf("blob", Predicate.substring(V("text", T.STRING))))

    def test_ordered_queries_capture_values_and_break_ties_by_identity(self, storage_factory):
        _, root, concept_id, _ = _world(storage_factory)
        root.start_transaction()
        concept = root.get_instance(concept_id)
        concept.define_property("rank", T.NUMBER, False, V(50, T.NUMBER))
        concept.define_property("title", T.STRING, False)
        concept.define_property("flag", T.BOOLEAN, False)
        concept.define_property("reference", T.CONCEPT_INSTANCE, False)
        root.commit()
        values = (
            (None, "z"), (math.nan, "a"), (2**53, "é"),
            (float(2**53), "é"), (2**53 + 1, "a"),
            (-math.inf, "a"), (math.inf, "a"),
        )
        root.start_transaction()
        rows = []
        concept = root.get_instance(concept_id)
        for index, (rank, title) in enumerate(values):
            identity = concept.create_instance()
            row = root.get_instance(identity)
            row.set_property("title", V(title, T.STRING))
            if index < 2:
                row.set_property("flag", V(index == 0, T.BOOLEAN))
            if rank is not None:
                row.set_property("rank", V(rank, T.NUMBER))
            rows.append(identity)
        root.commit()
        missing = [rows[1], rows[0]]
        equal = sorted(rows[2:4])
        present = [rows[6], rows[4], *equal, rows[5]]
        condition = Condition.leaf("title", Look.single_value(), Predicate.exists())
        order = (SortTerm("rank", descending=True), SortTerm("title"))

        def found(handle, order=order):
            cursor = handle.find(concept_id, condition, order=order)
            return [instance.get_instance_id() for instance in cursor]

        assert found(root) == present + missing
        assert found(root, (SortTerm("rank", True, "first"), SortTerm("title"))) == (
            missing + present
        )
        assert found(root, (SortTerm("flag"),)) == [rows[1], rows[0], *sorted(rows[2:])]
        fixed = root.at(root.get_version())
        retained = root.find(concept_id, condition, order=order)
        root.start_transaction()
        root.get_instance(rows[0]).set_property("rank", V(math.inf, T.NUMBER))
        assert found(root) == [rows[6], rows[0], *present[1:], rows[1]]
        assert found(fixed) == present + missing
        assert [row.get_instance_id() for row in retained] == present + missing
        root.rollback()
        assert found(root) == present + missing
        with pytest.raises(NotAcceptable, match="invalid_query_order"):
            root.find(concept_id, Condition.any_of(), order=(SortTerm("reference"),))

    def test_ordered_lists_compare_visible_entries_in_index_order(self, storage_factory):
        _, root, concept_id, unset = _world(storage_factory)
        root.start_transaction()
        concept = root.get_instance(concept_id)
        definition = concept.define_property("path", T.NUMBER, False)
        root.get_instance(definition).set_property("shape", V("list", T.STRING))
        root.commit()

        root.start_transaction()
        rows = []
        for entries in (
            ((0, 2), (1, 1)),
            ((2, 10), (0, 1)),
            ((0, 1),),
            ((0, 1), (1, 2)),
            ((0, 1.0), (4, 2.0)),
            (),
            ((0, 0), (1, math.nan)),
        ):
            identity = concept.create_instance()
            row = root.get_instance(identity)
            for key, number in entries:
                row.set_keyed_property("path", key, V(number, T.NUMBER))
            rows.append(identity)
        root.commit()

        def found(handle, term):
            return [
                row.get_instance_id()
                for row in handle.find(concept_id, Condition.all_of(), order=(term,))
            ]

        missing = sorted([unset, *rows[5:]])
        equal = sorted(rows[3:5])
        ascending = [rows[2], *equal, rows[1], rows[0]]
        assert found(root, SortTerm("path")) == ascending + missing
        assert found(root, SortTerm("path", descending=True, missing="first")) == [
            *missing, rows[0], rows[1], *equal, rows[2],
        ]
        fixed = root.at(root.get_version())
        root.start_transaction()
        root.get_instance(rows[2]).set_keyed_property("path", 0, V(5, T.NUMBER))
        assert found(root, SortTerm("path")) == ascending[1:] + [rows[2]] + missing
        assert found(fixed, SortTerm("path")) == ascending + missing
        root.rollback()

    @pytest.mark.parametrize(
        "kind, entries",
        [
            (T.STRING, (("é",), ("a", "z"), ("a",))),
            (T.BYTES, ((b"\xff",), (b"\x80", b"\x00"), (b"\x80",))),
            (T.BOOLEAN, ((True,), (False, True), (False,))),
        ],
    )
    def test_ordered_lists_use_declared_element_type(self, storage_factory, kind, entries):
        _, root, concept_id, unset = _world(storage_factory)
        root.start_transaction()
        concept = root.get_instance(concept_id)
        definition = root.get_instance(concept.define_property("path", T.UNKNOWN, False))
        definition.set_property("shape", V("list", T.STRING))
        definition.set_property("element_type", V(kind.value, T.STRING))
        root.commit()

        root.start_transaction()
        rows = []
        for path in entries:
            identity = concept.create_instance()
            row = root.get_instance(identity)
            for key, component in enumerate(path):
                row.set_keyed_property("path", key, V(component, kind))
            rows.append(identity)
        root.commit()

        found = root.find(concept_id, Condition.all_of(), order=(SortTerm("path"),))
        assert [row.get_instance_id() for row in found] == [*reversed(rows), unset]

    @pytest.mark.parametrize("descending,missing", [(1, "last"), (False, "middle")])
    def test_ordered_query_rejects_unchecked_terms(self, storage_factory, descending, missing):
        class UncheckedSortTerm(SortTerm):
            def __post_init__(self):
                pass

        _, root, concept_id, _ = _world(storage_factory)
        root.start_transaction()
        root.get_instance(concept_id).define_property("rank", T.NUMBER, False)
        root.commit()

        term = UncheckedSortTerm("rank", descending, missing)
        with pytest.raises(NotAcceptable, match="invalid_query_order"):
            root.find(concept_id, Condition.all_of(), order=(term,))

    @pytest.mark.parametrize("seed", [28417, 97103])
    def test_random_queries_during_layered_transactions(self, storage_factory, seed):
        """Open transactions, merges, tombstones, frozen views and mixed values.

        The oracle neither reads provider state nor calls its evaluator. Conditions
        are generated alongside independent Python predicates, avoiding a second
        interpreter of the production AST that could repeat its dispatch errors.
        """
        _, root, concept, first = _world(storage_factory)
        root.start_transaction()
        identities = [first] + [
            root.get_instance(concept).create_instance() for _ in range(3)
        ]
        root.commit()
        handles, parents, modes = [root], [None], [None]
        local, frozen = [{}], [None]
        active = {}
        deleted = object()
        rng = random.Random(seed)
        keys = [QueryKey(k) for k in (None, True, 1, 1.0, "a", 1 << 100)]
        slots = [(i, "value", keys[0]) for i in identities]
        slots += [(i, "entries", k) for i in identities for k in keys[1:]]

        def committed(index):
            base = (
                {}
                if index == 0
                else dict(frozen[index])
                if modes[index] is HandleEnum.COW
                else committed(parents[index])
            )
            base.update(local[index])
            return base

        def visible(index):
            if index not in active:
                return committed(index)
            base, pending = active[index]
            return base | pending

        for branch in range(2):
            parent = 0
            for depth in range(3):
                mode = HandleEnum.COW if (branch + depth) % 2 else HandleEnum.OVERLAY
                frozen.append(committed(parent))
                handles.append(handles[parent].create_handle(mode))
                parents.append(parent)
                modes.append(mode)
                local.append({})
                parent = len(handles) - 1

        values = [V(n, T.BIGINT) for n in (-1 << 120, -1, 0, 1, (1 << 53) + 1)]
        values += [
            V(n, T.NUMBER) for n in (-math.inf, -0.0, 1.0, float(1 << 53), math.inf)
        ]
        values += [
            V("", T.STRING),
            V("a\0b", T.STRING),
            V("z", T.STRING),
            V(True, T.BOOLEAN),
            V(False, T.BOOLEAN),
            V(None, T.NULL),
            V(None, T.CONCEPT_INSTANCE),
            V(first, T.CONCEPT_INSTANCE),
        ]
        stored_values = [*values, V(float("nan"), T.NUMBER)]
        absent = object()
        saved = []
        touched = [set() for _ in handles]
        versions = [h.get_version().layers[0].change_number for h in handles]
        history = [{} for _ in handles]

        def family(value):
            return (
                "numeric"
                if value.property_type in (T.NUMBER, T.BIGINT)
                else value.property_type
            )

        def same_number_or_kind(a, b):
            return family(a) == family(b) and a.value == b.value

        def matches(value, kind, args):
            if kind == "exists":
                return True
            if kind == "equals":
                return same_number_or_kind(value, args[0])
            if kind == "in":
                return any(same_number_or_kind(value, other) for other in args)
            if value.property_type in (T.NULL, T.CONCEPT_INSTANCE):
                return False
            if type(value.value) is float and math.isnan(value.value):
                return False
            lower, upper = args
            return all(
                bound is None
                or (
                    family(value) == family(bound.value)
                    and (
                        (
                            value.value >= bound.value.value
                            if bound.inclusive
                            else value.value > bound.value.value
                        )
                        if is_lower
                        else (
                            value.value <= bound.value.value
                            if bound.inclusive
                            else value.value < bound.value.value
                        )
                    )
                )
                for is_lower, bound in ((True, lower), (False, upper))
            )

        def condition(depth=0):
            if depth < 2 and rng.randrange(3) == 0:
                children = [condition(depth + 1) for _ in range(rng.randrange(4))]
                if rng.randrange(2):
                    return Condition.all_of(
                        *(c for c, _ in children)
                    ), lambda data, i: all(f(data, i) for _, f in children)
                return Condition.any_of(*(c for c, _ in children)), lambda data, i: any(
                    f(data, i) for _, f in children
                )
            if depth < 2 and rng.randrange(5) == 0:
                child, evaluate = condition(depth + 1)
                return Condition.negation(child), lambda data, i: not evaluate(data, i)
            name = rng.choice(("value", "entries"))
            look_kind = rng.randrange(3)
            key = keys[0] if look_kind == 0 else rng.choice(keys[1:])
            look = (
                Look.single_value()
                if look_kind == 0
                else Look.entry(key)
                if look_kind == 1
                else Look.any_entry()
            )
            kind = rng.choice(("exists", "equals", "in", "range"))
            if kind == "exists":
                predicate, args = Predicate.exists(), ()
            elif kind == "equals":
                args = (rng.choice(values),)
                predicate = Predicate.equals(args[0])
            elif kind == "in":
                args = tuple(rng.choices(values, k=rng.randrange(5)))
                predicate = Predicate.one_of(args)
            else:
                ordered = rng.choice((values[:10], values[10:13], values[13:15]))
                args = tuple(
                    None
                    if rng.randrange(3) == 0
                    else Bound(rng.choice(ordered), bool(rng.randrange(2)))
                    for _ in range(2)
                )
                predicate = Predicate.in_range(*args)

            def evaluate(data, identity):
                if look_kind == 2:
                    candidates = [
                        value
                        for (i, prop, k), value in data.items()
                        if i == identity
                        and prop == name
                        and k != keys[0]
                        and value is not deleted
                    ]
                else:
                    value = data.get((identity, name, key), deleted)
                    candidates = [] if value is deleted else [value]
                return any(matches(value, kind, args) for value in candidates)

            return Condition.leaf(name, look, predicate), evaluate

        def difference(base, edits):
            return {
                slot: value
                for slot, value in edits.items()
                if (absent if base.get(slot, deleted) is deleted else base[slot])
                != (absent if value is deleted else value)
            }

        def publish(index, base, edits):
            changed = difference(base, edits)
            if changed:
                versions[index] += 1
                local[index].update(changed)
                touched[index].update(changed)
                for slot in changed:
                    history[index].setdefault(slot, []).append(versions[index])
            return versions[index]

        for step in range(700):
            index = rng.randrange(len(handles))
            handle = handles[index]
            action = rng.randrange(6)
            if index in active:
                if action in (0, 1):
                    base, edits = active.pop(index)
                    if action == 0:
                        expected_number = publish(index, base, edits)
                        assert handle.commit() == expected_number, (
                            seed,
                            step,
                            "commit",
                        )
                    else:
                        handle.rollback()
                else:
                    slot = rng.choice(slots)
                    identity, name, key = slot
                    value = (
                        deleted if rng.randrange(4) == 0 else rng.choice(stored_values)
                    )
                    obj = handle.get_instance(identity)
                    if value is deleted:
                        # Generate valid removals. CORE-59 refuses removing an
                        # absent value; refusal behavior has separate tests.
                        if visible(index).get(slot, deleted) is not deleted:
                            if key == keys[0]:
                                obj.remove_property(name)
                            else:
                                obj.remove_keyed_property(name, key)
                    elif key == keys[0]:
                        obj.set_property(name, value)
                    else:
                        obj.set_keyed_property(name, key, value)
                    active[index][1][slot] = value
            elif action == 0 and index and parents[index] not in active:
                parent = parents[index]
                full = bool(rng.randrange(2))
                selected = touched[index] if full else {rng.choice(slots)}
                source, base = committed(index), committed(parent)
                edits = {slot: source.get(slot, deleted) for slot in selected}

                def merge():
                    if full:
                        return handle.merge()
                    return handle.merge_to_parent({PropertyKey(*slot) for slot in selected})

                if self.merges_need_root_writer and parent and 0 in active and difference(base, edits):
                    before = handles[parent].get_version()
                    with pytest.raises(WriterBusy) as refusal:
                        merge()
                    assert refusal.value.unit == handles[0].get_id()
                    assert handles[parent].get_version() == before
                else:
                    assert merge() == publish(parent, base, edits), (seed, step, "merge")
            else:
                handle.start_transaction()
                active[index] = committed(index), {}

            for reader in rng.sample(range(len(handles)), 3):
                tree, evaluate = condition()
                expected = [i for i in identities if evaluate(visible(reader), i)]
                actual = [
                    i.get_instance_id() for i in handles[reader].find(concept, tree)
                ]
                assert actual == expected, (seed, step, reader, tree)
            if step % 23 == 0:
                reader = rng.randrange(len(handles))
                data = active[reader][0] if reader in active else committed(reader)
                fixed = handles[reader].at(handles[reader].get_version())
                saved.append((fixed, dict(data)))
            if step % 13 == 0:
                reader = rng.randrange(len(handles))
                slot = rng.choice(slots)
                coordinate = handles[reader].last_property_change(PropertyKey(*slot))
                expected = history[reader].get(slot, [])
                assert (None if coordinate is None else coordinate.change_number) == (
                    expected[-1] if expected else None
                ), (seed, step, "history")

        for fixed, data in saved:
            for _ in range(4):
                tree, evaluate = condition()
                assert [i.get_instance_id() for i in fixed.find(concept, tree)] == [
                    i for i in identities if evaluate(data, i)
                ], (seed, "fixed", tree)
        for index in active:
            handles[index].rollback()
