"""Test discovery and collection into executable test cases."""

lazy import os
lazy import subprocess
lazy from collections.abc import (
    Callable,
    Generator,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
)
lazy from contextlib import contextmanager
lazy from dataclasses import dataclass, field, replace
lazy from hashlib import sha256
lazy from importlib import import_module
lazy from importlib.machinery import ModuleSpec
lazy from importlib.util import module_from_spec, spec_from_file_location
lazy from inspect import isfunction
lazy from io import StringIO
lazy from pathlib import Path
lazy from shutil import which
lazy from sys import flags, modules
lazy from threading import Lock
lazy from types import FunctionType, ModuleType
lazy from typing import TypeGuard

lazy from snektest._selector_hints import selector_notes
lazy from snektest.annotations import PyFilePath
lazy from snektest.assertion_rewrite import (
    ensure_instrumented,
    instrument_siblings,
    instrument_test,
)
lazy from snektest.collection_errors import safe_collection_message
lazy from snektest.configuration import discover_project_root
lazy from snektest.declarations import CaseRegistration, unpack_case_registrar
lazy from snektest.decorators import (
    preserve_run_fixture_catalog,
    reset_run_fixture_catalog,
)
lazy from snektest.fixtures import without_fixture_registry
lazy from snektest.import_policy import initializing_imports
lazy from snektest.keywords import KeywordExpression
lazy from snektest.models import (
    BadRequestError,
    CollectionDiagnostics,
    CollectionError,
    EmptyCollectionError,
    FilterItem,
    InvalidTestDefinitionError,
    TestCase,
    TestName,
)
lazy from snektest.output import maybe_capture_output
lazy from snektest.progress import activity
lazy from snektest.utils import (
    get_test_function_markers,
    get_test_function_mutex,
    get_test_function_params,
    get_test_function_xfail,
    is_test_function,
)

TEST_FILE_PREFIX = "test_"

_COLLECTION_LOCK = Lock()

type _OwnedTest = tuple[FunctionType, object, Mapping[str, CaseRegistration] | None]


