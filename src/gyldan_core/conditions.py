"""Inspectable query algebra; evaluation belongs to the provider."""

from dataclasses import dataclass
from enum import Enum

from .errors import NotAcceptable
from .values import Key, PropertyType, PropertyValue, _key, _text


class LookKind(Enum):
    SINGLE = "single"
    ENTRY = "entry"
    ANY_ENTRY = "any_entry"


class TestKind(Enum):
    EXISTS = "exists"
    EQUAL = "equal"
    IN = "in"
    RANGE = "range"


class ConditionKind(Enum):
    ALL = "all"
    ANY = "any"
    NOT = "not"
    LEAF = "leaf"


@dataclass(frozen=True)
class Look:
    property_name: str
    kind: LookKind = LookKind.SINGLE
    key: Key = None

    def __post_init__(self):
        _text(self.property_name)
        _key(self.key)
        if (
            not isinstance(self.kind, LookKind)
            or (self.kind is LookKind.ENTRY and self.key is None)
            or (self.kind is not LookKind.ENTRY and self.key is not None)
        ):
            raise NotAcceptable("invalid_look")


@dataclass(frozen=True)
class Bound:
    value: PropertyValue
    inclusive: bool = True

    def __post_init__(self):
        if (
            not isinstance(self.value, PropertyValue)
            or type(self.inclusive) is not bool
        ):
            raise NotAcceptable("invalid_bound")


def _family(value):
    if value.property_type in (PropertyType.NUMBER, PropertyType.BIGINT):
        return "numeric"
    return value.property_type.value


@dataclass(frozen=True)
class Test:
    kind: TestKind
    values: tuple[PropertyValue, ...] = ()
    lower: Bound | None = None
    upper: Bound | None = None

    def __post_init__(self):
        if (
            not isinstance(self.kind, TestKind)
            or type(self.values) is not tuple
            or any(not isinstance(x, PropertyValue) for x in self.values)
            or any(
                x is not None and not isinstance(x, Bound)
                for x in (self.lower, self.upper)
            )
        ):
            raise NotAcceptable("invalid_test")
        if (
            (self.kind is TestKind.EQUAL and len(self.values) != 1)
            or (self.kind in (TestKind.EXISTS, TestKind.RANGE) and self.values)
            or (self.kind is not TestKind.RANGE and (self.lower or self.upper))
        ):
            raise NotAcceptable("invalid_test")
        bounds = [b.value for b in (self.lower, self.upper) if b is not None]
        if self.kind is TestKind.RANGE and any(
            _family(v) in ("null", "concept_instance") for v in bounds
        ):
            raise NotAcceptable("unordered_bound")
        if len(bounds) == 2 and _family(bounds[0]) != _family(bounds[1]):
            raise NotAcceptable("incompatible_bounds")


@dataclass(frozen=True)
class Condition:
    kind: ConditionKind
    children: tuple["Condition", ...] = ()
    look: Look | None = None
    test: Test | None = None

    def __post_init__(self):
        if (
            not isinstance(self.kind, ConditionKind)
            or type(self.children) is not tuple
            or any(not isinstance(x, Condition) for x in self.children)
        ):
            raise NotAcceptable("invalid_condition")
        if self.kind is ConditionKind.LEAF:
            if (
                self.children
                or not isinstance(self.look, Look)
                or not isinstance(self.test, Test)
            ):
                raise NotAcceptable("invalid_condition")
        elif (
            self.look is not None
            or self.test is not None
            or (self.kind is ConditionKind.NOT and len(self.children) != 1)
        ):
            raise NotAcceptable("invalid_condition")

    @classmethod
    def leaf(cls, look: Look, test: Test):
        return cls(ConditionKind.LEAF, look=look, test=test)

    @classmethod
    def all_of(cls, *children):
        return cls(ConditionKind.ALL, children)

    @classmethod
    def any_of(cls, *children):
        return cls(ConditionKind.ANY, children)

    def __and__(self, other):
        return Condition.all_of(self, other)

    def __or__(self, other):
        return Condition.any_of(self, other)

    def __invert__(self):
        return Condition(ConditionKind.NOT, (self,))
