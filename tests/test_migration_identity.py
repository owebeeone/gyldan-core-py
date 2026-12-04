from dataclasses import replace
from hashlib import sha256

import pytest
from gyldan_core import (
    LayerChange,
    HandleEnum,
    MigrationOutcome,
    MigrationReadEvidence,
    NotAcceptable,
    PropertyDescriptor,
    PropertyType,
    PropertyValue,
    QueryKey,
    Version,
)
from gyldan_core.migrations import (
    assessment_digest,
    canonical_json,
    encode_definition,
    encode_key,
    encode_topology,
    encode_value,
    parse_canonical_json,
    read_digest,
    read_set_digest,
    scan_digest,
)


def uid(number):
    return f"00000000-0000-4000-8000-{number:012}"


def test_canonical_text_and_typed_scalar_identity():
    value = PropertyValue(
        'a/b"' + chr(92) + chr(10) + chr(1) + chr(233), PropertyType.STRING
    )
    encoded = canonical_json(encode_value(value))
    assert encoded.hex() == "5b2274657874222c22612f625c225c5c5c6e5c7530303031c3a9225d"
    assert sha256(encoded).hexdigest() == (
        "f99b73ed8530539c4ff94207ff653aea874c0e774c901aae98da013ea059a2f8"
    )
    assert [encode_key(key) for key in [None, True, 1, 1.0, "1", -0.0]] == [
        ["none"],
        ["boolean", True],
        ["integer", "1"],
        ["float", "3ff0000000000000"],
        ["text", "1"],
        ["float", "0000000000000000"],
    ]
    assert encode_key(-0.0) == encode_key(0.0)
    assert encode_value(PropertyValue(-0.0, PropertyType.NUMBER)) == [
        "real",
        "8000000000000000",
    ]
    assert encode_value(PropertyValue(None, PropertyType.NULL)) == ["null"]
    assert encode_value(PropertyValue(b"", PropertyType.BYTES)) == ["bytes", ""]
    assert canonical_json(encode_value(PropertyValue(b"\x00\xff", PropertyType.BYTES))) == (
        b'["bytes","00ff"]'
    )
    assert encode_value(PropertyValue(None, PropertyType.CONCEPT_INSTANCE)) == [
        "reference",
        None,
    ]
    assert encode_value(None) is None
    assert encode_value(PropertyValue(10**5000, PropertyType.BIGINT)) == [
        "bigint",
        "1" + "0" * 5000,
    ]


@pytest.mark.parametrize(
    "data",
    [
        b'{"a":null,"a":null}',
        b'{"a":1}',
        rb'{"a":"\ud800"}',
        rb'{"a":"\/"}',
        b'{"a":null}\n',
        b"\xef\xbb\xbfnull",
    ],
)
def test_reject_noncanonical_json(data):
    with pytest.raises(NotAcceptable, match="metadata|canonical"):
        parse_canonical_json(data)