@dataclass
class _CollectionModuleLoader:
    """Import test modules once per canonical path within one collection run."""

    _cache: dict[Path, ModuleType] = field(default_factory=dict)
    _namespaces: dict[Path, str] = field(default_factory=dict)
    _named_module: ModuleType | None = None
    _tests_by_name: dict[str, list[_OwnedTest]] | None = None

    @staticmethod
    def _package_context(file_path: Path) -> tuple[Path, tuple[str, ...]]:
        package_parts: list[str] = []
        cursor = file_path.parent
        while (cursor / "__init__.py").is_file():
            package_parts.append(cursor.name)
            cursor = cursor.parent
        return cursor, tuple(reversed(package_parts))

    @staticmethod
    def _namespace(root: Path) -> str:
        digest = sha256(os.fsencode(root)).hexdigest()[:16]
        return f"_snektest_collection_{digest}"

    def _initialize_root(self, root: Path) -> str:
        if root in self._namespaces:
            return self._namespaces[root]
        # A nested run must not evict an active package. Fresh spawned
        # processes still agree on the deterministic name for publication.
        base = self._namespace(root)
        namespace = base
        suffix = 0
        while namespace in modules:
            suffix += 1
            namespace = f"{base}_{suffix}"
        self._namespaces[root] = namespace
        root_module = ModuleType(namespace)
        root_module.__package__ = namespace
        root_module.__path__ = [str(root)]
        root_module.__spec__ = ModuleSpec(namespace, loader=None, is_package=True)
        modules[namespace] = root_module
        return namespace

    def load(
        self,
        canonical_file_path: Path,
        *,
        spec_loader: Callable[..., object],
    ) -> ModuleType:
        cached = self._cache.get(canonical_file_path)
        if cached is not self._named_module:
            # Another import can mutate a previously loaded module.
            self._named_module = None
            self._tests_by_name = None
        if cached is not None:
            return cached

        root, package_parts = self._package_context(canonical_file_path)
        namespace = self._initialize_root(root)
        with instrument_siblings(namespace, TEST_FILE_PREFIX):
            return self._import(
                canonical_file_path, namespace, package_parts, spec_loader
            )

    def _import(
        self,
        canonical_file_path: Path,
        namespace: str,
        package_parts: tuple[str, ...],
        spec_loader: Callable[..., object],
    ) -> ModuleType:
        if package_parts:
            package_name = ".".join((namespace, *package_parts))
            _ = import_module(package_name)
        else:
            package_name = namespace
        # Python gives a same-stem package the ordinary import name. Keep
        # the shadowed file in its parent for relative imports.
        if (
            package_parts
            and not (canonical_file_path.with_suffix("") / "__init__.py").is_file()
        ):
            module_name = f"{package_name}.{canonical_file_path.stem}"
            existing_module = modules.get(module_name)
            existing_file = getattr(existing_module, "__file__", None)
            if (
                isinstance(existing_module, ModuleType)
                and isinstance(existing_file, str)
                and Path(existing_file).resolve() == canonical_file_path
            ):
                ensure_instrumented(existing_module)
                self._cache[canonical_file_path] = existing_module
                return existing_module
        else:
            leaf_digest = sha256(os.fsencode(canonical_file_path)).hexdigest()[:16]
            module_name = f"{package_name}._test_{leaf_digest}"
        spec = spec_loader(module_name, canonical_file_path)
        if not isinstance(spec, ModuleSpec):
            msg = f"Could not load spec from {canonical_file_path}"
            raise CollectionError(msg)

        loader = instrument_test(spec)
        module = module_from_spec(spec)
        modules[module_name] = module
        try:
            loader.exec_module(module)
        except BaseException:
            modules.pop(module_name, None)
            raise
        self._cache[canonical_file_path] = module
        return module

    def candidates(
        self, module: ModuleType, function_name: str | None
    ) -> Iterable[_OwnedTest]:
        if function_name is None:
            self._named_module = None
            self._tests_by_name = None
        elif self._named_module is not module:
            # Scan as usual on the first request. Only consecutive named
            # requests for the same module need an index.
            self._named_module = module
        else:
            if self._tests_by_name is None:
                by_name: dict[str, list[_OwnedTest]] = {}
                for candidate in _owned_tests(module):
                    name = candidate[0].__name__
                    if type(name) is not str:
                        # A str subclass can change comparison or hashing.
                        break
                    by_name.setdefault(name, []).append(candidate)
                else:
                    self._tests_by_name = by_name
            if self._tests_by_name is not None:
                return self._tests_by_name.get(function_name) or ()
        return _owned_tests(module)

    def selector_miss(
        self,
        message: str,
        filter_item: FilterItem,
        active_file: str | None,
        *,
        missing_function: bool,
    ) -> CollectionError:
        error = CollectionError(message)
        # A directory selector (even with one discovery result) has no hints.
        if active_file is None or active_file != str(filter_item.file_path):
            return error
        index = self._tests_by_name
        indexed = None
        if index is not None:
            indexed = (
                (name, group[0][1] if len(group) == 1 else None)
                for name, group in index.items()
            )
        for note in selector_notes(
            filter_item,
            active_file,
            self._named_module,
            indexed,
            missing_function=missing_function,
        ):
            error.add_note(note)
        return error


@dataclass(frozen=True)
class _CollectionMatchStats:
    """Selector match details for one collected file."""

    function_matched: bool
    params_matched: bool


@dataclass(frozen=True)
class _CollectedFile:
    """Cases and selector-match details collected from one module."""

    cases: tuple[TestCase, ...]
    stats: _CollectionMatchStats


def git_ignored_files(file_paths: Sequence[Path], *, cwd: Path) -> frozenset[Path]:
    """Return ignored candidates according to Git, or none when Git is unavailable."""
    git_executable = which("git")
    if git_executable is None or not file_paths:
        return frozenset[Path]()

    encoded_paths = b"\0".join(os.fsencode(path.absolute()) for path in file_paths)
    try:
        process: subprocess.CompletedProcess[bytes] = subprocess.run(  # noqa: S603
            [git_executable, "check-ignore", "--stdin", "-z"],
            cwd=cwd,
            input=encoded_paths + b"\0",
            capture_output=True,
            check=False,
        )
    except OSError:
        return frozenset[Path]()
    if process.returncode not in {0, 1}:
        repository = subprocess.run(  # noqa: S603
            [git_executable, "rev-parse", "--is-inside-work-tree"],
            cwd=cwd,
            capture_output=True,
            check=False,
        )
        if repository.returncode != 0 or repository.stdout.strip() != b"true":
            return frozenset[Path]()
        raise CollectionError(
            "Git ignore filtering failed: "
            + process.stderr.decode(errors="replace").strip()
        )
    return frozenset(
        Path(os.fsdecode(path)).absolute()
        for path in process.stdout.split(b"\0")
        if path
    )


def _require_assertions() -> None:
    if flags.optimize:
        msg = "Snektest cannot run with Python assertions disabled. Remove -O, -OO or PYTHONOPTIMIZE."
        raise CollectionError(msg)


