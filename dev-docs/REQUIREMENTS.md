# gyldan-core-py: requirements

Status: 16 November 2026. Requirements, with the interface. The classes below
are the interface in use today, restated with three names changed; every
difference and every proposed change is listed under open decisions.

## Purpose

gyldan-core-py is the gyldan database as a Python program sees it: the
abstract classes for a storage, a handle and an instance, the value types,
the errors, and the tests any implementation must pass.

It is pure Python and has no implementation in it. It is the Python
counterpart of [gyldan-core](../../gyldan-core/dev-docs/REQUIREMENTS.md).

## Where it sits

- **Uses:** the Python standard library only.
- **Used by:** [gyldan-test-py](../../gyldan-test-py/dev-docs/REQUIREMENTS.md)
  and [gyldan-python](../../gyldan-python/dev-docs/REQUIREMENTS.md). See
  [the repository map](../../dev-docs/repo-map.md).
- **Python:** 3.12 or later.

## Requirements

- **PYC-1.** It is pure Python and imports nothing outside the standard
  library. Installing it needs no compiler.
- **PYC-2.** It contains no store. A store is a class elsewhere that
  implements these abstract classes.
- **PYC-3.** It states the same model as gyldan-core. Where the two differ in
  form, each call here has one meaning in gyldan-core's terms, and this
  repository says what it is.
- **PYC-4.** Instances and handles are named by text ids. A UUID is its text
  form.
- **PYC-5.** A value travels with its property type, so that a number that is
  an integer and one that is a float are told apart, and an integer of any
  size is a `bigint`.
- **PYC-6.** A Python `int` of any size is accepted wherever an integer is.
- **PYC-7.** It supplies the conformance tests: each states one rule of the
  interface, and the whole suite is run against any implementation by naming
  that implementation in one place.
- **PYC-8.** The suite includes a long random run, checked at every step
  against a model written in the test.
- **PYC-9.** The errors an implementation raises are classes defined here, so
  that a caller catches the same class whichever implementation is behind the
  interface.
- **PYC-10.** A read of a value that is not there has a form that returns a
  default and raises nothing.
- **PYC-12.** Its tests are written for `pytest`.
- **PYC-13.** It is installed as `gyldan-core-py` and imported as
  `gyldan_core`. It shares no import root with any other package, so it can
  be installed alone.
- **PYC-11.** How a database is opened, created and chosen from a folder that
  holds several is part of the interface, so that a caller is not written
  against one implementation's opening call.

## Interface

Module `gyldan_core`.

