# gyldan-core-py design

Status: 16 November 2026. Documentation design, including the revised Python
query requirements PY-27 and PY-37 to PY-41. Ready for implementation subject
to the named provider handshakes below. No runtime validation is claimed.

## Responsibility and authority

This repository defines the Python storage model: abstract storage, handle,
instance and builder interfaces; immutable values and keys; named errors; and
the reusable semantic conformance suite. It contains no database implementation,
native bindings, generated classes, schema cache, files, persistence or locks.
The package is `gyldan-core-py`, its sole import root is `gyldan_core`, and its
runtime requires Python 3.12 or later and only the standard library.

[Requirements](REQUIREMENTS.md) govern this repository. The
[design brief](../../dev-docs/DESIGN_BRIEF.md) and
[dependency contracts](../../dev-docs/DEPENDENCY_CONTRACTS.md) govern scope and
cross-repository interpretations. The implementation agent may change this
repository's package, packaging metadata, tests and developer documentation;
changes to a provider or consumer need coordination with its owner. This design
task changes documentation only.

Direct production dependencies: none. `pytest` is a development/test dependency,
imported only when the suite runs; importing or installing the runtime package
must not require it. The C++ counterpart
[gyldan-core](../../gyldan-core/dev-docs/REQUIREMENTS.md) is a semantic reference,
not an import or build dependency. The consumers are
[gyldan-test-py](../../gyldan-test-py/dev-docs/REQUIREMENTS.md) and
[gyldan-python](../../gyldan-python/dev-docs/REQUIREMENTS.md). Released YIDL and
pybind11 belong to the latter; neither is needed here, including by the semantic
suite.

Existing interface names and constants are the baseline. The requirements label
`HandleMode`, `AllKeys` and `Storage` as proposed renamings. Use those names in
the new package design, with the final spelling confirmed jointly with both
consumers before their first implementation. Compatibility aliases are outside
this package's requirements. Every additional public
name below is a design proposal, not a silent amendment to requirements.

## Package structure

| Module | Owned content |
| --- | --- |
| `gyldan_core.__init__` | Deliberate public re-exports; no backend discovery or side effects. |
| `gyldan_core.values` | Property types, immutable values, tagged entry keys, property selectors, canonical identities, read/history tokens and text validation. |
| `gyldan_core.errors` | Shared exception classes and stable reason names. |
| `gyldan_core.interfaces` | Storage, handle, instance and builder ABCs with complete semantic docstrings. |
| `gyldan_core.conditions` | Immutable query expression nodes corresponding to core's condition algebra. |
| `gyldan_core.opening` | Structural provider protocols, open results and lifecycle contract. |
| `gyldan_core.conformance` | Reusable pytest tests, fixture specification, simple oracle and operation trace format; not imported by the runtime root. |

The ABCs expose operations, not default implementations that simulate a store.
Small value validation and an absence-to-caller-default convenience method are
appropriate here. Query evaluation, inherited-definition resolution, history
and transaction bookkeeping belong to the backend.

## Values, identity and semantic equality

### IDs and built-ins

Public instance and handle IDs remain text (PYC-4). Ordinary instance IDs use
canonical UUID text. The existing reserved names `__concept__` and `__property__`
are the canonical Python names for core's fixed built-in UUIDs. Core owns the
UUID table; a reviewed pure-Python fixture mirrors its published constants
without a runtime C++ import. It is not a separately invented identity table.

Normalize identities before constructing or comparing value objects: either
the reserved alias or its underlying UUID becomes the same reserved alias;
every other valid UUID becomes canonical UUID text. Apply this operation to
reference-value payloads, `PropertyKey.record_id`, concept/instance/handle IDs,
history positions and any identity-bearing cache key. Thus a built-in reference
constructed directly from UUID text equals and hashes like one constructed
from its alias, before any native call. Both consumers call the same Python
normalizer, and the native adapter translates the canonical identities to core
UUIDs. Reject malformed IDs through the shared value-error contract.

Identity normalization is not text normalization: a STRING payload or ordinary
`Key.text(...)` remains literal text even when its characters spell a built-in
alias or UUID. PropertyKey's record field is an ID; its property name and
textual entry key are not. Shared fixtures test these distinctions.

A root handle's lookup key is a name, distinct from the stable handle ID it
returns. Neither a Python object's address nor its identity hash is a database
identity. Reference values carry target IDs, not `ConceptInstance` objects.
Handle/version context is supplied by the handle performing the lookup.

### Text domain

All model text is a sequence of Unicode scalar values: property values, text
keys, property/concept names and root lookup names accept ordinary Python
`str` but reject any lone surrogate code point, including a surrogate pair
represented as two Python characters. Embedded NUL and valid supplementary
characters are allowed. Preserve exact scalar sequences with no NFC/NFKC or
case normalization. Core represents the same sequences as well-formed UTF-8.

