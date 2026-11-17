# Python contract implementation

The first implementation supplies installable Python 3.12+ values, errors,
ABCs, immutable conditions and query descriptors, plus reusable pytest cases.
It has no runtime dependency outside the standard library. The C++ Core and
Query repositories are semantic references, not Python imports.

Existing class names, value field order, built-in UUIDs and operation spellings
are preserved. `PropertyKey` validates canonical UUID text, text and tagged
keys. `PropertyValue` validates concrete scalar payloads immediately. Its
equality/hash preserve float bits and numeric alternatives; providers implement
separate exact numeric query comparisons. Python integers are never narrowed
before checking the explicitly selected type.

## Query contract selected for this implementation

The shared implementation is `gyldan_core.query`. Construct a leaf with
`Condition.leaf(name, Look.entry(key), Test.equals(value))`, or use the
original `Condition.leaf(Look(name, kind, key), Test(...))` form.
Look kinds are `SINGLE`, `ENTRY` and `ANY_ENTRY`; entry selectors require an
actual key. Tests are `EXISTS`, `EQUAL`, `IN` and `RANGE`. Equality/membership
carry an immutable `values` tuple; ranges carry optional `Bound(value,
inclusive)` lower/upper bounds. Empty `all_of()` is true; empty `any_of()` is
false. `&`, `|` and `~` construct immutable trees without a database read.
Malformed shapes and cross-family range bounds are refused at construction.
Evaluation belongs to the provider.

`Handle.instances_of(id)` and `find(id, condition)` return `QueryCursor`.
Iteration supplies `ConceptInstance` objects bound to the original handle.
`cursor.metadata(instance)` supplies `QueryMetadata`: instance/actual-concept
identities, a `QueryView` (committed `Version`, optional transaction UUID and
revision), separate class-schema `Version`, finite descriptor graph and an
explicit `class_available` flag. `ConceptDescriptor` owns its name, optional
Python name, parent identities, resolved property descriptors and schema stamp.
Property metadata includes shape/type/target fields as immutable typed pairs.
Recursive target schemas link by identity. Descriptor graphs are read-only.

PYC-43 now supplies the object-facing reading, snapshot, membership and
state APIs. See [the concrete addendum](OBJECT_LAYER_API.md); it closes the
scalar-reference and live-cache read gaps while leaving the folder provider
and native implementation work separate.

## Conformance scope

Both packages passed installed-wheel tests through GCI; see the
[platform results](../../gyldan-test-py/dev-docs/VALIDATION.md). Core Py's
standalone GCI adapter also passed on WSL in both configurations.

Providers expose a pytest `storage_factory` callable fixture and subclass
`gyldan_core.conformance.cases.ModelCases` in a collected test class.
The shared suite tests bootstrap, definitions/defaults, builders, tagged keys,
transactions, history, versions, children, merges and query metadata. Seeded
seven-layer traces compare each read with an independent slot model for both
COW-over-overlay and overlay-over-COW trees. Native filesystem, durability and
rebuild evidence requires native providers and is not established by Test Py.

The requirements' open decisions remain open. Exact-concept lookup is the
existing baseline for `get_concept_instance`. Cross-layer `previous` and
property-history ordering are not silently frozen by these tests. The reference
reports `NotAllowed(reason="unsettled_cross_layer_history")` when such an
operation requires that decision; same-layer history is implemented.
This is an explicit first-version limitation, not completed acceptance for
PYC-26/PYC-28. An ancestor-qualified last-change coordinate is available, but
the relative ordering of local versus subsequently changed ancestor events
remains subject to that same decision.

The remaining deferred calls and PYC-32's long randomized query extension stay
deferred. No catalogue or provider discovery is added to the runtime package.