def test_nested_read_scan_and_assessment_goldens():
    v1 = Version.compose(LayerChange(uid(1), 1))
    v2 = Version.compose(LayerChange(uid(2), 0), [(HandleEnum.OVERLAY, v1)])
    missing = read_digest("slot", [None, None, None])
    assert (
        missing.hex()
        == "9cb6fbfec07844dfc384b6388f4e9209ac87f46114f0920b73e7629d0ca2a889"
    )
    parts = PropertyDescriptor(
        uid(5),
        "parts",
        PropertyType.STRING,
        False,
        None,
        (("shape", PropertyValue("map", PropertyType.STRING)),),
    )
    entries = [[encode_key(key), ["layer", uid(1)]] for key in ("a", "b")]
    keys = read_digest("keys", [encode_definition(parts), entries])
    assert (
        keys.hex() == "894999a70b90dbf7d07df17b66a8dbcc4cb16be143648e8588a4a21862830f66"
    )
    ordered_entries = [
        [encode_key("b"), ["layer", uid(1)], ["durable", uid(1), "8"]],
        [encode_key("a"), ["step", uid(4)], ["provisional", "0" * 64, "1"]],
    ]
    assert read_digest("ordered_keys", [encode_definition(parts), ordered_entries]).hex() == (
        "c56114b3bc51be73a2dea270802dfea80f5fd907702d7d68efe152c7a314e32e"
    )
    assert read_digest("ordered_keys", [encode_definition(parts), []]).hex() == (
        "a8ee6f0dc5d59de15898e5d98ab5f9104c615ba7ea7952302cea9d7c85944cbe"
    )
    first = MigrationReadEvidence(
        uid(1),
        v1,
        uid(3),
        None,
        "missing",
        QueryKey(None),
        "slot",
        uid(4),
        "source",
        missing,
    )
    second = replace(
        first,
        handle=uid(2),
        version=v2,
        definition=uid(5),
        property="parts",
        kind="keys",
        digest=keys,
    )
    combined = read_set_digest((second, first, second))
    assert (
        combined.hex()
        == "65188fb23c128e4b35b2d19166fb98d0db9bc0ffc22673213ea96415b9a17151"
    )
    assert combined == read_set_digest((first, second))
    graph_digests = bytes.fromhex("e" * 64), bytes.fromhex("f" * 64)

    def counts(*included):
        return tuple(
            (outcome, int(outcome in included)) for outcome in MigrationOutcome
        )

    unchanged = MigrationOutcome.PASSES_UNCHANGED
    repair = MigrationOutcome.REPAIR_REQUIRED
    first_scan = scan_digest(
        uid(1), v1, *graph_digests, read_set_digest((first,)), counts(unchanged), 0
    )
    second_scan = scan_digest(
        uid(2), v2, *graph_digests, read_set_digest((second,)), counts(repair), 0
    )
    assert (
        first_scan.hex()
        == "8fc2ad3f28335b8d47a80d7898a272a80e238fbaf8bc3d13206eb0d94e839ea4"
    )
    assert (
        second_scan.hex()
        == "3ec4c1d0fd0f3c60fb2d8a8a2c7e5417e0b23fe57da147ee670c267cd9607199"
    )
    assessment = assessment_digest(
        bytes.fromhex("a" * 64),
        bytes.fromhex("b" * 64),
        None,
        combined,
        ((uid(2), second_scan), (uid(1), first_scan)),
        counts(unchanged, repair),
        0,
        True,
        True,
    )
    assert (
        assessment.hex()
        == "1d9bfb18ae302d33e84e4ebf3948534620c74cd2ebf941a2d9f190a6caf3b2cd"
    )


def test_topology_pins_a_live_handle_once_and_keeps_every_frozen_occurrence():
    old = Version.compose(LayerChange(uid(1), 2))
    live = Version.compose(LayerChange(uid(1), 5))
    cow = Version.compose(LayerChange(uid(2), 1), [(HandleEnum.COW, old)])
    joined = Version.compose(LayerChange(uid(3), 0), [(HandleEnum.OVERLAY, live), (HandleEnum.COW, cow)])
    pins = [(uid(3), False, joined), (uid(1), False, live)]
    domain, rows = encode_topology(pins)
    assert domain == "gyldan.migration.topology.v2"
    assert [row["handle"] for row in rows] == [uid(1), uid(3)]
    assert Version.from_text(rows[1]["version"]) == joined
    with pytest.raises(NotAcceptable, match="Duplicate"):
        encode_topology([*pins, (uid(1), False, old)])
    with pytest.raises(NotAcceptable, match="Invalid topology pin"):
        encode_topology([(uid(2), False, live)])


def test_callback_guard_survives_synchronous_context_switch_and_expires():
    from contextvars import Context, copy_context

    from gyldan_core import NotAllowed
    from gyldan_core.migrations import migration_callback, reject_migration_reentry

    with migration_callback():
        copied = copy_context()
        with pytest.raises(NotAllowed, match="migration_transaction_control"):
            Context().run(reject_migration_reentry)
        with (
            migration_callback(),
            pytest.raises(NotAllowed, match="migration_transaction_control"),
        ):
            copied.run(reject_migration_reentry)

    copied.run(reject_migration_reentry)