Validation may use strict UTF-8 encoding in this package; convert its
`UnicodeEncodeError` into the shared value error with proposed reason
`invalid_text`. A raw encoding exception must not leak only from the native
backend. Validate before value/key construction and before storing a name;
query operand construction also validates without store access. These are
model-string rules; filesystem path handling belongs to the folder provider
and is not silently redefined by them.

### PropertyValue

`PropertyValue` is frozen and accepts only the model's scalar alternatives.
Do not retain the example's unrestricted `Any` as permission to persist lists,
dicts, arbitrary objects, callables or Python serialization.

| Property type | Python payload | Core meaning |
| --- | --- | --- |
| STRING | `str` | Owned Unicode text. |
| NUMBER | Exact `int` within signed 64-bit range, or exact `float` | Distinct integer and binary64 alternatives. |
| BIGINT | Exact `int`, any size | Arbitrary signed integer, including small integers. |
| BOOLEAN | Exact `bool` | Boolean, distinct from either integer alternative. |
| NULL | `None` | Explicit null value. |
| CONCEPT_INSTANCE | Canonical ID text, or `None` | Instance reference, or explicit null reference. |
| UNKNOWN | No stored payload | Definition/type marker; constructing a persisted value with it is invalid. |

Use explicit equality and hashing over the property type, the scalar alternative
and its canonical payload. A generated dataclass comparison over `(value,
property_type)` alone is insufficient: Python equates `1`, `1.0` and `True`.
`NUMBER(1)` differs from `NUMBER(1.0)`; `BIGINT(1)` differs from both; explicit
null differs from null reference. The coordinated float-value proposal uses
binary64 payload bits, preserves the two zero signs, and canonicalizes every
NaN to one core-owned quiet-NaN payload. Canonical NaN values therefore compare
equal for value identity/hash; query equality remains a separate operation.
Equal values must have equal hashes. Hashes are process-local, never stored
or used to order results. The exact canonical NaN bits are a shared fixture,
not an independent Python choice.

Missing is represented by an outer `None` result; stored null remains
`PropertyValue(None, PropertyType.NULL)`. Thus no valid stored value doubles as
the missing sentinel.

All integer conversion accepts Python's arbitrary-precision `int` without a
binding-layer narrowing conversion. Explicit BIGINT values remain BIGINT at
every magnitude. For inferred values, the proposed rule chooses NUMBER for a
signed-64-bit integer and BIGINT otherwise. The PYC-6 phrase "wherever an
integer is" and NUMBER's explicit 64-bit limit need joint clarification: this
design proposes a named type/range error for an explicitly NUMBER-tagged wide
integer, never truncation or automatic mutation of an explicitly chosen type.
The consumers must not claim PYC-6 complete until that interpretation is agreed.

### Key and PropertyKey

The baseline `str | None` keyed argument cannot represent the full core key
model. Add a frozen tagged `Key` value with proposed factories `none()`,
`position(int)`, `integer(int)`, `text(str)`, `boolean(bool)` and `real(float)`.
Positions fit core's signed-64-bit position domain; arbitrary integer keys have
one form at all magnitudes. Booleans and positions are separate tags. Float
keys normalize negative zero to zero and reject NaN. The coordinated order is
no key, position, integer, text, boolean, real; within each kind use numerical
order, strict UTF-8 byte order for text, and false before true for booleans.
Infinities are accepted real keys. Core owns these semantics and shared vectors;
do not use Python's mixed numeric comparison or the encoder's physical tag order.

Existing `None` means `Key.none()` and existing `str` means `Key.text(str)`.
These shorthands remain valid. New calls accept explicit `Key`; do not guess
whether a bare `int` means a position or an integer key. The proposed expansion
of `PropertyKey.property_instance_id` accepts `Key | str | None`, normalizing
to the tagged form for equality/hash. Retain the existing field name until
both consumers agree a rename. The field identifies an entry key, not an
instance UUID. PropertyKey hashing includes the record ID, property name and
normalized key.

## Operations and their C++ meanings

All baseline methods in REQUIREMENTS remain accounted for. This table fixes
semantic mapping; it does not mandate the adapter's private method spelling.

