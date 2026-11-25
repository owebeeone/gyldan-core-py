import pytest
from gyldan_core import MigrationFailed, NotAcceptable, NotAllowed, NotThere
from gyldan_core.graph import Detail, Follow, Ids, Rule, Selection, Step, evaluate


@pytest.mark.parametrize(
    ("error", "propagates"),
    [
        (
            MigrationFailed(
                "migration", "handle", phase="validate", reason="validator_failed"
            ),
            True,
        ),
        (NotAcceptable("migration_dependency_missing"), True),
        (NotAcceptable("invalid_migration"), True),
        (NotAllowed("migration_runner_unavailable"), True),
        (NotThere("unknown_property"), False),
        (NotAcceptable("undefined_property"), False),
    ],
    ids=[
        "converter",
        "dependency",
        "invalid-migration",
        "admission",
        "absent",
        "undefined",
    ],
)
def test_reference_graph_distinguishes_failed_migration_from_a_missing_relationship(
    error, propagates
):
    class Handle:
        def get_instance(self, identity):
            assert identity == "source"
            return self

        def get_property_or(self, property_name, default):
            assert property_name == "relationship" and default is None
            raise error

        def get_version(self):
            return "version"

    selection = Selection(
        (
            Rule(
                "related", Follow(Ids(("source",)), (Step("relationship"),)), Detail.REF
            ),
        )
    )
    if propagates:
        with pytest.raises(type(error)) as raised:
            evaluate(Handle(), selection, reference=True)
        assert raised.value is error
    else:
        assert not evaluate(Handle(), selection, reference=True).records
