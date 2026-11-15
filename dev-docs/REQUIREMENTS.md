# gyldan-core-py: requirements

Status: 16 November 2026. Requirements, with the interface. Every proposed
addition to the interface is listed under Deferred.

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

### General

- **PYC-1.** It is pure Python and imports nothing outside the standard
  library. Installing it needs no compiler.
- **PYC-2.** It contains no store. A store is a class elsewhere that
  implements these abstract classes.
- **PYC-3.** It states the same model as gyldan-core. Where the two differ in
  form, each call here has one meaning in gyldan-core's terms, and this
  repository says what it is, in the table under the interface.
- **PYC-4.** Instances and handles are named by text ids. A UUID is its text
  form.
- **PYC-5.** A value travels with its property type, so that a number that is
  an integer and one that is a float are told apart, and an integer of any
  size is a `bigint`.
- **PYC-6.** A Python `int` of any size is accepted wherever an integer is.
- **PYC-7.** It supplies the conformance tests: each states one rule of the
  interface, and the whole suite is run against any implementation by naming
  that implementation in one place. The suite uses only the calls of the
  interface below. A case that needs a call added later is added with that
  call.
- **PYC-8.** The suite includes a long random run, checked at every step
  against a model written in the test. The run covers transactions open on
  several handles at once, children of both modes several levels deep, merges
  of everything and of a selection, reads through live and fixed handles, and
  the changes that touched a property.
- **PYC-32.** *Later.* Once the query calls are in the interface, the random
  run also runs a random condition tree after every step, through a live or
  a fixed handle, and compares the answer with the model's.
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

### Values and keys

- **PYC-19.** A value carries a concrete type and is a single value.
  `UNKNOWN` is the declared type of a property only: a value tagged `UNKNOWN`
  is refused. A list or a map is held as a keyed property, never as one
  value. A list is a property keyed by position, with no stored length.
- **PYC-20.** For each property type the interface states the Python type a
  value must have and the type a read returns, in the table under the
  interface. A value of any other Python type is refused with the
  not-acceptable error. An integer and a float come back as their own Python
  types.
- **PYC-16.** A key is `None`, an `int` of any size, a `str`, a `bool` or a
  `float`. Keys of different kinds name different entries, including ones
  Python treats as equal: `1`, `1.0`, `True` and `"1"` are four entries. A
  position in a list and an integer key are one kind, an `int`: nothing
  tells them apart, and position 2 and the integer key 2 are one entry. A
  float key of negative zero is the key zero. Any other key, or a NaN, is
  refused with the not-acceptable error.
- **PYC-17.** `PropertyKey` and `PropertyValue` compare and hash by kind as
  well as by value. `PropertyKey(i, "tags", 1)`, `PropertyKey(i, "tags", 1.0)`
  and `PropertyKey(i, "tags", True)` are three members of a set, and a
  `PropertyValue` holding `1` differs from one holding `1.0`.
- **PYC-18.** The ids of the built-in concepts are the text of the UUIDs
  gyldan-core fixes. Every implementation returns them, in every database.

### Reads

- **PYC-14.** A read of a single value that is not there applies the
  property's definition. It raises the not-acceptable error if the instance's
  concept does not have the property, or if the property is required, even
  when it also has a default. Otherwise it returns the definition's default
  if there is one, and raises the not-there error if there is none.
- **PYC-15.** A read of a keyed entry that is not there always raises the
  not-there error, whatever the definition says.
- **PYC-30.** A property name that is not valid text, such as `None`, a
  number, bytes, a tuple or text that cannot be encoded, is treated as a
  property that is not defined, and is refused with the not-acceptable
  error.
- **PYC-31.** `get_concept_instance` raises the not-there error for an
  instance that is not an instance of the named concept.

### Concepts and definitions

- **PYC-21.** `define_property` creates a definition and attaches it to the
  concept. On a name the concept itself already has, it revises that
  definition instead: the definition keeps its identity, the same id is
  returned, every concept sharing it sees the revision, and the old default
  is removed when none is given. A revision takes the old default away
  before it writes the type, so that the type can change. It refuses with
  the not-acceptable error, before anything is written, a name that is not
  text or is empty, a type that is not a property type, a `required` that is
  not a `bool`, and a default whose type is not the property's. It needs a
  transaction.
