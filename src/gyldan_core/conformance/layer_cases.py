from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest

from gyldan_core import HandleEnum as Mode
from gyldan_core import LayerChange, NotAcceptable, NotAllowed, NotThere, PropertyKey, WriterBusy
from gyldan_core import MigrationProposal, PropertyDescriptor, SchemaChanged
from gyldan_core import PropertyType as T
from gyldan_core import PropertyValue as V
from gyldan_core.conformance.cases import _world


def _semantic_cases():
    cases = {}
    path = Path(__file__).parent / "fixtures/mixed-parent-semantics.v1.tsv"
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        command, *args = line.split()
        if command == "case":
            commands = cases[args[0]] = []
        else:
            commands.append((command, args))
    return cases


def _detached_definition(root, kind, owner_name="Detached"):
    root.start_transaction()
    owner = root.get_concept("concept").get_concept_builder(owner_name).build()
    definition = root.get_instance(owner).define_property("sample", kind, False)
    root.get_instance(owner).remove_keyed_property("properties", "sample")
    root.commit()
    return definition


def _assert_fallback_conflict(error, child, concept, receiver, ancestor):
    assert error.reason == "migration_conflict"
    diagnostic = str(error)
    path = " -> ".join(layer.handle_uuid for layer in child.get_version().layers[:2])
    assert path in diagnostic
    assert f"concept {concept} property sample" in diagnostic
    receiver_id, receiver_kind = receiver
    ancestor_id, ancestor_kind = ancestor
    assert f"Receiver definition {receiver_id} (type={receiver_kind.value}" in diagnostic
    assert f"ancestor definition {ancestor_id} (type={ancestor_kind.value}" in diagnostic


def _legacy_fallback_fixture(root):
    child_definition = _detached_definition(root, T.NUMBER, "LegacyOverlayDefinition")
    replacement = _detached_definition(root, T.STRING, "LegacyReplacement")
    root.start_transaction()
    concept = root.get_concept("concept").get_concept_builder("LegacySubject").build()
    parent_definition = root.get_instance(concept).define_property("sample", T.NUMBER, False)
    root.commit()
    child = root.create_handle(Mode.OVERLAY)
    return child, concept, parent_definition, child_definition, replacement


def _assert_legacy_fallback_refusal_and_repair(root, child, concept, parent, local, replacement):
    root.start_transaction()
    root.get_instance(concept).define_property("unrelated", T.STRING, False)
    root.commit()
    root_version, child_version = root.get_version(), child.get_version()

    root.start_transaction()
    root.get_instance(concept).set_keyed_property("properties", "sample", V(replacement, T.CONCEPT_INSTANCE))
    with pytest.raises(NotAcceptable) as refusal:
        root.commit()
    _assert_fallback_conflict(refusal.value, child, concept, (local, T.NUMBER), (replacement, T.STRING))
    assert root.get_version() == root_version
    assert child.get_version() == child_version
    assert root.get_instance(concept).get_property_definition("sample").get_instance_id() == parent
    assert child.get_instance(concept).get_property_definition("sample").get_instance_id() == local

    root.start_transaction()
    root.get_instance(concept).set_keyed_property("properties", "sample", V(local, T.CONCEPT_INSTANCE))
    root.commit()
    assert root.get_instance(concept).get_property_definition("sample").get_instance_id() == local
    assert child.get_instance(concept).get_property_definition("sample").get_instance_id() == local


def _define(handle, concept, name, kind):
    handle.start_transaction()
    definition = handle.get_instance(concept).define_property(name, kind, False)
    handle.commit()
    return definition


def _definition(handle, concept, name):
    return handle.get_instance(concept).get_property_definition(name).get_instance_id()


def _property(handle, concept, name):
    return next(p for p in handle.schema(concept)[concept].properties if p.name == name)


def _counted(root):
    """A concept with a numeric `count` and no records, so only bindings are at stake."""
    root.start_transaction()
    concept = root.get_concept("concept").get_concept_builder("Counted").build()
    definition = root.get_instance(concept).define_property("count", T.NUMBER, False)
    root.commit()
    return concept, definition


def _retype_count(handle, concept, how="redefine"):
    handle.start_transaction()
    item = handle.get_instance(concept)
    if how == "redefine":
        item.define_property("count", T.STRING, False)
    else:
        item.get_property_definition("count").set_property("property_type", V(T.STRING.value, T.STRING))
    handle.commit()


