import pytest

from gyldan_core import HandleEnum as Mode
from gyldan_core import LayerChange, NotAcceptable, NotAllowed, NotThere, PropertyKey
from gyldan_core import PropertyType as T
from gyldan_core import PropertyValue as V
from gyldan_core.conformance.cases import _world


class LayerCases:
    def test_history_validation_and_transaction_version_cutoff(self, storage_factory):
        _, root, _, instance = _world(storage_factory)
        child = root.create_handle(Mode.OVERLAY)
        child.start_transaction()
        start = child.get_version()
        root.start_transaction()
        root.get_instance(instance).set_property("value", V(7, T.NUMBER))
        root.commit()
        from gyldan_core import Version

        newer_parent = Version((start.layers[0], root.get_version().layers[0]))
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
        with pytest.raises(NotThere, match="layer"):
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

    def test_divergent_frozen_ancestry_is_refused_instead_of_losing_a_version(
        self, storage_factory
    ):
        _, root, _, instance = _world(storage_factory)
        old = root.create_handle(Mode.COW)
        root.start_transaction()
        root.get_instance(instance).set_property("value", V(1, T.NUMBER))
        root.commit()
        new = root.create_handle(Mode.COW)
        with pytest.raises(NotAcceptable, match="inconsistent_parent_versions"):
            old.create_handle(Mode.OVERLAY, parents=(new,))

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