def _owned_tests(module: ModuleType) -> Iterator[_OwnedTest]:
    for value in vars(module).values():
        registrar = unpack_case_registrar(value)
        function, registrations = (value, None) if registrar is None else registrar
        if (
            isfunction(function)
            and function.__module__ == module.__name__
            and is_test_function(value)
        ):
            if not str.isidentifier(function.__name__):
                msg = (
                    f"Test name {function.__name__!r} must be a Python identifier "
                    "for selection; use a named function"
                )
                raise CollectionError(msg)
            yield function, value, registrations


def collect_tests_from_file(  # noqa: PLR0913
    file_path: Path,
    filter_item: FilterItem,
    *,
    mark: str | None = None,
    spec_loader: Callable[..., object] = spec_from_file_location,
    collection_root: Path | None = None,
    module_loader: _CollectionModuleLoader | None = None,
) -> _CollectedFile:
    """Import one module and return selected cases in definition order."""
    _require_assertions()
    if collection_root is not None and not file_path.is_absolute():
        file_to_resolve = collection_root / file_path
    else:
        file_to_resolve = file_path
    canonical_file_path = file_to_resolve.resolve()
    active_module_loader = module_loader or _CollectionModuleLoader()
    # Nested runners can inherit a live registry via copied context variables.
    with without_fixture_registry(), initializing_imports():
        module = active_module_loader.load(
            canonical_file_path,
            spec_loader=spec_loader,
        )

    candidates = active_module_loader.candidates(module, filter_item.function_name)
    return _collect_module_cases(
        candidates, file_path, canonical_file_path, filter_item, mark
    )


def _collect_module_cases(
    candidates: Iterable[_OwnedTest],
    file_path: Path,
    canonical_file_path: Path,
    filter_item: FilterItem,
    mark: str | None,
) -> _CollectedFile:
    cases: list[TestCase] = []
    function_matched = filter_item.function_name is None
    params_matched = filter_item.params is None
    for func, declaration, registrations in candidates:
        if (
            filter_item.function_name is not None
            and filter_item.function_name != func.__name__
        ):
            continue
        function_matched = True
        invocations = (
            get_test_function_params(func) if registrations is None else registrations
        )
        selected_id = filter_item.params
        if filter_item.exact and selected_id is None:
            # The empty internal ID is the single non-parameterized invocation.
            if "" not in invocations:
                msg = f"Test for exact filter `{filter_item}` is now parameterized"
                raise CollectionError(msg)
            selected_id = ""
        if selected_id is None:
            selected_invocations = invocations.items()
        else:
            try:
                selected_invocation = invocations[selected_id]
            except KeyError:
                continue
            params_matched = True
            selected_invocations = ((selected_id, selected_invocation),)
        markers = get_test_function_markers(declaration)
        if mark is not None and mark not in markers:
            continue
        for case_id, invocation in selected_invocations:
            if isinstance(invocation, CaseRegistration):
                values, kwargs, line = (
                    invocation.args,
                    invocation.kwargs,
                    invocation.line,
                )
            else:
                values, kwargs, line = (
                    tuple(param.value for param in invocation),
                    None,
                    None,
                )
            cases.append(
                TestCase(
                    expected_failure_reason=get_test_function_xfail(declaration),
                    function=func,
                    markers=markers,
                    mutex=get_test_function_mutex(declaration),
                    name=TestName(
                        file_path=file_path,
                        func_name=func.__name__,
                        params_part=case_id,
                        resolved_file_path=canonical_file_path,
                        registration_line=line,
                    ),
                    param_values=values,
                    param_kwargs=kwargs,
                )
            )
    return _CollectedFile(
        cases=tuple(cases),
        stats=_CollectionMatchStats(function_matched, params_matched),
    )


def generate_file_list(filter_item: FilterItem) -> list[PyFilePath]:
    """Generate a list of valid file paths for given filter item."""

    def path_is_runnable(file_path: Path) -> TypeGuard[PyFilePath]:
        return (
            file_path.name.startswith(TEST_FILE_PREFIX)
            and file_path.suffix == ".py"
            and file_path.is_file()
        )

    if not filter_item.file_path.is_dir():
        return (
            [filter_item.file_path] if path_is_runnable(filter_item.file_path) else []
        )

    paths = [
        path
        for path in (
            dirpath / name
            for dirpath, _, filenames in filter_item.file_path.walk()
            for name in filenames
        )
        if path_is_runnable(path)
    ]
    ignored_paths = git_ignored_files(paths, cwd=filter_item.file_path)

    return sorted(
        (path for path in paths if path.absolute() not in ignored_paths),
        key=lambda path: path.as_posix(),
    )