| Python operation family | Meaning in core terms |
| --- | --- |
| `Storage.get_handle(key)` | Look up an existing named root; unknown root is a named error. Factory creation creates `main`; lookup never mutates storage. An optional factory root-name parameter remains proposed. |
| Handle ID/version and `ConceptInstance` ID/concept | Stable handle ID, observed change number, instance UUID and `concept_of`; no physical address. |
| `get_instance`, `get_concept`, `get_concept_instance` | Validate visibility; resolve concept name where applicable; the combined lookup validates membership using `concept_is_a`. |
| Concept name and property definitions | Read built-in schema instances through the same handle/view; definition results remain bound to that view. |
| `define_property`, `use_property` | One core `define_property` or `attach_property` operation in the current transaction; providers produce ordinary model operations atomically. |
| `create_instance`, `ConceptBuilder.build` | One core create-instance-with-values operation with zero or many ordered assignments, returning its ID; no Python/native loop over scalar writes. |
| Single/keyed get and set | Core get/try_get/set with no key or the normalized tagged key. |
| `remove_property` | Remove the single-value entry; it does not implicitly delete the definition or all keyed entries. |
| Store property operations | Core store-property reads/writes; no synthetic record ID visible to callers. |
| `start_transaction` | Start the target unit's transaction and return the same handle facade for the baseline fluent API. |
| `commit`, `rollback` | Publish one logical change or abandon the open transaction. |
| `at(n)`, `record_at(id,n)` | Produce a fixed handle, or an instance bound to it, using the core historical cutoff semantics. |
| Last-change and `previous` | Use a unit-qualified history position to find the most recent visible instance touch and its predecessor; return the prior instance bound to the event's recorded view, or `None`. See the explicit baseline-signature adjustment below. |
| `iterator`, `iterator_for` | Iterate fixed handles at visible changes, or changes touching the supplied selectors. |
| `create_handle(mode)` | Core overlay/COW child creation, preserving the specified inheritance semantics. |
| `merge`, `merge_to_parent` | Merge all child edits or the selected properties into one parent change; no Python conflict policy. |

`ConceptBuilder` owns a pending value map, not a transaction or storage. Its
get/set methods only inspect/update that builder. `get_concept_builder(name)`
selects the concept whose instance is being constructed. `build()` validates
the complete proposed instance before creating it; an incomplete or invalid
builder publishes nothing. Define successful-build reuse as refused, so a
second call cannot accidentally create a second instance. A recoverable
staging failure leaves the transaction's model state unchanged and usable;
fatal or unknown backend failures use the explicit session/transaction failure
contract. Schema-definition conveniences use the same rule. These are proposed
helper semantics to confirm with test-py and the native adapter.

`iterator` and `iterator_for` remain available rather than disappearing during
the redesign. Capture the view when the iterator is created; enumerate the
visible history ancestor-first, then ascending local change within each unit,
deduplicating equal positions. This is deterministic ancestry order, not a
global chronology. Yield independently owned event-view handles with the
corresponding immutable `HistoryPosition(unit_id, change_number)` available;
core's `HistoryEntry` combines this position and the exact ReadVersion to reopen.

The baseline `last_change_number(id) -> int` cannot name a touch inherited from
another unit without losing its meaning. The proposed replacement is
`last_change_position(id) -> HistoryPosition | None`. Do not return a foreign
unit's counter through the scalar method. If the old spelling is retained for
compatibility, limit it explicitly to own-unit touches; no such compatibility
promise is required for this new project. Last-change selects the nearest
unit's newest visible touch, falling back through ancestors; previous and
filtered history use the same positions. Final names are provisional, but
the unit coordinate is required. `at_view(ReadVersion)` reopens the recorded
event view after validating database/session identity and reachability.

Scalar `get_version`, `commit`, `at(n)` and `record_at(id,n)` remain local to
the target handle's unit. Python must never compare unrelated units' numbers
as a global clock. `at(n)` restores
the ancestor cutoffs recorded by that unit's change n. `fixed()` may instead
capture newer overlay-parent publications while the unit's own number remains
n. Therefore add an immutable opaque `ReadVersion` token, returned by proposed
`Handle.read_version()`, identifying the complete visible lineage. Its equality
and hash use core's view identity, including every contributing unit and pinned
change, never Python object identity. This token is an equality/cache key, not
a globally ordered integer. `get_version()` remains the local scalar for
history and commit results. Core/engine own coherent vector capture; Python
must not reproduce it by separately reading parents.

## Required interface additions

The requirements defer the *choice* of these additions until Python work starts,
not the capabilities needed to finish Python. This design resolves their shape
as proposals and names the remaining coordination points.