```python
class HandleMode(Enum):
    COW = "cow"
    OVERLAY = "overlay"

class PropertyType(Enum):
    STRING = "string"
    NUMBER = "number"            # a 64-bit integer or a float
    BIGINT = "bigint"            # an integer of any size
    BOOLEAN = "boolean"
    NULL = "null"
    CONCEPT_INSTANCE = "concept_instance"
    UNKNOWN = "unknown"

class AllKeys(Enum):
    ALL = "all"

@dataclass(frozen=True)
class PropertyKey:
    record_id: str
    property_name: str
    property_instance_id: str | None      # the key of an entry; None for a single value

@dataclass(frozen=True)
class PropertyValue:
    value: Any
    property_type: PropertyType

ROOT_CONCEPT_ID = "__concept__"
ROOT_CONCEPT_NAME = "concept"
ROOT_PROPERTY_CONCEPT_ID = "__property__"
ROOT_PROPERTY_NAME = "property"


class ConceptBuilder(ABC):
    def get_concept_name(self) -> str: ...
    def set_property(self, property_name: str, value: PropertyValue) -> None: ...
    def set_keyed_property(self, property_name: str, property_instance_id: str | None,
                           value: PropertyValue) -> None: ...
    def build(self) -> str: ...            # the new instance's id; raises if incomplete


class ConceptInstance(ABC):
    def get_handle(self) -> "Handle": ...
    def get_instance_id(self) -> str: ...
    def get_concept_id(self) -> str: ...

    # For an instance that is a concept
    def get_concept_name(self) -> str: ...
    def get_property_definitions(self) -> dict[str, "ConceptInstance"]: ...
    def get_property_definition(self, property_name: str) -> "ConceptInstance": ...
    def define_property(self, name: str, property_type: PropertyType, required: bool,
                        default: PropertyValue | None = None) -> str: ...
    def use_property(self, property_id: str) -> None: ...
    def create_instance(self) -> str: ...
    def get_concept_builder(self, concept_name: str) -> ConceptBuilder: ...

    # For any instance
    def get_property(self, property_name: str) -> PropertyValue: ...
    def get_keyed_property(self, property_name: str, property_instance_id: str | None) -> PropertyValue: ...
    def set_property(self, property_name: str, value: PropertyValue) -> None: ...
    def set_keyed_property(self, property_name: str, property_instance_id: str | None,
                           value: PropertyValue) -> None: ...
    def remove_property(self, property_name: str) -> None: ...


class Handle(ABC):
    def get_id(self) -> str: ...
    def get_version(self) -> int: ...
    def close(self) -> None: ...

    # Instances
    def get_instance(self, instance_id: str) -> ConceptInstance: ...
    def get_concept(self, concept_name: str) -> ConceptInstance: ...
    def get_concept_instance(self, concept_name: str, instance_id: str) -> ConceptInstance: ...

    # Store properties
    def get_store_property(self, property_name: str) -> PropertyValue: ...
    def set_store_property(self, property_name: str, value: PropertyValue) -> None: ...
    def get_keyed_property(self, property_name: str, property_instance_id: str | None) -> PropertyValue: ...

    # Transactions
    def start_transaction(self) -> Self: ...
    def commit(self) -> int: ...           # the change number
    def rollback(self) -> None: ...

    # History
    def at(self, change_number: int) -> Self: ...
    def record_at(self, instance_id: str, change_number: int) -> ConceptInstance: ...
    def previous(self, instance_id: str) -> ConceptInstance | None: ...
    def last_change_number(self, instance_id: str) -> int: ...
    def iterator(self) -> Iterator[Self]: ...
    def iterator_for(self, properties: set[PropertyKey]) -> Iterator[Self]: ...

    # Children
    def create_handle(self, mode: HandleMode) -> Self: ...
    def merge(self) -> int: ...
    def merge_to_parent(self, keys: set[PropertyKey] | AllKeys) -> int: ...


class Storage(ABC):
    def get_handle(self, key: str) -> Handle: ...
```

## Tests required

- The conformance suite, which this repository cannot run alone. It is run by
  gyldan-test-py and gyldan-python on their implementations.
- The value types: equality and hashing of `PropertyKey` and `PropertyValue`.

## Out of scope

- Any store.
- Objects generated from concepts, queries as objects, folders and
  migrations: [gyldan-python](../../gyldan-python/dev-docs/REQUIREMENTS.md).

## Deferred

Not in the first build. Each is an addition that can be made later without
undoing what is built first.

- **The additions to this interface** are settled when work on the Python
  repositories starts, not before. Until then the interface is as written
  above. PYC-10 and PYC-11 stand as requirements; the calls that meet them
  are chosen then.

Decisions that go with them, to be made then:

- **Calls to add now.** The object layer already uses five calls that are
  not in the interface above: the keys of a keyed property; whether a
  concept is, or extends, another; every instance of a concept; the
  instances of a concept for which a condition holds; and whether a
  transaction is open. The fourth also needs a Python form for a condition
  tree, which belongs in this interface. Without them the object layer cannot be written
  against this interface alone.
- **Calls to add later, or not at all.** The C++ interface also has: removing
  one entry of a keyed property; the definitions a concept inherits; whether a handle is fixed; and a keyed store property.
  Nothing written in Python uses them yet.
- **PYC-10 and PYC-11 are requirements with no call yet** in the interface
  above.
- **Whether ids stay text** or become `uuid.UUID`.
- **Whether `iterator` and `iterator_for` stay,** given `at` and the history
  calls.
- **Three class names.** `HandleMode`, `AllKeys` and `Storage` are proposed
  here. The interface in use today calls them `HandleEnum`, `AllKeysEnum` and
  `StorageIf`.

## Open decisions

None.