def _file_paths_for_filter(
    filter_item: FilterItem,
) -> Iterator[tuple[Path, Path | None]]:
    # Exact filters validate a single file at construction and never walk
    # directories, even if the path changes before collection.
    if filter_item.exact:
        yield filter_item.file_path, None
        return
    # Imports may change cwd before we load the next file from this walk.
    root = None if filter_item.file_path.is_absolute() else Path.cwd()
    for path in generate_file_list(filter_item):
        yield path, root


def _require_selector_safe_path(path: str) -> None:
    if "::" in path:
        msg = f"Test file path contains reserved '::': {path!r}"
        raise CollectionError(msg)


def _record_empty_filter(
    filter_item: FilterItem,
    *,
    collected_before_filter: int,
    collected_cases: list[TestCase],
    empty_filters: list[FilterItem],
) -> None:
    # Exact selectors were already validated; marker narrowing applies to the
    # combined replay rather than requiring every case to survive.
    if not filter_item.exact and len(collected_cases) == collected_before_filter:
        empty_filters.append(filter_item)


def _validate_nonempty_plan(
    collected_cases: list[TestCase],
    empty_filters: list[FilterItem],
    *,
    allow_empty: bool,
) -> None:
    if allow_empty:
        return
    if empty_filters:
        msg = f"No tests selected for filter `{empty_filters[0]}`"
        raise EmptyCollectionError(msg)
    if not collected_cases:
        msg = "No tests selected"
        raise EmptyCollectionError(msg)


def _keyword_names(case: TestCase, project_root: Path) -> tuple[str, ...]:
    path = case.name.resolved_file_path or case.name.file_path.resolve()
    # External files expose their basename, not unrelated machine paths.
    parts = (
        path.relative_to(project_root).parts
        if path.is_relative_to(project_root)
        else (path.name,)
    )
    case_name = case.name.func_name
    if case.name.params_part:
        case_name += f"[{case.name.params_part}]"
    return (*parts, case_name, *case.markers)


def _select_cases(
    collected_cases: list[TestCase],
    *,
    keyword: str | None,
    keyword_filter: tuple[KeywordExpression, Path] | None,
    mark: str | None,
    allow_empty: bool,
) -> list[TestCase]:
    """Apply keyword and marker selection globally after positional validation."""
    if keyword_filter is None and mark is None:
        return collected_cases
    selected: list[TestCase] = []
    for case in collected_cases:
        if mark is not None and mark not in case.markers:
            continue
        if keyword_filter is not None:
            expression, project_root = keyword_filter
            if not expression.matches(_keyword_names(case, project_root)):
                continue
        selected.append(replace(case, ordinal=len(selected)))
    if not selected and not allow_empty:
        filters: list[str] = []
        if keyword is not None:
            filters.append(f"keyword expression {keyword!r}")
        if mark is not None:
            filters.append(f"marker {mark!r}")
        message = "No tests selected by " + " and ".join(filters)
        raise EmptyCollectionError(message)
    return selected


def collect_tests_from_filters(
    filter_items: list[FilterItem],
    *,
    module_loader: _CollectionModuleLoader | None = None,
    allow_empty: bool = False,
    mark: str | None = None,
    keyword: str | None = None,
) -> list[TestCase]:
    """Observe collection without retaining or duplicating the canonical plan."""
    with activity("collection"):
        _require_assertions()
        return _collect_tests_from_filters(
            filter_items,
            module_loader or _CollectionModuleLoader(),
            allow_empty=allow_empty,
            mark=mark,
            keyword=keyword,
        )


