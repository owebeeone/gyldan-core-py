"""Provider ABCs. No storage implementation or backend discovery lives here."""

from abc import ABC, abstractmethod
from collections.abc import Iterator, Mapping
from dataclasses import dataclass

from .conditions import Condition
from .values import (
    AllKeysEnum,
    HandleEnum,
    Key,
    LayerChange,
    PropertyKey,
    PropertyType,
    PropertyValue,
    TransactionOutcome,
    Version,
)


@dataclass(frozen=True)
class QueryView:
    version: Version
    transaction_uuid: str | None = None
    revision: int = 0


@dataclass(frozen=True)
class PropertyDescriptor:
    identity: str
    name: str
    property_type: PropertyType
    required: bool
    default: PropertyValue | None
    metadata: tuple[tuple[str, PropertyValue], ...] = ()


@dataclass(frozen=True)
class ConceptDescriptor:
    identity: str
    name: str
    parents: tuple[str, ...]
    properties: tuple[PropertyDescriptor, ...]
    schema_view: Version
    python_name: str | None = None


@dataclass(frozen=True)
class QueryMetadata:
    instance_id: str
    concept_id: str
    query_view: QueryView
    class_schema_view: Version
    descriptors: Mapping[str, ConceptDescriptor]
    class_available: bool


class ConceptBuilder(ABC):
    @abstractmethod
    def get_concept_name(self) -> str: ...
    @abstractmethod
    def set_property(self, property_name: str, value: PropertyValue) -> None: ...
    @abstractmethod
    def set_keyed_property(
        self, property_name: str, property_instance_id: Key, value: PropertyValue
    ) -> None: ...
    @abstractmethod
    def build(self) -> str: ...


class ConceptInstance(ABC):
    @abstractmethod
    def get_handle(self) -> "Handle": ...
    @abstractmethod
    def get_instance_id(self) -> str: ...
    @abstractmethod
    def get_concept_id(self) -> str: ...
    @abstractmethod
    def get_concept_name(self) -> str: ...
    @abstractmethod
    def get_property_definitions(self) -> dict[str, "ConceptInstance"]: ...
    @abstractmethod
    def get_property_definition(self, property_name: str) -> "ConceptInstance": ...
    @abstractmethod
    def define_property(
        self,
        name: str,
        property_type: PropertyType,
        required: bool,
        default: PropertyValue | None = None,
    ) -> str: ...
    @abstractmethod
    def use_property(self, property_id: str) -> None: ...
    @abstractmethod
    def create_instance(self) -> str: ...
    @abstractmethod
    def get_concept_builder(self, concept_name: str) -> ConceptBuilder: ...
    @abstractmethod
    def get_property(self, property_name: str) -> PropertyValue: ...
    @abstractmethod
    def get_keyed_property(
        self, property_name: str, property_instance_id: Key
    ) -> PropertyValue: ...
    @abstractmethod
    def set_property(self, property_name: str, value: PropertyValue) -> None: ...
    @abstractmethod
    def set_keyed_property(
        self, property_name: str, property_instance_id: Key, value: PropertyValue
    ) -> None: ...
    @abstractmethod
    def remove_property(self, property_name: str) -> None: ...


class QueryCursor(ABC):
    @abstractmethod
    def __iter__(self) -> Iterator[ConceptInstance]: ...
    @abstractmethod
    def metadata(self, instance: ConceptInstance) -> QueryMetadata: ...


class Handle(ABC):
    @abstractmethod
    def get_id(self) -> str: ...
    @abstractmethod
    def get_version(self) -> Version: ...
    @abstractmethod
    def close(self) -> None: ...
    @abstractmethod
    def get_instance(self, instance_id: str) -> ConceptInstance: ...
    @abstractmethod
    def get_concept(self, concept_name: str) -> ConceptInstance: ...
    @abstractmethod
    def get_concept_instance(
        self, concept_name: str, instance_id: str
    ) -> ConceptInstance: ...
    @abstractmethod
    def instances_of(self, concept_id: str) -> QueryCursor: ...
    @abstractmethod
    def find(self, concept_id: str, condition: Condition) -> QueryCursor: ...
    @abstractmethod
    def get_store_property(self, property_name: str) -> PropertyValue: ...
    @abstractmethod
    def set_store_property(self, property_name: str, value: PropertyValue) -> None: ...
    @abstractmethod
    def get_keyed_property(
        self, property_name: str, property_instance_id: Key
    ) -> PropertyValue: ...
    @abstractmethod
    def start_transaction(self) -> "Handle": ...
    @abstractmethod
    def commit(self) -> int: ...
    @abstractmethod
    def rollback(self) -> None: ...
    @abstractmethod
    def at(self, version: Version | int) -> "Handle": ...
    @abstractmethod
    def record_at(
        self, instance_id: str, version: Version | int
    ) -> ConceptInstance: ...
    @abstractmethod
    def previous(self, instance_id: str) -> ConceptInstance | None: ...
    @abstractmethod
    def last_change_number(self, instance_id: str) -> LayerChange: ...
    @abstractmethod
    def iterator(self) -> Iterator["Handle"]: ...
    @abstractmethod
    def iterator_for(self, properties: set[PropertyKey]) -> Iterator["Handle"]: ...
    @abstractmethod
    def create_handle(self, mode: HandleEnum) -> "Handle": ...
    @abstractmethod
    def merge(self) -> int: ...
    @abstractmethod
    def merge_to_parent(self, keys: set[PropertyKey] | AllKeysEnum) -> int: ...


class StorageIf(ABC):
    @abstractmethod
    def get_handle(self, key: str) -> Handle: ...
    @abstractmethod
    def transaction_outcome(
        self, handle_uuid: str, transaction_uuid: str
    ) -> TransactionOutcome: ...