def _refuse_conflict(operation, *handles):
    before = [handle.get_version() for handle in handles]
    with pytest.raises(NotAcceptable, match="migration_conflict"):
        operation()
    assert [handle.get_version() for handle in handles] == before
    assert not any(handle.in_transaction() for handle in handles)


class LayerCases:
    @pytest.mark.parametrize("with_data", (False, True), ids=("no-op", "with-data"))
    def test_dropped_scalar_edit_does_not_override_a_new_live_binding(self, storage_factory, with_data):
        _, root, concept, record = _world(storage_factory)
        definition = _detached_definition(root, T.NUMBER)
        child = root.create_handle(Mode.OVERLAY)
        before = child.get_version().layers[0].change_number
        child.start_transaction()
        child.get_instance(definition).set_property("property_type", V(T.NUMBER.value, T.STRING))
        if with_data:
            child.get_instance(record).set_property("value", V(7, T.NUMBER))

        root.start_transaction()
        root.get_instance(definition).set_property("property_type", V(T.STRING.value, T.STRING))
        root.get_instance(concept).set_keyed_property("properties", "sample", V(definition, T.CONCEPT_INSTANCE))
        root.commit()
        assert child.commit() == before + int(with_data)
        assert child.get_instance(definition).get_property("property_type") == V(T.STRING.value, T.STRING)
        if with_data:
            assert child.get_instance(record).get_property("value") == V(7, T.NUMBER)

    def test_inherited_concept_conflict_reports_both_definitions(self, storage_factory):
        _, root, base, _ = _world(storage_factory)
        root.start_transaction()
        builder = root.get_concept("concept").get_concept_builder("Derived")
        builder.set_keyed_property("extends", base, V(base, T.CONCEPT_INSTANCE))
        derived = builder.build()
        root.commit()
        child = root.create_handle(Mode.OVERLAY)
        child.start_transaction()
        local = child.get_instance(derived).define_property("sample", T.STRING, False)
        child.commit()
        root_version, child_version = root.get_version(), child.get_version()

        root.start_transaction()
        incoming = root.get_instance(base).define_property("sample", T.NUMBER, False)
        with pytest.raises(NotAcceptable) as refusal:
            root.commit()
        _assert_fallback_conflict(refusal.value, child, derived, (local, T.STRING), (incoming, T.NUMBER))
        assert root.get_version() == root_version
        assert child.get_version() == child_version

    def test_composed_inheritance_cycle_refuses_publication(self, storage_factory):
        _, root, left, _ = _world(storage_factory)
        root.start_transaction()
        concepts = root.get_concept("concept")
        shared = concepts.get_concept_builder("SharedBase").build()
        builder = concepts.get_concept_builder("Peer")
        builder.set_keyed_property("extends", shared, V(shared, T.CONCEPT_INSTANCE))
        right = builder.build()
        root.get_instance(left).set_keyed_property("extends", shared, V(shared, T.CONCEPT_INSTANCE))
        root.commit()
        child = root.create_handle(Mode.OVERLAY)
        child.start_transaction()
        child.get_instance(left).set_keyed_property("extends", right, V(right, T.CONCEPT_INSTANCE))
        child.commit()
        root_version, child_version = root.get_version(), child.get_version()

        root.start_transaction()
        root.get_instance(right).set_keyed_property("extends", left, V(left, T.CONCEPT_INSTANCE))
        with pytest.raises(NotAcceptable, match="migration_conflict"):
            root.commit()
        assert root.get_version() == root_version
        assert child.get_version() == child_version
        assert root.at(root_version).schema(right)[right].parents == (shared,)
        assert set(child.at(child_version).schema(left)[left].parents) == {right, shared}

    def test_headed_fallback_conflict_precedes_protected_tail_refusal(self, storage_factory):
        _, root, concept, _ = _world(storage_factory)
        replacement = _detached_definition(root, T.STRING)
        root.start_transaction()
        root.install_migrations()
        original = root.get_instance(concept).define_property("sample", T.NUMBER, False)
        root.commit()
        child = root.create_handle(Mode.OVERLAY)
        descriptors = child.schema(concept)
        subject = descriptors[concept]
        added = PropertyDescriptor(str(uuid4()), "marker", T.STRING, False, None)
        target = replace(subject, properties=(*subject.properties, added))
        prepared = child.prepare_schema_change(MigrationProposal(concept, "add_marker", (target,)))
        assessment = child.check_migrations(prepared, lambda _: True)
        assert assessment.eligible
        child.start_transaction()
        child.stage_schema_change(child.transaction_info().attempt, prepared, assessment)
        child.commit()
        before = child.get_version()

        child.start_transaction()
        child.get_instance(concept).set_keyed_property("properties", "sample", V(replacement, T.CONCEPT_INSTANCE))
        with pytest.raises(NotAcceptable) as refusal:
            child.commit()
        _assert_fallback_conflict(refusal.value, child, concept, (replacement, T.STRING), (original, T.NUMBER))
        assert child.get_version() == before

        child.start_transaction()
        child.get_instance(concept).define_property("required_tail", T.STRING, True)
        with pytest.raises(SchemaChanged):
            child.commit()
        assert child.get_version() == before

    @pytest.mark.parametrize(
        ("transitive", "receiver_type"),
        [(False, T.STRING), (True, T.NUMBER)],
    )
    def test_ordinary_schema_refuses_incompatible_live_fallback(
        self, storage_factory, transitive, receiver_type
    ):
        _, root, concept, record = _world(storage_factory)
        child = root.create_handle(Mode.OVERLAY)
        if transitive:
            child = child.create_handle(Mode.OVERLAY)

        child.start_transaction()
        local = child.get_instance(concept).define_property("sample", receiver_type, False)
        child.commit()
        root_version, child_version = root.get_version(), child.get_version()
        assert root_version.layers[0].change_number == 2
        assert child_version.layers[0].change_number == 1
        assert "sample" not in root.get_instance(concept).get_property_definitions()
        with pytest.raises(NotThere):
            child.get_instance(record).get_property("sample")

        root.start_transaction()
        incoming = root.get_instance(concept).define_property("sample", T.NUMBER, False)
        with pytest.raises(NotAcceptable) as refusal:
            root.commit()
        assert refusal.value.reason == "migration_conflict"
        diagnostic = str(refusal.value)
        receiver_and_ancestor = child_version.layers[:2]
        assert " -> ".join(layer.handle_uuid for layer in receiver_and_ancestor) in diagnostic
        assert f"concept {concept} property sample" in diagnostic
        assert f"Receiver definition {local} (type={receiver_type.value}" in diagnostic
        assert f"ancestor definition {incoming} (type={T.NUMBER.value}" in diagnostic

        assert not root.in_transaction()
        assert root.get_version() == root_version
        assert child.get_version() == child_version
        with pytest.raises(NotThere):
            root.at(3)
        with pytest.raises(NotThere):
            root.get_instance(incoming)
        for handle in (child, child.at(child_version)):
            definition = handle.get_instance(concept).get_property_definition("sample")
            assert definition.get_instance_id() == local
            with pytest.raises(NotThere):
                handle.get_instance(record).get_property("sample")

    def test_ordinary_schema_checks_live_ancestor_after_transaction_start(self, storage_factory):
        _, root, concept, _ = _world(storage_factory)
        child = root.create_handle(Mode.OVERLAY)
        before = child.get_version()
        child.start_transaction()
        child.get_instance(concept).define_property("sample", T.STRING, False)

        root.start_transaction()
        incoming = root.get_instance(concept).define_property("sample", T.NUMBER, False)
        root.commit()
        assert child.get_version() == before
        root_version = root.get_version()

        with pytest.raises(NotAcceptable, match="migration_conflict"):
            child.commit()
        assert child.get_version().layers[0] == before.layers[0]
        assert root.get_version() == root_version
        definition = child.get_instance(concept).get_property_definition("sample")
        assert definition.get_instance_id() == incoming
        assert "sample" not in child.at(before).get_instance(concept).get_property_definitions()

    def test_ordinary_schema_allows_different_frozen_binding(self, storage_factory):
        _, root, concept, record = _world(storage_factory)
        child = root.create_handle(Mode.COW)
        child.start_transaction()
        local = child.get_instance(concept).define_property("sample", T.STRING, False)
        child.commit()
        frozen = child.get_version()

        root.start_transaction()
        root.get_instance(concept).define_property("sample", T.NUMBER, False)
        root.commit()
        root.start_transaction()
        root.get_instance(record).set_property("sample", V(7, T.NUMBER))
        root.commit()

        assert child.get_version() == frozen
        definition = child.get_instance(concept).get_property_definition("sample")
        assert definition.get_instance_id() == local
        with pytest.raises(NotThere):
            child.get_instance(record).get_property("sample")

    @pytest.mark.parametrize("mode", list(Mode))
    @pytest.mark.parametrize("selected", (False, True), ids=("full", "selected"))
    def test_merge_carries_a_property_added_by_the_child(self, storage_factory, mode, selected):
        _, root, concept, record = _world(storage_factory)
        child = root.create_handle(mode)
        added = _define(child, concept, "team", T.STRING)
        own_layer = child.get_version().layers[0]
        before = root.get_version().layers[0].change_number
        assert "team" not in root.get_instance(concept).get_property_definitions()

        if selected:
            change = child.merge_to_parent({PropertyKey(concept, "properties", "team")})
        else:
            change = child.merge()
        assert change == before + 1
        assert child.get_version().layers[0] == own_layer
        assert _definition(root, concept, "team") == added == _definition(child, concept, "team")

        root.start_transaction()
        root.get_instance(record).set_property("team", V("blue", T.STRING))
        root.commit()
        if mode is Mode.OVERLAY:
            assert child.get_instance(record).get_property("team") == V("blue", T.STRING)
        else:
            with pytest.raises(NotThere):
                child.get_instance(record).get_property("team")
        child.start_transaction()
        child.get_instance(record).set_property("team", V("green", T.STRING))
        child.commit()
        child.merge()
        assert root.get_instance(record).get_property("team") == V("green", T.STRING)

    @pytest.mark.parametrize("mode", list(Mode))
    def test_merge_carries_an_added_property_through_two_parents(self, storage_factory, mode):
        _, root, concept, _ = _world(storage_factory)
        left, right = root.create_handle(Mode.OVERLAY), root.create_handle(Mode.OVERLAY)
        combined = left.create_handle(mode, parents=(right,))
        added = _define(combined, concept, "team", T.STRING)

        def visible():
            return [
                "team" in handle.get_instance(concept).get_property_definitions()
                for handle in (left, right, root)
            ]

        combined.merge(parent=left)
        assert visible() == [True, False, False]
        combined.merge(parent=right)
        assert visible() == [True, True, False]
        change = left.merge()
        assert visible() == [True, True, True]
        # The root already holds every effect the second parent would bring.
        assert right.merge() == change
        assert {_definition(handle, concept, "team") for handle in (root, left, right, combined)} == {added}

    @pytest.mark.parametrize("sibling_mode", list(Mode))
    def test_merge_refuses_a_second_definition_of_one_property(self, storage_factory, sibling_mode):
        _, root, concept, _ = _world(storage_factory)
        first, sibling = root.create_handle(Mode.OVERLAY), root.create_handle(sibling_mode)
        mine = _define(first, concept, "team", T.STRING)
        theirs = _define(sibling, concept, "team", T.STRING)
        assert mine != theirs

        if sibling_mode is Mode.OVERLAY:
            # Either merge would give the other live overlay a competing fallback.
            _refuse_conflict(first.merge, root, first, sibling)
            _refuse_conflict(sibling.merge, root, first, sibling)
            assert "team" not in root.get_instance(concept).get_property_definitions()
        else:
            first.merge()
            _refuse_conflict(sibling.merge, root, first, sibling)
            assert _definition(root, concept, "team") == mine
        assert _definition(first, concept, "team") == mine
        assert _definition(sibling, concept, "team") == theirs

    @pytest.mark.parametrize("mode", list(Mode))
    def test_merge_gives_the_parent_the_childs_definition(self, storage_factory, mode):
        _, root, concept, _ = _world(storage_factory)
        child = root.create_handle(mode)
        added = _define(child, concept, "team", T.STRING)
        if mode is Mode.OVERLAY:
            _refuse_conflict(lambda: _define(root, concept, "team", T.STRING), root, child)
        else:
            # A frozen link lets the parent define its own, which the merge then overwrites.
            assert _define(root, concept, "team", T.STRING) != added
        child.merge()
        assert _definition(root, concept, "team") == added

    def test_second_parent_cannot_redefine_a_property_merged_to_the_first(self, storage_factory):
        _, root, concept, _ = _world(storage_factory)
        left, right = root.create_handle(Mode.OVERLAY), root.create_handle(Mode.OVERLAY)
        combined = left.create_handle(Mode.OVERLAY, parents=(right,))
        added = _define(combined, concept, "team", T.STRING)
        combined.merge(parent=left)
        _refuse_conflict(lambda: _define(right, concept, "team", T.STRING), root, left, right, combined)
        left.merge()
        assert _definition(right, concept, "team") == added

    @pytest.mark.parametrize("mode", list(Mode))
    @pytest.mark.parametrize("how", ("redefine", "edit-definition"))
    def test_retyping_an_inherited_property_needs_a_frozen_link(self, storage_factory, mode, how):
        _, root, _, _ = _world(storage_factory)
        concept, original = _counted(root)
        child = root.create_handle(mode)
        if mode is Mode.OVERLAY:
            _refuse_conflict(lambda: _retype_count(child, concept, how), root, child)
            assert _property(child, concept, "count").property_type == T.NUMBER
            return
        _retype_count(child, concept, how)
        assert _definition(child, concept, "count") == original
        assert _property(root, concept, "count").property_type == T.NUMBER
        child.merge()
        assert _definition(root, concept, "count") == original
        assert _property(root, concept, "count").property_type == T.STRING

    @pytest.mark.parametrize("mode", list(Mode))
    def test_merge_carries_a_required_flag_set_by_the_child(self, storage_factory, mode):
        _, root, _, _ = _world(storage_factory)
        concept, original = _counted(root)
        child = root.create_handle(mode)
        child.start_transaction()
        definition = child.get_instance(concept).get_property_definition("count")
        definition.set_property("required", V(True, T.BOOLEAN))
        child.commit()
        child.merge()
        count = _property(root, concept, "count")
        assert (count.identity, count.property_type, count.required) == (original, T.NUMBER, True)

    @pytest.mark.parametrize("parent_mode", list(Mode))
    @pytest.mark.parametrize("child_mode", list(Mode))
    def test_retyped_property_merges_only_past_frozen_links(
        self, storage_factory, parent_mode, child_mode
    ):
        _, root, _, _ = _world(storage_factory)
        concept, _ = _counted(root)
        parent = root.create_handle(parent_mode)
        child = parent.create_handle(child_mode)
        if child_mode is Mode.OVERLAY:
            _refuse_conflict(lambda: _retype_count(child, concept), root, parent, child)
            return
        _retype_count(child, concept)
        if parent_mode is Mode.OVERLAY:
            # The parent would then disagree with the root it still reads through.
            _refuse_conflict(child.merge, root, parent, child)
            assert _property(parent, concept, "count").property_type == T.NUMBER
            return
        child.merge()
        assert _property(parent, concept, "count").property_type == T.STRING
        assert _property(root, concept, "count").property_type == T.NUMBER
        parent.merge()
        assert _property(root, concept, "count").property_type == T.STRING

    @pytest.mark.parametrize("mode", list(Mode))
    def test_retyped_property_cannot_merge_into_either_overlay_parent(self, storage_factory, mode):
        _, root, _, _ = _world(storage_factory)
        concept, _ = _counted(root)
        left, right = root.create_handle(Mode.OVERLAY), root.create_handle(Mode.OVERLAY)
        combined = left.create_handle(mode, parents=(right,))
        handles = (root, left, right, combined)
        if mode is Mode.OVERLAY:
            _refuse_conflict(lambda: _retype_count(combined, concept), *handles)
        else:
            _retype_count(combined, concept)
            for parent in (left, right):
                _refuse_conflict(lambda parent=parent: combined.merge(parent=parent), *handles)
        for handle in (root, left, right):
            assert _property(handle, concept, "count").property_type == T.NUMBER

    @pytest.mark.parametrize("name,commands", _semantic_cases().items())
    def test_mixed_parent_semantics(self, storage_factory, name, commands):
        _, root, _, instance = _world(storage_factory)
        handles = {"R": root}
        events = {}
        for action, args in commands:
            if action == "birth":
                child, specification = args
                links = tuple((handles[parent], Mode(mode)) for parent, mode in
                              (entry.split(":") for entry in specification.split(",")))
                handles[child] = links[0][0].create_handle(links=links)
            elif action == "pin":
                alias, handle = args
                source = handles[handle]
                handles[alias] = source.at(source.get_version())
            elif action == "write":
                event, handle, assignments = args
                source = handles[handle]
                source.start_transaction()
                record = source.get_instance(instance)
                for assignment in assignments.split(","):
                    key, value = assignment.split("=")
                    if value == "~":
                        record.remove_keyed_property("entries", key)
                    else:
                        record.set_keyed_property("entries", key, V(int(value), T.NUMBER))
                change = source.commit()
                events[event] = LayerChange(source.get_version().layers[0].handle_uuid, change)
            elif action == "merge":
                event, source, destination, key = args
                change = handles[source].merge_to_parent(
                    {PropertyKey(instance, "entries", key)}, parent=handles[destination]
                )
                events[event] = LayerChange(handles[destination].get_version().layers[0].handle_uuid, change)
            elif action == "read":
                handle, key, value = args
                record = handles[handle].get_instance(instance)
                keys = [k.value for k in record.get_property_keys("entries")]
                if value == "~":
                    assert key not in keys
                    with pytest.raises(NotThere):
                        record.get_keyed_property("entries", key)
                else:
                    assert key in keys
                    assert record.get_keyed_property("entries", key) == V(int(value), T.NUMBER)
            elif action == "history":
                handle, key, expected = args
                history = getattr(handles[handle], "property_history", None)
                if history is None:
                    continue
                cursor = history(PropertyKey(instance, "entries", key))
                newest_first = []
                while (entry := cursor.current()) is not None:
                    newest_first.append(entry.source)
                    if not cursor.previous():
                        break
                assert newest_first[::-1] == [events[label] for label in expected.split(",")]
            else:
                raise ValueError(f"Unknown semantic fixture command {action!r}")

    def test_history_validation_and_transaction_version_cutoff(self, storage_factory):
        _, root, _, instance = _world(storage_factory)
        child = root.create_handle(Mode.OVERLAY)
        child.start_transaction()
        start = child.get_version()
        root.start_transaction()
        root.get_instance(instance).set_property("value", V(7, T.NUMBER))
        root.commit()
        from gyldan_core import Version

        newer_parent = Version.compose(start.layers[0], [(Mode.OVERLAY, root.get_version())])
        with pytest.raises(NotThere, match="version"):
            child.at(newer_parent)
        assert child.at(start).get_version() == start
        with pytest.raises(NotAcceptable):
            child.history([])
        child.rollback()
        assert child.at(newer_parent).get_instance(instance).get_property("value") == V(
            7, T.NUMBER
        )

    def test_per_layer_history_never_orders_unrelated_counters(self, storage_factory):
        _, root, _, instance = _world(storage_factory)
        child = root.create_handle(Mode.OVERLAY)
        root_uuid = root.get_version().layers[0].handle_uuid
        child_uuid = child.get_version().layers[0].handle_uuid
        parent_first = None
        for handle, value in ((root, 10), (child, 20), (root, 30), (child, 40)):
            handle.start_transaction()
            handle.get_instance(instance).set_property("value", V(value, T.NUMBER))
            committed = handle.commit()
            if handle is root and parent_first is None:
                parent_first = committed
        assert child.last_change_number(instance) == LayerChange(child_uuid, 2)
        assert child.last_change_number(
            instance, layer_uuid=root_uuid
        ) == root.last_change_number(instance)
        assert child.previous(instance).get_property("value") == V(20, T.NUMBER)
        assert child.previous(instance, layer_uuid=root_uuid).get_property(
            "value"
        ) == V(10, T.NUMBER)
        key = PropertyKey(instance, "value", None)
        rows = tuple(child.iterator_for({key}, layer_uuid=root_uuid))
        assert [r.get_instance(instance).get_property("value").value for r in rows] == [
            10,
            30,
        ]
        assert child.last_property_change(key) == LayerChange(child_uuid, 2)
        assert child.changed_properties(LayerChange(child_uuid, 1)) == (key,)
        fixed = child.at(1)
        assert fixed.last_property_change(key) == LayerChange(child_uuid, 1)
        assert fixed.previous(instance) is None
        assert fixed.history(instance, layer_uuid=root_uuid) == root.at(parent_first).history(
            instance
        )
        with pytest.raises(NotThere, match="change"):
            fixed.changed_properties(LayerChange(child_uuid, 2))
        with pytest.raises(NotThere, match="unknown_branch"):
            root.history(instance, layer_uuid=child_uuid)
        assert child.get_parent_ids() == (root_uuid,)
        assert root.get_parent_ids() == ()

    def test_created_instances_lists_each_changes_creations(self, storage_factory):
        _, root, concept, instance = _world(storage_factory)
        created_with = root.get_version().layers[-1]
        assert instance in root.created_instances(created_with)
        root.start_transaction()
        bare = root.get_instance(concept).create_instance()
        root.commit()
        bare_change = root.get_version().layers[-1]
        # A creation with no slot set writes no slot but is still listed.
        assert root.changed_properties(bare_change) == ()
        assert root.created_instances(bare_change) == (bare,)
        root.start_transaction()
        root.get_instance(bare).set_property("value", V(1, T.NUMBER))
        root.commit()
        assert root.created_instances(root.get_version().layers[-1]) == ()
        child = root.create_handle(Mode.OVERLAY)
        child.start_transaction()
        mine = child.get_instance(concept).create_instance()
        child.commit()
        child_layer = child.get_version().layers[0]
        assert child.created_instances(child_layer) == (mine,)
        assert child.created_instances(bare_change) == (bare,)
        with pytest.raises(NotThere, match="change"):
            child.created_instances(LayerChange(child_layer.handle_uuid, 9))
        with pytest.raises(NotAcceptable):
            root.created_instances((bare_change.handle_uuid, bare_change.change_number))

    @pytest.mark.parametrize("mode", list(Mode))
    def test_multi_parent_precedence_explicit_merge_and_history(
        self, storage_factory, mode
    ):
        _, root, _, instance = _world(storage_factory)
        left, right = root.create_handle(Mode.OVERLAY), root.create_handle(Mode.OVERLAY)
        for parent, value in ((left, 10), (right, 20)):
            parent.start_transaction()
            parent.get_instance(instance).set_property("value", V(value, T.NUMBER))
            parent.commit()
        combined = left.create_handle(mode, parents=(right,))
        left_id, right_id = (
            left.get_version().layers[0].handle_uuid,
            right.get_version().layers[0].handle_uuid,
        )
        assert combined.get_parent_ids() == (left_id, right_id)
        assert combined.get_instance(instance).get_property("value") == V(10, T.NUMBER)
        assert len(combined.get_version().layers) == 4  # common root appears once
        assert combined.at(combined.get_version()).get_instance(instance).get_property(
            "value"
        ) == V(10, T.NUMBER)
        assert combined.last_change_number(
            instance, layer_uuid=right_id
        ) == LayerChange(right_id, 1)
        with pytest.raises(NotAcceptable, match="merge_parent_required"):
            combined.merge()
        combined.start_transaction()
        combined.get_instance(instance).set_property("value", V(50, T.NUMBER))
        combined.commit()
        assert combined.merge(parent=right) == 2
        assert right.get_instance(instance).get_property("value") == V(50, T.NUMBER)
        assert left.get_instance(instance).get_property("value") == V(10, T.NUMBER)
        assert combined.merge(parent=right) == 2
        nodes = tuple(root.iterator())
        assert len(nodes) == len({h.get_id() for h in nodes}) == 4
        left.start_transaction()
        left.get_instance(instance).remove_property("value")
        left.commit()
        fresh = left.create_handle(mode, parents=(right,))
        with pytest.raises(NotThere):
            fresh.get_instance(instance).get_property("value")

    def test_multi_parent_rejects_foreign_duplicate_and_nonparent_destinations(
        self, storage_factory
    ):
        _, root, _, _ = _world(storage_factory)
        other = storage_factory().get_handle("other")
        left, right = root.create_handle(Mode.OVERLAY), root.create_handle(Mode.OVERLAY)
        for parents, reason in (
            ((root,), "duplicate_parent"),
            ((other,), "foreign_parent"),
        ):
            with pytest.raises(NotAcceptable, match=reason):
                root.create_handle(Mode.OVERLAY, parents=parents)
        child = left.create_handle(Mode.OVERLAY, parents=(right,))
        with pytest.raises(NotAcceptable, match="not_direct_parent"):
            child.merge(parent=root)
        with pytest.raises(NotAcceptable, match="foreign_parent"):
            child.merge(parent=other)
        with pytest.raises(NotAllowed, match="fixed"):
            root.create_handle(Mode.OVERLAY, parents=(right.snapshot(),))

    def test_divergent_frozen_ancestry_preserves_both_occurrences(
        self, storage_factory
    ):
        _, root, _, instance = _world(storage_factory)
        old = root.create_handle(Mode.COW)
        root.start_transaction()
        root.get_instance(instance).set_property("value", V(1, T.NUMBER))
        root.commit()
        new = root.create_handle(Mode.COW)
        joined = old.create_handle(links=((old, Mode.OVERLAY), (new, Mode.COW)))
        root_id = root.get_version().layers[0].handle_uuid
        with pytest.raises(NotThere, match="ambiguous_branch") as refused:
            joined.ancestor(root_id)
        assert {b.path for b in refused.value.candidates} == {
            (old.get_id(), root_id), (new.get_id(), root_id)
        }
        assert joined.ancestor(path=[new.get_id(), root_id]).get_version() == root.get_version()
        assert joined.ancestor(path=[old.get_id(), root_id]).get_version() != root.get_version()
        with pytest.raises(NotThere, match="ambiguous_branch"):
            joined.history(instance, layer_uuid=root_id)
        assert joined.history(instance, path=[new.get_id(), root_id]) == root.history(instance)
        joined_uuid = joined.get_version().layers[0].handle_uuid
        assert joined_uuid not in {h.get_version().layers[0].handle_uuid for h in new.iterator()}
        assert joined_uuid in {h.get_version().layers[0].handle_uuid for h in old.iterator()}

    @pytest.mark.parametrize("reference", [False, True])
    def test_graph_advance_when_an_earlier_occurrence_admits_an_existing_write(
        self, storage_factory, reference
    ):
        from gyldan_core import Version
        from gyldan_core.graph import Ids, Rule, Selection, advance, evaluate_tracked

        _, root, _, record = _world(storage_factory)
        old_root = root.get_version()
        q = root.create_handle(Mode.COW)
        p = root.create_handle(Mode.OVERLAY)
        child = root.create_handle(links=((root, Mode.OVERLAY), (q, Mode.OVERLAY), (p, Mode.OVERLAY)))
        q.start_transaction()
        q.get_instance(record).set_property("value", V(1, T.NUMBER))
        q.commit()
        root.start_transaction()
        root.get_instance(record).set_property("value", V(2, T.NUMBER))
        root.commit()
        newer = child.get_version()
        earlier = Version.compose(newer.layers[0], [(Mode.OVERLAY, old_root),
            (Mode.OVERLAY, q.get_version()), (Mode.OVERLAY, p.get_version())])
        selection = Selection((Rule("record", Ids((record,))),))
        before = evaluate_tracked(child.at(earlier), selection, reference=reference)
        after = evaluate_tracked(child.at(newer), selection, reference=reference)
        assert before.result.records[record].values["value"] == V(1, T.NUMBER)
        assert after.result.records[record].values["value"] == V(2, T.NUMBER)
        moved = advance(child, before, newer)
        assert moved.affected and moved.tracked.result == after.result
        assert moved.delta.updated[record] == after.result.records[record]

    def test_derived_lookup_option_fallback_and_keyed_store_write(
        self, storage_factory
    ):
        _, root, concept, instance = _world(storage_factory)
        root.start_transaction()
        derived = root.get_concept("concept").get_concept_builder("Derived").build()
        root.get_instance(derived).set_keyed_property(
            "extends", concept, V(concept, T.CONCEPT_INSTANCE)
        )
        actual = root.get_instance(derived).create_instance()
        root.set_keyed_store_property("setting", True, V(5, T.NUMBER))
        root.set_keyed_store_property("setting", 1, V(6, T.NUMBER))
        root.commit()
        with pytest.raises(NotThere):
            root.get_concept_instance("Item", actual)
        assert (
            root.get_concept_instance(
                "Item", actual, include_derived=True
            ).get_instance_id()
            == actual
        )
        fallback = object()
        assert (
            root.get_instance(instance).get_property_or("not_defined", fallback)
            is fallback
        )
        assert root.get_keyed_property("setting", True).value == 5
        assert root.get_keyed_property("setting", 1).value == 6
        root.start_transaction()
        obj = root.get_instance(instance)
        obj.set_property("value", V(None, T.NULL))
        assert obj.get_property_or("value", fallback) == V(None, T.NULL)
        with pytest.raises(NotAcceptable):
            obj.get_property_or(None, fallback)
        root.rollback()