def _collect_tests_from_filters(
    filter_items: list[FilterItem],
    module_loader: _CollectionModuleLoader,
    *,
    allow_empty: bool = False,
    mark: str | None = None,
    keyword: str | None = None,
) -> list[TestCase]:
    """Build one complete canonical plan before any selected test executes."""
    keyword_filter = (
        (KeywordExpression(keyword), discover_project_root())
        if keyword is not None
        else None
    )
    collected_cases: list[TestCase] = []
    empty_filters: list[FilterItem] = []
    reset_run_fixture_catalog()
    active_file: str | None = None
    active_filter: str | None = None
    try:
        for filter_item in filter_items:
            active_file = None
            active_filter = str(filter_item)
            collected_before_filter = len(collected_cases)
            function_matched = filter_item.function_name is None
            params_matched = filter_item.params is None
            selection_names: set[TestName] = set()
            for file_path, collection_root in _file_paths_for_filter(filter_item):
                active_file = str(file_path)
                _require_selector_safe_path(active_file)
                with activity("import", file=active_file):
                    collected_file = collect_tests_from_file(
                        file_path=file_path,
                        filter_item=filter_item,
                        module_loader=module_loader,
                        collection_root=collection_root,
                    )
                function_matched = (
                    function_matched or collected_file.stats.function_matched
                )
                params_matched = params_matched or collected_file.stats.params_matched
                for test_case in collected_file.cases:
                    if test_case.name in selection_names:
                        msg = (
                            f"Collected duplicate test case `{test_case.name}` for "
                            f"filter `{filter_item}`"
                        )
                        raise CollectionError(msg)  # noqa: TRY301
                    selection_names.add(test_case.name)
                    collected_cases.append(
                        replace(test_case, ordinal=len(collected_cases))
                    )
            if filter_item.function_name is not None and not function_matched:
                msg = (
                    f"No test named `{filter_item.function_name}` found for "
                    f"filter `{filter_item}`"
                )
                raise module_loader.selector_miss(  # noqa: TRY301
                    msg, filter_item, active_file, missing_function=True
                )
            if filter_item.params is not None and not params_matched:
                msg = (
                    f"No parameterized case `{filter_item.params}` found for "
                    f"filter `{filter_item}`"
                )
                raise module_loader.selector_miss(  # noqa: TRY301
                    msg, filter_item, active_file, missing_function=False
                )
            _record_empty_filter(
                filter_item,
                collected_before_filter=collected_before_filter,
                collected_cases=collected_cases,
                empty_filters=empty_filters,
            )
        _validate_nonempty_plan(collected_cases, empty_filters, allow_empty=allow_empty)
    except CollectionError as error:
        error.collection_file, error.collection_filter = active_file, active_filter
        raise
    except BadRequestError as exc:
        msg = f"Invalid test definition: {safe_collection_message(exc)}"
        error = InvalidTestDefinitionError(msg)
        error.collection_wrapped = True
        error.collection_file, error.collection_filter = active_file, active_filter
        raise error from exc
    except BaseException as exc:
        msg = f"Error during collection: {safe_collection_message(exc)}"
        error = CollectionError(msg)
        error.collection_wrapped = True
        error.collection_file, error.collection_filter = active_file, active_filter
        raise error from exc
    return _select_cases(
        collected_cases,
        keyword_filter=keyword_filter,
        keyword=keyword,
        mark=mark,
        allow_empty=allow_empty,
    )


@dataclass
class LocalImports:
    """Keep test modules through execution or a cancelled caller's late import."""

    _namespaces: dict[Path, str] = field(default_factory=dict)
    _holders: int = 0
    _lock: Lock = field(default_factory=Lock)

    @contextmanager
    def hold(self) -> Generator[None]:
        # The collector thread can outlive its waiter. Whichever finishes
        # last releases the namespace; never hold a lock across user code.
        with self._lock:
            self._holders += 1
        try:
            yield
        finally:
            with self._lock:
                self._holders -= 1
                owned = set(self._namespaces.values()) if not self._holders else set()
            if owned:
                # Include helpers and siblings imported during execution.
                for name in tuple(modules):
                    if name.partition(".")[0] in owned:
                        modules.pop(name, None)

    def loader(self) -> _CollectionModuleLoader:
        return _CollectionModuleLoader(_namespaces=self._namespaces)


def collect_test_plan(  # noqa: PLR0913
    filter_items: list[FilterItem],
    *,
    imports: LocalImports | None = None,
    allow_empty: bool = False,
    capture_output: bool = False,
    diagnostics: CollectionDiagnostics | None = None,
    mark: str | None = None,
    keyword: str | None = None,
) -> list[TestCase]:
    """Collect one complete plan under process-global import/output guards."""
    output = StringIO()
    warnings: list[str] = []
    imports = imports or LocalImports()
    with _COLLECTION_LOCK, imports.hold(), preserve_run_fixture_catalog():
        try:
            with maybe_capture_output(capture_output) as (output, warnings):
                test_cases = collect_tests_from_filters(
                    filter_items,
                    module_loader=imports.loader(),
                    allow_empty=allow_empty,
                    mark=mark,
                    keyword=keyword,
                )
        except BaseException:
            if diagnostics is not None:
                diagnostics.output = output.getvalue()
                diagnostics.warnings = tuple(warnings)
            raise
        if diagnostics is not None:
            diagnostics.output = output.getvalue()
            diagnostics.warnings = tuple(warnings)
        return test_cases