- **PYC-22.** `use_property` attaches a definition that is already there to
  the concept, under the definition's own name. It refuses, with the
  not-acceptable error, a definition that lacks a name, a type or `required`,
  and an instance that is not a property definition. It needs a transaction.
- **PYC-24.** `get_property_definitions` and `get_property_definition` answer
  for the properties a concept has, its own and inherited.
  `get_property_definition` raises the not-acceptable error if there is none
  under the name. `define_property` looks at the concept's own only.
- **PYC-25.** A default that is an explicit null is different from no
  default: a read returns the null, and once the default is removed the read
  raises the not-there error. A default has its property's declared type. A
  default is read as it was at the change being read. Changing it adds no
  change to any instance that reads it.
- **PYC-23.** A builder builds one instance of the concept it was got from,
  and builds once: a second `build`, and a value given to it after it has
  built, are refused with the not-allowed error. `build` needs a
  transaction. Its name is written as the instance's `name` property and
  each value given to it is written as a property, all under the checks of an
  ordinary write. So a name that is not empty is refused where the concept
  has no `name`, an empty name is refused for a new concept, and so is a
  concept name already taken. A builder got from an instance that is not a
  concept fails at `build`. If anything is refused, nothing of the instance
  is left in the transaction. `create_instance` is the same with no name and
  no values.

### Change numbers and versions

- **PYC-33.** A change number is an `int` and belongs to one handle: each
  handle numbers its own changes, and the same number in a child and in its
  parent is unrelated (CORE-130 of gyldan-core). `commit` returns a number
  of the handle's own layer, and the number the handle already had when the
  transaction changed nothing. `merge` and `merge_to_parent` return a number
  of the parent's layer.
- **PYC-34.** `get_version` returns the handle's version, a `Version`: one
  pair of handle UUID, as text, and change number for each layer from the
  handle to the root (CORE-131, CORE-137). With a transaction open it is the
  version the transaction took when it started (CORE-135). A `Version`
  compares and hashes by its pairs.
- **PYC-35.** `at` takes a `Version`, or an `int` that is a change number of
  the handle's own layer. Given the `int`, the handle is fixed at that change
  and reads its parents at the base the change recorded (CORE-133).
  `record_at` takes the same.
- **PYC-36.** `last_change_number` returns a `LayerChange`: the UUID of the
  handle whose layer holds the change, as text, and the change's number
  there. The last change that touched an instance can lie in a parent's
  layer, where a number alone would not name it (CORE-138).

### History and handles

- **PYC-26.** `previous` returns the instance as of the last earlier change
  that touched it, bound to a handle fixed at that change, or `None` if there
  is none. `record_at` is the instance through the handle fixed as `at`
  fixes it, and raises the not-there error if the instance is not visible
  then. `at` raises the not-there error for a change number below zero or
  above the handle's own latest, and for a version gyldan-core refuses
  (CORE-31). `get_handle` on an instance returns the exact live or fixed
  handle the instance is bound to.
- **PYC-27.** `at` works on a handle that is already fixed, for any change
  of its own layer at or before the one in its version. The history calls on
  a fixed handle answer as of its version.
- **PYC-28.** `iterator` yields the handle and then each of its descendants,
  depth first, in the order they were made. `iterator_for` yields the handle
  fixed at each change that touched any of the given properties, those of
  one layer oldest first. The order between a child's changes and its
  parents', and what `previous` and `iterator_for` fix a handle at for a
  change in a parent's layer, follow open decision 1 of gyldan-core.

### Errors

- **PYC-29.** There are six error classes, each with a named reason: not
  there, which extends `KeyError`; not acceptable, which extends
  `ValueError`; not allowed in the present state, which extends
  `RuntimeError`; writer busy, which extends `RuntimeError`; commit outcome
  unknown, which extends `OSError`; and database refused, which extends
  `RuntimeError`. So `except KeyError` and `except ValueError` keep the
  meanings "not there" and "not acceptable". The first five are raised in
  the cases gyldan-core names for their kinds. A call on a storage in a
  child of `fork` is among them, as not allowed in the present state
  (CORE-139 of gyldan-core), and a call on a storage that has been closed is
  not allowed in the present state too. Database refused is raised when a
  database cannot be made or opened as asked, and when a later call is
  refused because the database has to be opened again, as after its files
  were replaced, with the reason the implementation that opens it names. A
  failure of the operating system is Python's own `OSError`.

