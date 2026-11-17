"""Shared tests for any provider's folder-bound DatabaseCatalog fixture."""

import pytest

from gyldan_core import (
    DatabaseRefused,
    HandleEnum,
    NotAcceptable,
    NotAllowed,
    WriterBusy,
)
from gyldan_core import PropertyType as T
from gyldan_core import PropertyValue as V


class CatalogCases:
    def test_empty_single_multiple_and_explicit_selectors(self, catalog_factory):
        catalog = catalog_factory()
        assert catalog.databases() == []
        with pytest.raises(DatabaseRefused, match="no_database"):
            catalog.open()
        one = catalog.create("alpha")
        root = one.get_handle("main")
        info = catalog.databases()[0]
        assert info.name == "alpha" and info.root_journal == "alpha.jrnl"
        assert info.database_id == one.database_id()
        assert catalog.open().database_identity() is one.database_identity()
        two = catalog.create("beta")
        with pytest.raises(DatabaseRefused, match="multiple_databases"):
            catalog.open()
        assert catalog.open(name="alpha").database_identity() is one.database_identity()
        assert (
            catalog.open(root_journal="alpha.jrnl").database_id() == one.database_id()
        )
        assert (
            catalog.open(two.database_id()).database_identity()
            is two.database_identity()
        )
        assert (
            root.get_id() == "main"
        )  # A database name does not preselect a root label.
        with pytest.raises(DatabaseRefused, match="already_exists"):
            catalog.create("alpha")
        with pytest.raises(DatabaseRefused, match="conflicting_selectors"):
            catalog.open(one.database_id(), name="alpha")

    def test_repeated_sessions_visibility_close_and_read_only(self, catalog_factory):
        catalog = catalog_factory()
        writer = catalog.create("alpha")
        root = writer.get_handle("main")
        other = catalog.open(name="alpha")
        peer = other.get_handle("main")
        root.start_transaction()
        root.set_store_property("value", V(10, T.NUMBER))
        root.commit()
        assert peer.get_store_property("value") == V(10, T.NUMBER)
        reader = catalog.open(name="alpha", read_only=True)
        readonly = reader.get_handle("main")
        assert reader.is_read_only()
        assert readonly.snapshot().get_store_property("value") == V(10, T.NUMBER)
        for action in (
            readonly.start_transaction,
            readonly.close,
            lambda: readonly.create_handle(HandleEnum.OVERLAY),
        ):
            with pytest.raises(NotAllowed, match="read_only"):
                action()
        writer.close()
        assert peer.get_store_property("value") == V(10, T.NUMBER)
        with pytest.raises(NotAllowed, match="storage_closed"):
            root.get_version()
        assert catalog.open(name="alpha").get_handle("main").get_store_property(
            "value"
        ) == V(10, T.NUMBER)

    def test_writer_contention_is_per_handle(self, catalog_factory):
        catalog = catalog_factory()
        store = catalog.create("alpha")
        root = store.get_handle("main")
        child = root.create_handle(HandleEnum.OVERLAY)
        peer = catalog.open(name="alpha").get_handle("main")
        root.start_transaction()
        with pytest.raises(WriterBusy):
            peer.start_transaction()
        child.start_transaction()
        child.set_store_property("independent", V(True, T.BOOLEAN))
        assert child.commit() == 1
        root.rollback()
        peer.start_transaction()
        peer.rollback()

    @pytest.mark.parametrize(
        "name",
        [
            "",
            "Alpha",
            "../escape",
            "a/b",
            "a\\b",
            "nul",
            "com1",
            "-start",
            "end-",
            "a" * 65,
        ],
    )
    def test_invalid_names_create_nothing(self, catalog_factory, name):
        catalog = catalog_factory()
        with pytest.raises(NotAcceptable):
            catalog.create(name)
        assert catalog.databases() == []
