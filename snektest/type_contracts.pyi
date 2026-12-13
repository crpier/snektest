from contextlib import AbstractContextManager
from typing import no_type_check as _no_type_check

test_typing = _no_type_check

def assert_type_error(rule: str, /) -> AbstractContextManager[None]: ...