## Interface

Module `gyldan_core`.

```python
class HandleEnum(Enum):
    COW = "cow"
    OVERLAY = "overlay"

@dataclass(frozen=True)
class HandleId:
    id: str

class PropertyType(Enum):
    STRING = "string"
    NUMBER = "number"            # a 64-bit integer or a float
    BIGINT = "bigint"            # an integer of any size
    BOOLEAN = "boolean"
    NULL = "null"
    CONCEPT_INSTANCE = "concept_instance"
    UNKNOWN = "unknown"          # the declared type of a property only (PYC-19)

class AllKeysEnum(Enum):
    ALL = "all"

Key = int | str | bool | float | None     # PYC-16; None for a single value

@dataclass(frozen=True)
class PropertyKey:                        # equality and hashing: PYC-17
    record_id: str
    property_name: str
    property_instance_id: Key             # the key of an entry; None for a single value

@dataclass(frozen=True)
class PropertyValue:                      # equality and hashing: PYC-17
    value: Any                            # by property type: see the table below
    property_type: PropertyType

@dataclass(frozen=True)
class LayerChange:                        # PYC-36: one change, by its handle and its number
    handle_uuid: str
    change_number: int

@dataclass(frozen=True)
class Version:                            # PYC-34
    layers: tuple[LayerChange, ...]       # from the handle to the root

ROOT_CONCEPT_ID = "92bf4a45-2d96-5038-868e-e92ccefc6052"            # PYC-18
ROOT_CONCEPT_NAME = "concept"
ROOT_PROPERTY_CONCEPT_ID = "0a99b202-ba30-5448-937c-34fd2983fb63"   # PYC-18
ROOT_PROPERTY_NAME = "property"


# Errors (PYC-9, PYC-29). Each has a `reason`: the named reason, as text.
class NotThere(KeyError): ...             # something asked for is not there
class NotAcceptable(ValueError): ...      # a value given is not acceptable
class NotAllowed(RuntimeError): ...       # the call is not allowed in the present state
class WriterBusy(RuntimeError): ...       # another writer holds the handle's lock
class CommitOutcomeUnknown(OSError): ...  # the storage refuses changes until it is opened again
class DatabaseRefused(RuntimeError): ...  # a database cannot be made or opened as asked, or has to be opened again


class ConceptBuilder(ABC):
    def get_concept_name(self) -> str: ...
    def set_property(self, property_name: str, value: PropertyValue) -> None: ...
    def set_keyed_property(self, property_name: str, property_instance_id: Key,
                           value: PropertyValue) -> None: ...
    def build(self) -> str: ...            # the new instance's id; raises if refused (PYC-23)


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
    def get_keyed_property(self, property_name: str, property_instance_id: Key) -> PropertyValue: ...
    def set_property(self, property_name: str, value: PropertyValue) -> None: ...
    def set_keyed_property(self, property_name: str, property_instance_id: Key,
                           value: PropertyValue) -> None: ...
    def remove_property(self, property_name: str) -> None: ...


class Handle(ABC):
    def get_id(self) -> str: ...
    def get_version(self) -> Version: ...  # PYC-34
    def close(self) -> None: ...

    # Instances
    def get_instance(self, instance_id: str) -> ConceptInstance: ...
    def get_concept(self, concept_name: str) -> ConceptInstance: ...
    def get_concept_instance(self, concept_name: str, instance_id: str) -> ConceptInstance: ...

    # Store properties
    def get_store_property(self, property_name: str) -> PropertyValue: ...
    def set_store_property(self, property_name: str, value: PropertyValue) -> None: ...
    def get_keyed_property(self, property_name: str, property_instance_id: Key) -> PropertyValue: ...

    # Transactions
    def start_transaction(self) -> Self: ...
    def commit(self) -> int: ...           # the change number, of this handle's layer (PYC-33)
    def rollback(self) -> None: ...

    # History
    def at(self, version: Version | int) -> Self: ...                 # PYC-35
    def record_at(self, instance_id: str, version: Version | int) -> ConceptInstance: ...
    def previous(self, instance_id: str) -> ConceptInstance | None: ...
    def last_change_number(self, instance_id: str) -> LayerChange: ...  # PYC-36
    def iterator(self) -> Iterator[Self]: ...
    def iterator_for(self, properties: set[PropertyKey]) -> Iterator[Self]: ...

    # Children
    def create_handle(self, mode: HandleEnum) -> Self: ...
    def merge(self) -> int: ...            # a change number of the parent's layer (PYC-33)
    def merge_to_parent(self, keys: set[PropertyKey] | AllKeysEnum) -> int: ...


class StorageIf(ABC):
    def get_handle(self, key: str) -> Handle: ...
```

