import struct
from uuid import UUID

import pytest
from gyldan_core import (
    CommitOutcomeUnknown,
    DatabaseRefused,
    LayerChange,
    NotAcceptable,
    NotAllowed,
    NotThere,
    PropertyKey,
    StagingIOError,
    TransactionOutcome,
    TransactionStatus,
    Version,
    WriterBusy,
)
from gyldan_core import (
    PropertyType as T,
)
from gyldan_core import (
    PropertyValue as V,
)

ID = str(UUID(int=1))


def test_values_have_typed_content_identity():
    values = (
        V(1, T.NUMBER),
        V(1.0, T.NUMBER),
        V(1, T.BIGINT),
        V(True, T.BOOLEAN),
        V(None, T.NULL),
        V(None, T.CONCEPT_INSTANCE),
        V(0.0, T.NUMBER),
        V(-0.0, T.NUMBER),
        V(b"", T.BYTES),
        V("", T.STRING),
        V(b"\x00\xff", T.BYTES),
    )
    assert len(set(values)) == len(values)
    nan = struct.unpack(">d", bytes.fromhex("7ff8000000000001"))[0]
    other = struct.unpack(">d", bytes.fromhex("7ff8000000000002"))[0]
    assert V(nan, T.NUMBER) == V(nan, T.NUMBER)
    assert V(nan, T.NUMBER) != V(other, T.NUMBER)
    assert hash(V(nan, T.NUMBER)) == hash(V(nan, T.NUMBER))
    assert V(b"\x00\xff", T.BYTES) == V(bytes((0, 255)), T.BYTES)
    assert hash(V(b"\x00\xff", T.BYTES)) == hash(V(bytes((0, 255)), T.BYTES))


@pytest.mark.parametrize(
    "value,kind",
    [
        (True, T.NUMBER),
        (1 << 63, T.NUMBER),
        (1, T.BOOLEAN),
        ([], T.STRING),
        (b"", T.STRING),
        ("", T.BYTES),
        (bytearray(b"bytes"), T.BYTES),
        (memoryview(b"bytes"), T.BYTES),
        ({}, T.UNKNOWN),
        (1, T.NULL),
        (False, T.BIGINT),
        ("bad", T.CONCEPT_INSTANCE),
    ],
)
def test_invalid_values(value, kind):
    with pytest.raises(NotAcceptable):
        V(value, kind)


def test_key_identity():
    assert len({PropertyKey(ID, "a", x) for x in (True, 1, 1.0, "1", None)}) == 5
    assert PropertyKey(ID, "a", -0.0) == PropertyKey(ID, "a", 0.0)
    for key in (float("nan"), (), b"bytes"):
        with pytest.raises(NotAcceptable):
            PropertyKey(ID, "a", key)
    with pytest.raises(NotAcceptable):
        PropertyKey(ID, "\ud800", None)


@pytest.mark.parametrize(
    "error,base",
    [
        (NotThere, KeyError),
        (NotAcceptable, ValueError),
        (NotAllowed, RuntimeError),
        (WriterBusy, RuntimeError),
        (DatabaseRefused, RuntimeError),
    ],
)
def test_error_catch_contract(error, base):
    if error is WriterBusy:
        instance = error("named_reason", ID)
        assert instance.unit == ID
    else:
        instance = error("named_reason")
    assert isinstance(instance, base)
    assert instance.reason == "named_reason"


def test_outcomes_versions_and_unknown_error():
    pair = LayerChange(ID, 3)
    assert Version.compose(pair) == Version.compose(LayerChange(ID, 3))
    assert hash(Version.compose(pair)) == hash(Version.compose(pair))
    error = CommitOutcomeUnknown("uncertain", ID, str(UUID(int=2)))
    assert isinstance(error, OSError)
    assert error.handle_uuid == ID
    assert error.transaction_uuid == str(UUID(int=2))
    with pytest.raises(NotAcceptable):
        TransactionOutcome(TransactionStatus.UNKNOWN, 3)


@pytest.mark.parametrize(
    "cause", [OSError(28, "append failed", "journal"), OSError("append failed")]
)
def test_staging_failure_preserves_io_cause_and_distinguishes_proven_noncommit(cause):
    error = StagingIOError(cause, ID, str(UUID(int=2)))
    assert isinstance(error, OSError) and not isinstance(error, CommitOutcomeUnknown)
    assert error.phase == "staging" and error.known_noncommit
    assert error.reason == "staging_io_failure"
    assert error.handle_uuid == ID and error.transaction_uuid == str(UUID(int=2))
    assert error.cause is cause and error.__cause__ is cause
    assert (error.errno, error.strerror, error.filename) == (
        cause.errno,
        cause.strerror,
        cause.filename,
    )


def test_staging_failure_requires_an_io_cause():
    with pytest.raises(TypeError):
        StagingIOError(ValueError("validation"), ID, str(UUID(int=2)))