| Proposed surface | Required semantics and reason |
| --- | --- |
| `Handle.fixed() -> Handle` and `is_fixed() -> bool` | One atomic capture of the current committed view, CORE-4/5 and coherent YIDL schema harvesting. `fixed()` must not be implemented as two externally visible calls to `get_version()` then `at()`. |
| `Handle.read_version() -> ReadVersion` | Opaque complete-view identity, including overlay ancestor publications; use for cache validity instead of the local scalar alone. |
| `Handle.in_transaction() -> bool` | Read current handle transaction state; one of the five acknowledged object-layer gaps. |
| `ConceptInstance.keys(property_name) -> tuple[Key, ...]` | Enumerate existing keyed entries once in core key order in one captured view; no missing/null collapse. |
| `ConceptInstance.entries(property_name) -> tuple[KeyValueEntry, ...]` | One owning batch of live keyed entries in core key order from one captured view; excludes the single-valued no-key slot. Empty is not an error; unknown instance is. PY-24's keyed attribute uses this instead of keys plus one read per entry. |
| `ConceptInstance.is_a(concept_id) -> bool` | Concept ancestry check mapped to core `concept_is_a`, including identity. |
| `Handle.instances_of(concept_id)` | Iterate each visible instance once, including derived concepts and creations in the open transaction (CORE-40). |
| `ConceptInstance.all_property_definitions()` | Resolve inherited definitions in one captured view for generated subclass support (PY-25). Keep baseline own-definition access distinct. |
| `ConceptInstance.try_get_property(name, key=Key.none())` | Return `PropertyValue | None`, using core's nonthrowing missing-slot path. Reading raw stored values does not require an attached current definition; an unknown instance or malformed key remains a named fault. |
| `ConceptInstance.get_property_or(name, default, key=Key.none())` | Return the caller's default only on absence; one try-get, no exception or schema lookup for an ordinary miss (PYC-10). |
| `ConceptInstance.reading(name)` | Frozen `PropertyReading(value, required, default_value)` from one view, matching CORE-7; missing and explicit null remain distinct. This metadata operation requires a visible definition and reports its absence by named error. |
| `ConceptInstance.read_property_contents(name, selection, known_schemas)` | One core compound envelope with selected typed scalar/entries, required/default, actual reference-target concept IDs and schema descriptors from the same result view; details below. |
| `Handle.create_instance_with_values(concept_id, name, assignments)` | Atomic staged creation with typed ordered assignments; native implementation forwards one core compound operation. |
| `ConceptInstance.define_property(spec)` / `use_property(definition_id)` | Atomic definition-plus-attachment or attachment-only provider operation; baseline convenience arguments normalize to the typed spec before one backend call. |
| `Handle.try_get_store_property(name, key=Key.none())` | Same absence semantics for store properties. |
| `ConceptInstance.remove_keyed_property(name, key)` | Remove one entry without rewriting unrelated entries; needed by object-layer keyed collection/folder removal. |
| `Handle.find(concept_id, condition) -> InstanceCursor` | Core's condition algebra, explicitly first-build under revised PYC additions and PY-37 to PY-41; store evaluates the tree. |
| `InstanceCursor.result_view() -> Handle` | Read-only run-start view for both matching IDs and returned instance reads, including a captured transaction overlay where applicable. |
| `Handle.children()` | Enumerate child handles from core's lifecycle model; no Python-maintained parallel tree. |

### Compound model operations for the object facade