The Python value of each property type (PYC-20):

| Property type | A value written is | A read returns |
| --- | --- | --- |
| `STRING` | a `str` | a `str` |
| `NUMBER` | an `int` that fits 64 bits signed, or a `float`; never a `bool` | an `int` or a `float`, as it was written |
| `BIGINT` | an `int` of any size; never a `bool` | an `int` |
| `BOOLEAN` | a `bool` | a `bool` |
| `NULL` | `None` | `None` |
| `CONCEPT_INSTANCE` | the id of an instance the handle can see, as text, or `None` for a null reference | the same |
| `UNKNOWN` | never the type of a value | never |

What each call means in gyldan-core's terms (PYC-3). The names on the right
are calls of gyldan-core's `Handle` unless marked.

| Call | In gyldan-core's terms |
| --- | --- |
| `StorageIf.get_handle` | `Storage::get_handle` |
| `Handle.get_id` | `label` |
| `Handle.get_version` | `version` |
| `Handle.close` | `close` |
| `Handle.get_instance` | `concept_of`, to see that the handle can see the instance; the result is bound to the handle |
| `Handle.get_concept` | `find_concept` |
| `Handle.get_concept_instance` | `find_concept` and `concept_of`, compared |
| `Handle.get_store_property` | `try_get_store` with no key; the not-there error if there is none |
| `Handle.get_keyed_property` | `try_get_store` with the key; the not-there error if there is none |
| `Handle.set_store_property` | `set_store` with no key |
| `Handle.start_transaction`, `commit`, `rollback` | the calls of the same names |
| `Handle.at` | `at`, of a version or of a change number |
| `Handle.record_at` | `at`, then as `get_instance` |
| `Handle.previous` | `last_change`, `change_before` and `at` |
| `Handle.last_change_number` | `last_change` |
| `Handle.iterator` | the handle, then `children` of each handle met, depth first |
| `Handle.iterator_for` | `changes_touching`, then `at` for each change |
| `Handle.create_handle` | `create_handle` |
| `Handle.merge` | `merge_all_to_parent` |
| `Handle.merge_to_parent` | `merge_to_parent`; with `AllKeysEnum.ALL`, `merge_all_to_parent` |
| `ConceptInstance.get_handle` | none: the handle the instance is bound to |
| `ConceptInstance.get_instance_id` | none: the id the instance was got by |
| `ConceptInstance.get_concept_id` | `concept_of` |
| `ConceptInstance.get_concept_name` | `concept_name` |
| `ConceptInstance.get_property_definitions` | `all_property_definitions` |
| `ConceptInstance.get_property_definition` | `property_definition` |
| `ConceptInstance.define_property` | on a new name: `create_instance` of `property` with its `name`, `property_type`, `required` and `default`, then `set` of one entry of the concept's `properties`. On a name the concept itself has: `set` on that definition, and `remove` of its `default` when none is given |
| `ConceptInstance.use_property` | `concept_of`, to see that the instance is a property definition; `try_get` of the definition's `name`, `property_type` and `required`; then `set` of one entry of the concept's `properties` |
| `ConceptInstance.create_instance` | `create_instance` with no name and no initial values |
| `ConceptInstance.get_concept_builder`, then `ConceptBuilder.build` | `create_instance` with the name and the builder's values |
| `ConceptInstance.get_property` | `reading`, then the rule of PYC-14 |
| `ConceptInstance.get_keyed_property` | with a key: `get`. With `None`: as `get_property` |
| `ConceptInstance.set_property`, `set_keyed_property` | `set` |
| `ConceptInstance.remove_property` | `remove` with no key |

