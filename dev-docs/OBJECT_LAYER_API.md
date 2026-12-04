# Public object-layer API

Implemented 17 November 2026 under PYC-43/PYC-44. This promotes the object-layer
calls previously listed as deferred. The ABCs in `gyldan_core.interfaces` are
the exact executable signatures; all runtime types remain standard-library only.

| Provider | Added call | Meaning |
| --- | --- | --- |
| Storage, handle | `database_identity()` | Opaque runtime identity, shared by sessions over one owner; distinct owners remain distinct even with equal persisted UUIDs. Holding the token does not retain an owner. |
| Storage | `close()`, `is_closed()` | Idempotent session close, rollback of active work, invalidation of old facades. No public reopen/folder provider is implied. |
| Handle | `in_transaction()`, `is_fixed()`, `is_closed()` | Public state inspection without concrete-provider field access. |
| Handle | `concept_is_a(concept_id, ancestor_id)` | Identity or inherited concept membership in one captured view. |
| Instance | `get_own_property_definitions()` | Own definitions, separately from the existing inherited-definition call. |
| Instance | `get_property_keys(name)` | Ordered tuple of tagged Query keys for present keyed entries; excludes the single slot. |
| Instance | `remove_keyed_property(name, key)` | Transactional removal of one entry; no-key is refused. The existing scalar removal remains unchanged. |
| Instance | `move_map_entry_to_end(name, key, value)` | Atomic validated value and placement upsert for a present map key. |
| Handle | `snapshot(committed=False)` | Read-only capture, including pending state when requested; later edits/rollback cannot change it. `committed=True` captures the transaction's committed base. |
| Handle | `describe_instance(id)` | Bound identity, actual concept and owning recursive class/schema graph, following PYC-42 metadata rules. |
| Handle | `schema(concept_id)` | Committed class-schema graph; inside a transaction this uses its starting schema. Pending concept classes are unavailable. |
| Handle | `reading(id, name, key=None, *, cached=None, entries=False, entry_order="canonical", committed=False)` | One captured value/default/definition/view read with optional entries and reference metadata. `entry_order="insertion"` selects a map's effective order for an unkeyed request with `entries=True`. |

`PropertyReading.value is None` means raw absence. Present null and null
reference remain typed `PropertyValue` instances. Its definition supplies the
required flag and optional default from that same view. Ordinary low-level
`get_property` keeps PYC-14's required/default behavior; object attributes apply
PY-82 over the combined result.

Readings carry the runtime database identity, instance/selector, full `QueryView`
including transaction attempt/revision, owner metadata, optional scalar-reference
metadata and optional entry/reference tuples. The class-schema graph uses the
starting committed schema while matching values may include pending changes.
No arbitrary target data is fetched. A pending target class is explicitly
unavailable, rather than substituted from another view.

Passing a previous `PropertyReading` lets the provider validate freshness and
return it unchanged when the view, selector, entry order and runtime identity match. That
path reads no stored value. A changed-view miss returns fresh data and its view
in the same public call: callers do not first call `get_version()`. Thus a scalar
getter uses one public read at most, including a cold reference, and unchanged
cache checks do not refetch scalar values. Session/process checks still run.

The snapshot's `Version` names the committed base; pending identity is carried
by `QueryView`, not invented as a historical change number. Existing historical
`at` behavior and the unresolved cross-layer history ordering are unchanged.

## Live migration objects

`describe_instance(id)` describes the active class schema without starting
a migration transaction. `QueryMetadata.migration_aware` identifies instances
of an actual concept with a visible applicable migration, including an
inherited transition. Affected metadata carries the effective class schema at
its captured identity. Ordinary pending schema edits use the starting
committed class rules above.

A migration-aware value read can enlist or reuse the endpoint's transaction.
`transaction_info()` exposes its authority, and `ensure_migrated(id)`
materializes in the existing caller transaction. A committed-only read can
evaluate in its own capture. Python uses this metadata to rebind existing live
objects and retained compatible collections when their effective definitions
change.

## Property validators

`define_property` accepts an optional keyword-only `validator` rule. The
builder is available through `gyldan_core.validation` when Gyldan Validator
is installed. The provider stores the rule's JSON on the resulting property
definition. Passing `None` leaves the definition without an application
validator. Providers check the declared type and default at installation and
apply the rule to subsequent writes. Explicit field references in rules are
refused as `unsupported_validator` in this first integration.

```python
from gyldan_core import PropertyType
from gyldan_core.validation import value

measurement.define_property(
    "score", PropertyType.NUMBER, required=False, validator=value >= 0
)
```

## Shared Python Query module

`gyldan_core.query` owns the one low-level AST. Root Core Py exports and the old
`conditions` import path re-export those exact classes. `gyldan.query` is only
the generated-class fluent facade; Test Py evaluates the shared AST directly.
No independent planner or second tuple tree is introduced.

The construction forms mirror C++ Query:

```python
from gyldan_core import PropertyType, PropertyValue
from gyldan_core.query import Condition, Look, QueryKey, Test

condition = Condition.leaf(
    "ratings", Look.entry(QueryKey(True)),
    Test.equals(PropertyValue(5, PropertyType.NUMBER)),
)
```

The same types support single-value/any-entry/entry looks, equals/one-of/range/
exists/substring tests, owning bounds, all-of/any-of/negation, and inspection through
`property`, `parts`, `look` and `test`. Enum values use the C++ operation names.
The original Python `leaf(Look(property), test)` spelling still builds the same
class; it is not a conversion through another AST. NaN literals, empty leaf
properties and no-key entry looks are rejected before execution, including in
discardable branches. Stored NaNs remain valid data and never match numeric
equality/membership/ranges.

`QueryKey` keeps none, boolean, arbitrary integer, real and text kinds separate;
its order is CORE-54 order. Position and integer are one kind. Real negative
zero normalizes to zero and NaN keys are refused. Query does not impose one
key kind on an entire map. The object layer uses `KeyMap` so Python's built-in
numeric key equality cannot discard entries. No key-kind schema field is added.

Native bindings still need to implement these expanded ABCs. Pure-reference
qualification does not establish native I/O, GIL, durability or rebuild behavior.
