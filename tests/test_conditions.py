import pytest
from gyldan_core import Bound, Condition, ConditionKind, Look, LookKind, NotAcceptable
from gyldan_core import PropertyType as T
from gyldan_core import PropertyValue as V
from gyldan_core import Test as Predicate
from gyldan_core import TestKind as Kind


def test_immutable_inspectable_boolean_algebra():
    leaf = Condition.leaf(Look("x"), Predicate(Kind.EQUAL, (V(5, T.BIGINT),)))
    tree = (leaf & ~leaf) | Condition.all_of()
    assert tree.kind is ConditionKind.ANY
    assert tree.children[0].children[1].kind is ConditionKind.NOT
    assert Condition.negation(leaf) == ~leaf
    assert leaf.test.values[0].value == 5
    with pytest.raises(AttributeError):
        leaf.look = Look("y")


@pytest.mark.parametrize("operand", [1, True, "x"])
def test_negation_rejects_non_condition_operands(operand):
    with pytest.raises(NotAcceptable, match="^invalid_condition$"):
        Condition.negation(operand)


@pytest.mark.parametrize("needle", [V("", T.STRING), V(b"", T.BYTES), V(b"\xff", T.BYTES)])
def test_substring_retains_exactly_one_typed_needle(needle):
    predicate = Predicate.substring(needle)
    assert predicate.kind is Kind.SUBSTRING
    assert predicate.values == (needle,)


@pytest.mark.parametrize(
    "factory",
    [
        lambda: Look("x", LookKind.ENTRY),
        lambda: Look("x", LookKind.SINGLE, 1),
        lambda: Predicate(Kind.EQUAL),
        lambda: Predicate(Kind.SUBSTRING),
        lambda: Predicate.substring(V(1, T.NUMBER)),
        lambda: Predicate(Kind.EXISTS, (V(1, T.NUMBER),)),
        lambda: Predicate(Kind.RANGE, lower=Bound(V(None, T.CONCEPT_INSTANCE))),
        lambda: Predicate(
            Kind.RANGE, lower=Bound(V("a", T.STRING)), upper=Bound(V(2, T.BIGINT))
        ),
        lambda: Condition(ConditionKind.NOT),
        lambda: Condition(ConditionKind.LEAF),
    ],
)
def test_malformed_ast_refused_at_construction(factory):
    with pytest.raises(NotAcceptable):
        factory()