## Tests required

- The conformance suite, which this repository cannot run alone. It is run by
  gyldan-test-py and gyldan-python on their implementations.
- The value types: equality and hashing of `PropertyKey` and `PropertyValue`,
  including keys and values that Python treats as equal (PYC-17).
- The error classes: each is caught by the Python exception it extends
  (PYC-29).
- `Version` and `LayerChange`: equality and hashing by their pairs (PYC-34).

The conformance suite covers at least:

- The built-in concepts under their ids, in two databases (PYC-18).
- Values: each property type with the Python types it takes and returns, and
  each refusal (PYC-19, PYC-20).
- Keys: one entry for each kind, a tuple and a NaN refused, and an integer
  key of any size (PYC-16).
- A value that is not there: required, with a default, with neither, not
  defined, and under a key (PYC-14, PYC-15); a name that is not text
  (PYC-30).
- Definitions: defined, shared, revised and used; inherited ones; defaults,
  a null default among them, read at an earlier change (PYC-21, PYC-22,
  PYC-24, PYC-25).
- A builder: each refusal, and nothing left behind (PYC-23).
- Change numbers and versions: a child and its parent numbered apart, and
  what `commit` and a merge return (PYC-33); the version of a root, of an
  overlay before and after its parent commits, and of a copy-on-write child
  (PYC-34); `at` of a version and of a change number, the second reading the
  parents at that change's base (PYC-35); the last change of an instance in
  the handle's layer and in a parent's (PYC-36).
- History: `previous`, `record_at`, `at` at and beyond each end, a fixed
  handle fixed again (PYC-26, PYC-27); `iterator` over a tree of handles and
  `iterator_for` (PYC-28).
- The random run of PYC-8.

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
- **The random run's queries:** PYC-32.

Decisions that go with them, to be made then:

- **Calls to add.** The object layer of gyldan-python needs eight calls that
  are not in the interface above: the keys of a keyed property; whether a
  concept is, or extends, another; every instance of a concept; the
  instances of a concept for which a condition holds; whether a transaction
  is open; removing one entry of a keyed property; which database a handle
  belongs to, so that two handles can be asked whether they share one; and a
  read that gives a value together with its definition's `required` and
  `default`, in one state. The fourth also needs a Python form for a
  condition tree, which belongs in this interface. Without them the object
  layer cannot be written against this interface alone: it shortens a list
  and drops a map entry by removing one entry, it checks that a reference
  stays within one database, and it reads a value and its default in one
  read.
- **How a removal names the entry:** a key argument on `remove_property`, or
  another form.
- **Calls the conformance suite will use.** Three more calls of the C++
  interface serve conformance cases: the definitions a concept defines
  itself, apart from those it inherits; whether a handle is fixed; and
  writing a keyed store property (reading one is in the interface above).
  Each is added with the cases that use it (PYC-7).
- **Needs with no call yet.** A layer above also needs: the properties a
  given change touched; the latest change to one property, which a caller
  can find only as the last handle `iterator_for` yields; the outcome of a
  transaction, by its identity, after a commit whose outcome is not known; a
  statement of which calls may be made from several threads; and a statement
  of what a handle or an instance that is kept does after its handle is
  closed. The first and third, and the threads, are open decisions of
  gyldan-core, and are settled there first.
- **PYC-10 and PYC-11 are requirements with no call yet** in the interface
  above. Database refused (PYC-29) is the error of the calls that PYC-11
  adds, and of the opening calls an implementation has until then.
- **Whether ids stay text** or become `uuid.UUID`, and whether a handle's
  UUID gets a call: `get_id` gives the handle's label, while a `Version` and
  a `LayerChange` name a handle by its UUID.
- **Whether `iterator` and `iterator_for` stay,** given `at` and the history
  calls.
- **Whether `HandleId` stays.** No call takes or returns it.

## Open decisions

1. **Whether `get_concept_instance` accepts an instance of a concept that
   extends the named one** (PYC-31), as a listing of the named concept's
   instances does, or only an instance of exactly the named concept.

Decided elsewhere, and shaping this interface: open decision 1 of gyldan-core
(how the history calls order the changes of a child against those of its
parents) settles what `previous` and `iterator_for` give across layers
(PYC-26, PYC-28).
