import gyldan_core as core
import pytest
from gyldan_core import NotAcceptable, query
from gyldan_core import PropertyType as T
from gyldan_core import PropertyValue as V


def test_one_shared_ast_and_cpp_constructor_forms():
    assert core.Condition is query.Condition
    assert core.Test is query.Test
    single = query.Condition.leaf("value", query.Test.equals(V(5, T.BIGINT)))
    entry = query.Condition.leaf(
        "items", query.Look.entry(query.QueryKey(True)), query.Test.exists()
    )
    any_entry = query.Condition.leaf(
        "items", query.Look.any_entry(), query.Test.one_of((V(3, T.NUMBER),))
    )
    tree = query.Condition.negation(query.Condition.any_of(single, entry, any_entry))
    assert tree.kind.value == "negation"
    assert (
        single.test.kind.value == "equals" and single.look.kind.value == "single_value"
    )
    assert entry.look.key == query.QueryKey(True)
    assert any_entry.look.kind.value == "any_entry"
    assert single.property == "value"
    with pytest.raises(NotAcceptable):
        query.Condition.leaf("", query.Test.exists())


@pytest.mark.parametrize("key", [None, query.QueryKey(None)])
def test_entry_requires_a_concrete_key(key):
    with pytest.raises(NotAcceptable, match="^invalid_look$"):
        query.Look.entry(key)


@pytest.mark.parametrize("key", [0, False, query.QueryKey(0), query.QueryKey(False)])
def test_entry_preserves_valid_falsy_keys(key):
    assert query.Look.entry(key).key == query.QueryKey(key)


def test_entry_condition_equality_distinguishes_tagged_key_kinds():
    def entry(key):
        return query.Condition.leaf("items", query.Look.entry(key), query.Test.exists())

    assert len({entry(True), entry(1), entry(1.0)}) == 3
    assert entry(1) == entry(query.QueryKey(1))
    assert hash(entry(1)) == hash(entry(query.QueryKey(1)))


def test_tagged_key_order_magnitude_normalization_and_hashing():
    Key = query.QueryKey
    keys = [
        Key(None),
        Key(False),
        Key(True),
        Key(-(1 << 400)),
        Key(1 << 400),
        Key(-1.0),
        Key(0.0),
        Key("a"),
    ]
    assert sorted(keys[3:] + keys[:3]) == keys
    assert Key(-0.0) == Key(0.0) and hash(Key(-0.0)) == hash(Key(0.0))
    assert len({Key(True), Key(1), Key(1.0)}) == 3
