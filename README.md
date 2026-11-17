# gyldan-core-py

Pure Python 3.12+ model interfaces, immutable values, named errors and reusable
provider conformance tests. Runtime dependencies: the standard library only.
This package contains no database implementation.

```python
from gyldan_core import PropertyType, PropertyValue

value = PropertyValue(2 ** 300, PropertyType.BIGINT)
```

`PropertyValue` equality preserves the type, numeric alternative and float bits.
Numeric query equality is deliberately different. `PropertyKey` distinguishes
boolean, integer, float and text keys; NaN keys are refused.

Providers implement the ABCs in `gyldan_core.interfaces`. To run the reusable
pytest cases, subclass `gyldan_core.conformance.cases.ModelCases` in a test class
and supply a `storage_factory` fixture returning a callable that creates a store.
Importing `gyldan_core` does not import pytest or a provider.

See [implementation notes](dev-docs/IMPLEMENTATION.md) for the delivered API,
validation and unresolved contract boundaries.

The shared Query vocabulary is in `gyldan_core.query`. See the
[object-layer API](dev-docs/OBJECT_LAYER_API.md) for combined readings, tagged
keys, snapshots, runtime membership and provider obligations.
