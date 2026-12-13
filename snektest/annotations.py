"""Shared type aliases, fixture handles, and validated path annotations."""

lazy from collections.abc import AsyncGenerator, Callable, Generator
lazy from collections.abc import Coroutine as _Coroutine
lazy from dataclasses import dataclass
lazy from enum import StrEnum
lazy from functools import cache
lazy from pathlib import Path
lazy from typing import Annotated, Any, NewType, override

lazy from pydantic import (
    GetCoreSchemaHandler,
    GetJsonSchemaHandler,
    TypeAdapter,
    ValidationInfo,
)
lazy from pydantic.json_schema import JsonSchemaValue
lazy from pydantic_core import CoreSchema, PydanticCustomError
lazy from pydantic_core.core_schema import (
    with_info_after_validator_function,
)

type Coroutine[T] = _Coroutine[None, None, T]


class Scope(StrEnum):
    """Supported fixture lifetimes, used by decorators and fixture handles."""

    FUNCTION = "function"
    RUN = "run"
    SESSION = "session"


type FixtureScope = Scope


class Fixture[T]:
    """Internal recipe for a sync fixture's registry-managed setup."""

    def __init__(
        self,
        make: Callable[[], Generator[T]],
        scope: FixtureScope,
        key: object,
        name: str,
    ) -> None:
        self.make = make
        self.scope = scope
        self.key = key
        self.name = name


class AsyncFixture[T]:
    """Internal recipe for an async fixture's registry-managed setup."""

    def __init__(
        self,
        make: Callable[[], AsyncGenerator[T]],
        scope: FixtureScope,
        key: object,
        name: str,
    ) -> None:
        self.make = make
        self.scope = scope
        self.key = key
        self.name = name


@dataclass
class PyFileType:
    def __get_pydantic_json_schema__(
        self, core_schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        field_schema = handler(core_schema)
        field_schema.update(format="file-path", type="string")
        return field_schema

    def __get_pydantic_core_schema__(
        self, source: Any, handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        return with_info_after_validator_function(
            self.validate_file,
            handler(source),
        )

    @staticmethod
    def validate_file(path: Path, _: ValidationInfo) -> Path:
        if not path.is_file():
            err_type = "path_not_file"
            msg = "Path does not point to a file"
            raise PydanticCustomError(err_type, msg)
        if path.suffix != ".py":
            err_type = "path_not_python"
            msg = "File path points to is not `.py`"
            raise PydanticCustomError(err_type, msg)
        return path

    @override
    def __hash__(self) -> int:
        return hash(self.__class__.__name__)


PyFile = NewType("PyFile", Path)
PyFilePath = Annotated[PyFile, PyFileType()]


@cache
def _python_file_adapter() -> TypeAdapter[PyFilePath]:
    return TypeAdapter[PyFilePath](PyFilePath)


def validate_PyFilePath(value: object, /, **options: Any) -> PyFilePath:  # noqa: N802 -- keep the existing validator name
    """Use Pydantic's full path validation only on explicit request."""
    return _python_file_adapter().validate_python(value, **options)