Expose immutable `PropertyContents`, `SchemaGraph`, `SchemaStamp`,
`DefinitionSpec` and typed assignment values using only the standard library.
They mirror [core's compound operations](../../gyldan-core/dev-docs/DESIGN.md),
with canonical text UUIDs and this package's Value/Key forms. This repository
declares and validates the data shapes; providers perform the reads/mutations.

`PropertyContents` owns the exact read token and read-only result view, raw
selected scalar or ordered entries, required/default metadata, actual concept
IDs for present reference/default targets, and a finite schema graph needed
to prepare those classes. The graph includes ancestry, definitions and ordinary
schema metadata; cycles are identity links, and target instances' arbitrary
properties are not traversed. No schema evaluator or generated source crosses
the interface. A getter can wrap an uncached derived reference target without
another `concept_of` or schema read. This covers references inside scalar,
list, map and default values under PY-24.

`known_schemas` carries stamps for cached descriptors and their originating
views. Providers validate them against the captured view's schema revision
metadata, then omit unchanged nodes and return missing/changed descriptors
plus graph links. The caller combines only verified cached nodes with the
response. An empty cache gets a complete graph. This avoids rereading unchanged
definitions per attribute under PY-23, while first use of a new target class
gets its needed schema closure. Core-py contains no cache implementation or
definition-resolution algorithm. Its conformance suite tests the envelope;
gyldan-python owns generated-class caching and binding.

Compound create/define/attach operations use the caller's current transaction
and never commit. The provider validates a prospective complete graph in a
private staging savepoint and merges it only on success. Failure preserves
all prior staged model state and leaks no created instance/definition/ID.
An external UUID-source draw may be consumed, but its unpublished reservation
is discarded; restoring that external stream is not part of rollback. Values
and metadata are applied as ordinary model operations internally, so the
conveniences add no semantics or record kinds. Builder state remains local;
`build()` crosses the backend once regardless of the assignment count.
`define_property` similarly creates its definition and attachment in one
provider operation, avoiding intermediate invalid type/default combinations.

Conformance cases request a reference to an uncached derived concept, a default
reference and a recursive schema graph, then construct their classes from the
single envelope without any follow-up store call. A repeated read with valid
stamps returns no unchanged descriptors; a changed inherited definition
invalidates the affected stamp. Compound-helper failures are injected before
each prepared-state merge; the full transaction state and revision must equal
their pre-call values. The native adapter is additionally checked for one
provider call with both small and large assignment batches (PY-3).

### First-build condition tree and query-run view

Provide typed immutable conditions: all-of, any-of, negation, and a property
leaf. A leaf combines a selection (single value, any entry, one tagged key)
with equality, membership, range with inclusive/exclusive optional bounds, or
existence. Values and keys reuse this package's types. The backend evaluates
conditions; this package validates their shape and provides oracle semantics
for tests. Query comparison follows core's exact numeric comparison, which may
match integer 5 and real 5.0 even though those are distinct stored values and a
change between them is not a no-op. Query equality is therefore not implemented
by simply calling PropertyValue equality. Conditions test stored values, not
definition defaults. Invalid heterogeneous ranges fail by named value error,
following core. Empty all-of is true, empty any-of is false; negation complements
the complete child result. Missing slots fail positive equality, membership,
range and exists; explicit null exists. Boolean does not enter numeric
comparison; query NaN compares unequal to every operand and is outside ranges.

| Object-layer operation | Condition-tree form |
| --- | --- |
| `==`, `is_in` | Equality or membership on the selected slot(s). |
| `!=` | Negation of equality, therefore includes absence; this coordinated proposal is exposed in the query docs/tests. |
| `<`, `<=`, `>`, `>=`, `between` | Range with exclusive/inclusive optional bounds as appropriate. |
| `exists`, `missing` | Exists, or its negation. |
| `contains(value)` | Any keyed entry with equality to value. |
| `has_key(key)` | Exists on the explicitly selected key. |
| `term[key]` | Select that key for subsequent tests. |
| `&`, `|`, `~` | All-of, any-of and negation. |

Core-py owns the immutable tree values, validation and store entry point.
`gyldan.query` owns generated-class terms, overloaded operators, class/view
provenance, and cached-schema validation. PY-38 mistakes must fail when a
condition is built, with zero store reads: unknown property, wrong operand
type, ordered reference range, or cross-class/cross-view composition. Proposed
shared reasons are `unknown_property`, `invalid_query_value`,
`invalid_query_range` and `query_scope_mismatch`. The class's immutable schema
and view binding are sufficient; core-py must not require a backend lookup
to construct a tree. Core validates untrusted raw trees at execution as well,
so bypassing the object layer cannot send malformed operations into the engine.

A user-level Query is lazy and can run repeatedly. Its `__iter__` calls the
store's `find` (or `instances_of` with no condition); capture occurs then, not
when the Query or its condition was constructed. No candidate filtering occurs
in Python. `first()` starts the same kind of run and returns the first object
or `None`. The store yields each matching instance once in creation order,
including instances of derived concepts.

Outside a transaction the cursor owns a pinned run-start view. Inside a
transaction the object layer first flushes its pending object edits into that
same backend transaction without committing (PY-40), then opens the cursor.
The cursor owns the pinned base ancestry plus an immutable owned copy of the
staged logical values, definitions, removals and creations at that transaction
revision. `result_view()` reads that exact state. The run token contains the
transaction UUID/revision in addition to the base token and is session-scoped,
never a durable historical position. Creating it must not publish uncommitted
work or expose it to another session.

Later transaction mutation, commit or rollback does not change or invalidate
the run's results, preserving PY-39's run-start view. The native engine can retain/copy logical pending overlay
state; Python does not read lower storage layers or simulate the snapshot.
Returned objects bind to the cursor's read-only result view, so their property
reads agree with the predicate even if the source live handle advances.
Storage close still invalidates session operations under PY-9. Retained result
objects keep the result view alive after cursor exhaustion. `fixed()` remains
committed-state-only and is not used to capture a transaction query's own
writes. Query-run result-view operations and exact token spelling remain
provisional provider APIs; these visibility/lifetime semantics are fixed by
the user requirements.

Returned Python values own their data; there are no mapped-memory buffer leases
in this API. Capturing a transaction overlay costs work proportional to its
pending logical state in the simple first build. No constant-time snapshot or
zero-copy claim is made.

### Opening and lifecycle

PYC-11 is served by an injectable provider contract; application code receives a
provider rather than importing a concrete native class to open storage.
Proposed standard-library `Protocol` surfaces are:

- `MemoryStorageProvider.memory() -> Storage`.
- `FolderStorageProvider.create(folder, *, segment_size=None) -> Storage`.
- `FolderStorageProvider.open(folder, database_id=None, *, read_only=False) -> Storage`.
- `FolderStorageProvider.databases(folder) -> list[str]`.

These optional host-provider capabilities are distinct from the model ABCs.
Their existence does not force test-py to implement a filesystem or promote
its deferred MemoryCatalog. A native provider implements both surfaces; a
test-py fixture supplies only memory storage. Opening tests run only on an
actual folder provider; model tests have no capability-based skips.

Folder arguments accept `os.PathLike[str] | str`. No ID selects the sole
database; none or several is a named error, never an arbitrary choice.
Database IDs are stable canonical UUID text. Enumeration is deterministic,
sorted by ID. Native construction owns effects, folder discovery and races.
Create refuses existing identity and open refuses incompatible/read-only
states through the shared error vocabulary. Package and filesystem layout
belong to the native provider, not this protocol.

The memory factory and folder create operation create the initial root named
`main`. `get_handle("main")` is then a lookup. A root-name override is a
provisional factory parameter, not permission for `get_handle` to create roots;
an unknown root is an error on writable and read-only sessions alike.

Add storage lifecycle operations `close`, `reopen`, `is_closed`,
`is_read_only` and `opened`; `opened` returns `AS_FOUND`,
`BROUGHT_UP_TO_DATE` or `REBUILT`. In-memory storage reports AS_FOUND.
Closing a storage rejects future operations through its handles. Reopening
permits new handles; old handles retain the old session identity and remain
closed, preventing accidental rebinding. The coordinated memory implementation
retains a hidden owning database object while closing that session, so reopen
preserves its data without adding persistence. This differs from
`Handle.close()`, which prohibits writes to that handle but preserves reads
while storage remains open (CORE-23).

## Views, transactions and failures

The interface describes behavior; backends implement it. A live handle captures
the newest committed view once for each operation. A fixed handle captures one
view for its lifetime, rejects writes and preserves history despite later
commits. An open transaction reads its captured base plus its staged writes.
Schema reads, definitions and data fetched by one `reading` call use one view.
The object layer must use `fixed()` when several calls must agree.

Writer contention is per independently written handle/unit, as required by
SHR-60 to SHR-64 and ENG-42. The older core phrase "database's writer lock"
means the target unit's lock in this design. Another session targeting that
unit receives WriterBusy immediately; two sessions targeting independent units
may commit concurrently. A client storage session may prohibit nested active
transactions, but must not enforce a database-global writer gate. Tests cover
both same-unit refusal and independent-unit success; the Python GIL is not a
database lock.

| State/event | Required result |
| --- | --- |
| Live writable handle starts transaction | Acquire target writer permission; capture base; enter active state. |
| Begin while fixed, closed, read-only or already active | Named state error; no staged mutation. |
| Set/remove outside transaction | Named state error. |
| Successful nonempty commit | One new target change; all writes visible together; release writer permission. |
| Successful empty commit | Existing target change number, no new visible change. |
| Rollback | No visible change; discard staged work; release writer permission. |
| Definite commit rejection/abort | No visible change; return the documented named error and terminal transaction state. |
| CommitOutcomeUnknown | Preserve the uncertainty; refuse further storage writes until reopen. Never describe rollback as undoing the attempt. |
| Child creation, handle close, merge | Require no active caller transaction; backend runs one atomic administrative transaction. Nested use is a named state error. |
| Repeated handle close | Idempotent no-op; valid reads remain available while storage is open. |
| Merge | Backend captures source and target views, validates selection and publishes atomically to the parent; Python does not synthesize multiple commits. A closed child may be a readable source; the parent must be writable. |

Convenience context managers in the object layer must distinguish a failure
before commit from an uncertain commit. Core-py supplies error/state contracts,
not an automatic catch-all rollback wrapper. The native implementation owns
fork handling; after fork the inherited native storage is closed in the child
and calls raise the same ClosedStorage error class. The reference does not
promise cross-process sharing.

## Errors

Use one exception vocabulary for both consumers. Proposed roots are
`GyldanError`, `KeyError`, `ValueError`, `StateError`, plus named subclasses
such as `WriterBusy`, `CommitOutcomeUnknown`, `ClosedStorage`, `ClosedHandle`
and `ReadOnly`. Model KeyError/ValueError also subclass their Python built-ins;
implementation modules qualify built-ins to avoid accidental shadowing.

Every exception has an immutable named `reason` and owned diagnostic text.
State/caller faults use core's reason meaning. File/open errors translated by
the native adapter have named reasons in this package too: no database,
ambiguous database, incompatible format, refused/damaged database and I/O
failure are distinct. Preserve useful OS diagnostic data as optional fields,
without exposing a native pointer, arbitrary exception object or an exception
class imported from the backend. Core/base own native error meanings; this
repository owns their public Python counterparts and mapping table.

Absence returned by `try_get` is ordinary control flow. A stored slot remains
readable even after its definition is detached; a missing slot returns absence.
Writes and metadata-reading require a current definition. A wrong type, absent
instance, invalid key, closed storage, stale native session or corrupt database
must not be converted into the caller's default. Tests assert exception class
and reason, never the incidental human-readable message. Final subclass and
reason spelling is a provider handshake shared with core and gyldan-python.

## Conformance suite and acceptance

The suite ships reusable pytest test classes and a stdlib-described fixture
contract. A consumer selects its implementation in one place by supplying
`storage_factory`, deterministic ID source where supported, and cleanup.
Fixtures expose only public model APIs; they do not reveal the store's maps,
files or indexes. The same semantic tests run unmodified on test-py, native
memory and native shared-file databases. Folder opening and native process
tests form a separate suite with explicit provider fixtures.

The independent oracle is a small list/dictionary event model within the
tests, not a fourth production store and not imported from test-py. It records
typed keys, values, creation order, parent relationships, visible cutoffs and
committed/staged events. Seeded operations cover create, property changes,
absence/null, transactions, no-ops, rollback, historical reads, both child
modes, selected merges and query conditions. Compare after every step,
including observed version, typed values and error class/reason. Keep the
seed and compact operation trace on failure and permit exact replay. The
long-run size is configurable for local/CI use; no unmeasured runtime promise
is attached to a numeric operation count.

Deterministic UUID injection belongs to the test implementation or test
factory. Where native APIs cannot inject IDs, record created IDs under logical
trace labels and compare graph structure through that bijection; never alter
production UUID rules merely to make a differential test easy. Enumerations
use core's defined order, or compare sets if the contract promises only
uniqueness. Do not accidentally impose dict/set iteration order as an API.

| Requirement | Design coverage | Acceptance evidence required |
| --- | --- | --- |
| PYC-1 | Responsibility, package structure | Install/import runtime in a clean Python environment without compiler, native packages or pytest; inspect import graph. |
| PYC-2 | Abstract interfaces only | Package/source review finds no store, persistence or backend imports. |
| PYC-3 | Operation mapping, compound operations, views, keys, text, conditions and errors | Shared core vectors; same-view reference/schema envelope and atomic compound mutation tests; same Python suite against reference and both native backends. |
| PYC-4 | IDs and built-ins | Alias/underlying-UUID references and PropertyKeys compare/hash identically before native calls; literal text remains literal; invalid-ID rejection and no object-address identity. |
| PYC-5 | Typed PropertyValue | Equality/hash tests distinguish integer, real, bigint, boolean, null, missing and null reference; canonical NaN equals itself and value zero signs remain distinct. |
| PYC-6 | Integer conversion and named ambiguity | Huge positive/negative integer round trips and key tests; explicit NUMBER overflow interpretation signed off by both consumers. |
| PYC-7 | Reusable conformance fixture | Each consumer binds the suite once; no backend-specific branches inside model tests. |
| PYC-8 | Independent random oracle | Seeded long run, check after every operation, reproducible failure trace and differential replay. |
| PYC-9 | Shared error module | Same exception class/reason on both consumers for every negative case; native errors do not escape as bare RuntimeError. |
| PYC-10 | try-get, caller default, reading | Absence does not raise on either side; explicit null returned unchanged; other faults still raise; counting fixture sees one primitive read. |
| PYC-11 | Provider protocols and lifecycle | Native folder create/open/select tests cover none/one/several databases, named refusal, read-only and open result; application test accepts an injected provider. |
| PYC-12 | Test packaging | All test entry points run with pytest; runtime root does not import it. |
| PYC-13 | Package ownership | Wheel/import check verifies sole import root `gyldan_core`, installed alone and alongside the other two packages. |

Additional seam tests establish atomic `fixed()`, single-view reading of schema
plus value, fixed historical cursors during concurrent commits, builder failure
atomicity, closed-handle reads, storage session invalidation, per-unit writers,
empty commits and uncertainty refusal until reopen. Real-process/fork/crash
injection belongs to gyldan-python/shared tests; core-py supplies the public
assertions and cannot claim those pass by testing a mock alone.

The revised contract adds these explicit acceptance cases:

- **Unicode:** valid BMP/supplementary text and embedded NUL round-trip in
  values, keys, property/concept names and root names. High/low surrogates and
  a Python surrogate-pair string raise the same `invalid_text` error before
  mutation on both consumers. Canonically equivalent but differently encoded
  Unicode scalar sequences remain distinct; no implicit normalization occurs.
- **Identity normalization:** construct references and PropertyKeys using each
  built-in alias and its UUID before a backend exists; equality, hashes and
  set/dict lookup agree. The same characters used as STRING or text-key data
  are not remapped. Shared fixture drift against core is a failing check.
- **History/root agreement:** `main` exists immediately after create; unknown
  root lookup has no side effect. Parent and child touch one instance at the
  same numeric counter and still produce distinct HistoryPositions; reopen
  each entry's recorded view and verify the correct value. Enumeration follows
  ancestor-first/unit-local order rather than a sort by bare counters.
- **Batch entries:** mixed key kinds and missing/deleted/null entries yield
  one ordered batch, exclude the no-key slot, and require one store operation.
- **Conditions:** exercise each lowering row, nested boolean combinations,
  empty all/any, exact bigint/real boundaries, NaN, boolean distinction,
  missing/default/null and reference-range rejection. Run the same trees on
  test-py, native memory and native shared storage. No-condition enumeration
  matches the unfiltered candidate set in creation order.
- **Run-start state:** construct a Query, commit an intervening change, then
  iterate and see that change; a second run may see a newer version. Once a
  run starts, later publication cannot change its predicate results or the
  attributes of yielded objects. A `first()` run agrees with the first item
  of the same captured enumeration, or returns `None`.
- **Own transaction edits:** at the object-layer seam, pending object edits
  are flushed before find without a commit and affect that run. Create/remove
  a staged entry after run start, then commit or roll back: the existing run
  and its retained result objects keep their initial copied state. Another
  session sees none of the uncommitted overlay. Closing the source storage
  causes the named closed-session error even with a retained cursor.
- **Eager query failures:** gyldan-python owns construction tests for every
  PY-38 mistake with a backend spy asserting zero reads. Core-py supplies the
  shared types/reasons, raw-tree validation tests and provider run tests.
  Class/view provenance never becomes a private native-only API.

These query seam checks trace to revised PYC additions and PY-27, PY-37,
PY-38, PY-39, PY-40 and PY-41; the user-facing Query/PropertyTerm classes stay
in gyldan-python. Core-py does not claim ownership of generated-class syntax.

No native performance promise originates here. Scalar validation is constant
work apart from input length; bigint work grows with integer size. Key and
definition collection cost is proportional to results plus backend lookup
cost. Query execution may scan; indexes remain deferred. Count API calls for
absence paths and object-layer integration rather than asserting fragile
wall-clock thresholds.

## Design rationale

A multi-call read can combine values that never coexisted if each call captures
its own publication. An explicit one-call fixed-view capture preserves a
complete state; retaining a live handle object alone does not provide that
guarantee.

PYC-10 requires explicit absence results, and CORE-7 requires value and
definition metadata from one view. Shared exception classes preserve one
caller contract across backends. Schema caching and translator registration
remain gyldan-python responsibilities under PY-7 and PY-23; this interface
provides the stable metadata and typed results they consume.

Rollback after a commit exception cannot prove committed work did not happen
when the outcome is unknown. Expose uncertainty as a distinct terminal attempt
result and refuse writes until reopen. No retry or transaction-resolution
protocol beyond current core requirements is added.

Python semantic conformance does not establish cross-process publication,
native lifetime safety or platform behavior. Those require the integration
checks owned by the native repositories. Further cross-component reasoning is
in the workspace [design rationale](../../dev-docs/DESIGN_RATIONALE.md).

## Implementation sequence and closure

1. Agree the Python/core mapping for built-in IDs, scalar/key equality, error
   reasons and historical view tokens. Record accepted signatures in this
   design and the workspace dependency contract before consumers freeze them.
2. Implement/package pure values, keys, conditions and errors; test validation,
   equality/hash and absence/null cases independently of any backend.
3. Implement model ABCs and complete docstrings. Add the required capability
   surfaces above, then let test-py and gyldan-python each instantiate every
   model abstraction through their adapter; abstract-method coverage catches
   missing operations early.
4. Package pytest conformance and the independent oracle. Bind test-py first;
   this closes Python-only semantic checks without a native build.
5. Bind native memory and shared storage to the unchanged suite. Validate
   opening/lifecycle and fault paths through their separate provider fixtures.
6. Run the object-layer suite from gyldan-python on both reference and native
   backends, demonstrating the added surface actually serves YIDL wrappers,
   inheritance, queries and folders.

Completion requires every PYC row above to have evidence, all public model
methods to have a documented core meaning, and no test expectation to depend
on one backend's internal storage. This repository alone can finish values,
packaging and suite authoring; it cannot claim whole conformance until the
consumers execute that suite.

Pending agreements have explicit owners:

| Agreement | Owner and consumers | Closure check |
| --- | --- | --- |
| Exact built-in UUID fixture and canonical NaN bits | core owns native constants; core-py and python mirror | Before-backend identity/hash vectors, strict text cases and float bit vectors pass on reference/native. |
| Arbitrary integer versus explicitly NUMBER-tagged input | core-py with core and python | Wide-integer fixture shows accepted/rejected cases and no narrowing. |
| ReadVersion, HistoryPosition and query result-view API spelling | core/engine; core-py, test-py and python consume | Historical event views reopen unambiguously; query results survive later own-transaction writes/end while remaining private to their session. |
| Error classes, named reasons and definite versus unknown commit outcomes | core-py owns Python names; core/base supply meaning | Native translation table and reference negative cases match exactly. |
| Required additions, builder atomicity and definition ownership | core-py provides; test-py/python consume | Both consumers bind all ABCs and object-layer tests pass unchanged. |
| Provider/lifecycle spelling | core-py with test-py/python | Memory reopen retains data but invalidates old handles; no-file model suite plus separate real-folder opening suite. |

Migrations, a Python in-memory folder catalogue, indexes, UUID-object public
IDs, zero-copy buffers and compatibility aliases are outside the first build
unless separately authorized. The deferred catalogue is not a blocker to the
native provider satisfying PYC-11. The required snapshot/query/inheritance
capabilities above are included because existing CORE/PY requirements need
them, not because every C++ method must automatically become Python API.
