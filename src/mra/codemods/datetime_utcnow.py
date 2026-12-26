"""T1 codemod: ``datetime.utcnow()`` -> ``datetime.now(timezone.utc)``.

The same deprecation covers ``utcfromtimestamp(t)`` ->
``fromtimestamp(t, timezone.utc)``; both are migrated, and both are what MAP
and the residual check look for (:func:`family`).

Deterministic, so it is a codemod and not an LLM call (golden rule 5): exact,
reproducible, and zero tokens against M3.

The edit is not one rewrite but two, and picking the wrong one costs precision:

    from datetime import datetime   datetime.utcnow()
                                 -> datetime.now(timezone.utc)      + import
    import datetime                datetime.datetime.utcnow()
                                 -> datetime.datetime.now(datetime.timezone.utc)
    import datetime as dt          dt.datetime.utcnow()
                                 -> dt.datetime.now(dt.timezone.utc)

Only the from-import form needs a new import. Under a module import the
timezone is already reachable through the same binding, so adding
``from datetime import timezone`` there is an unnecessary edit — exactly what
task02 was built to catch.

The new name goes into its sorted slot *within* the existing
``from datetime import ...`` statement, and nothing else in the import block is
touched (NB-2). ``AddImportsVisitor`` prepended it instead
(``timezone, datetime``), which the gold trees and ruff's I001 both reject; it
remains only as the fallback for a module with no such statement to extend.
An *aliased* statement (``from datetime import datetime as DT``) is not
extended: ruff keeps ``as`` imports on their own line, so ``timezone`` gets a
new ``from datetime import timezone`` line directly after it.

Given the analyzer's sites, only those exact positions are rewritten: the
analyzer is the one resolver (shadowing, re-exports, relative imports), and a
codemod that re-resolved names on its own would edit a shadowed
``datetime.utcnow()`` the analyzer had rightly rejected.

A function that returned the naive value may say so in its docstring. That
sentence becomes false, so it is updated with the call, in the wording the gold
trees use ("naive datetime" -> "timezone-aware datetime"). Only a function whose
every ``return`` is a rewritten call qualifies: anywhere else the docstring may
be describing another value, and the codemod cannot know.
``MRA_SYNC_DOCSTRINGS=0`` turns this off.
"""

from __future__ import annotations

import os
import re
import sys

import libcst as cst
from libcst.codemod import VisitorBasedCodemodCommand
from libcst.codemod.visitors import AddImportsVisitor
from libcst.metadata import ImportAssignment, ParentNodeProvider, PositionProvider, ScopeProvider

from mra.analysis.call_sites import bindings_of, canonical, dotted_path

#: The symbol this codemod migrates, as the analyzer resolves it.
TARGET = "datetime.datetime.utcnow"
UTCFROMTIMESTAMP = "datetime.datetime.utcfromtimestamp"
#: Every deprecated spelling this migration removes: what MAP and the residual
#: check search for, so a missed ``utcfromtimestamp`` can never read as GREEN.
TARGETS = (TARGET, UTCFROMTIMESTAMP)
#: deprecated method -> its timezone-aware replacement
_RENAMES = {"utcnow": "now", "utcfromtimestamp": "fromtimestamp"}

#: Ruff rules the migration's own target API trips, declared so the run report
#: can exempt them openly rather than count them as regressions. UP017 asks for
#: ``datetime.UTC`` in place of ``timezone.utc`` — the very spelling the
#: contract mandates.
EXPECTED_LINT = ["UP017"]

#: Regexes a corrective patch may not *add*: each drops the tzinfo the
#: migration introduced, which reverses the migration by another route. An
#: explicit ``tzinfo=None`` (``.replace(tzinfo=None)``, a naive constructor) and
#: rebuilding a datetime from its ``timetuple()``/``utctimetuple()``.
FORBIDDEN_PATTERNS = [r"tzinfo\s*=\s*None", r"\.(?:utc)?timetuple\(\)"]

#: What each binding form resolves to, and what it implies about imports.
_MODULE_BINDING = "datetime"  # import datetime [as dt]


#: "naive datetime", "naive UTC", "naive UTC datetime": the one word gold rewrites.
_NAIVE = re.compile(r"(?<![-\w*])([Nn])aive(?= (?:UTC|datetime)\b)")
#: A sentence with one of these may be about an argument or draw a contrast.
_NOT_THE_RETURN_VALUE = re.compile(
    r"\b(aware|not|never|unlike|than|instead|if|args?|arguments?|param\w*|convert\w*|takes?"
    r"|accept\w*|given|from)\b",
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"(?:[^.\n]|\n(?!\s*\n))+")
#: ponytail: a fixed width, not the project's own line-length setting. A longer
#: line could fail that project's linter, so the docstring is left as it was.
_MAX_DOCSTRING_LINE = 88


def sync_docstring(literal: str, column: int) -> str:
    """The docstring literal with its description of the return value made true."""

    def sentence(match: re.Match[str]) -> str:
        text = match.group()
        about_return = match.start() == first or re.search(r"\breturns?\b", text, re.IGNORECASE)
        if not about_return or _NOT_THE_RETURN_VALUE.search(text):
            return text
        return _NAIVE.sub(lambda m: ("T" if m[1] == "N" else "t") + "imezone-aware", text)

    summary = _SENTENCE.search(literal)
    first = summary.start() if summary else -1
    updated = _SENTENCE.sub(sentence, literal)
    for number, (old, new) in enumerate(zip(literal.split("\n"), updated.split("\n"), strict=True)):
        if old != new and len(new) + (0 if number else column) > _MAX_DOCSTRING_LINE:
            return literal
    return updated


class _Returns(cst.CSTVisitor):
    """The values one function returns itself, nested functions excluded."""

    def __init__(self) -> None:
        self.values: list[cst.BaseExpression | None] = []
        self.generator = False

    def visit_FunctionDef(self, node: cst.FunctionDef) -> bool:
        return False

    def visit_Lambda(self, node: cst.Lambda) -> bool:
        return False

    def visit_ClassDef(self, node: cst.ClassDef) -> bool:
        return False

    def visit_Yield(self, node: cst.Yield) -> None:
        self.generator = True

    def visit_Return(self, node: cst.Return) -> None:
        self.values.append(node.value)


def family(target: str) -> tuple[str, ...]:
    """The symbols a run for ``target`` migrates and audits."""
    return TARGETS if target in TARGETS else (target,)


class ConvertUtcnowCommand(VisitorBasedCodemodCommand):
    """Rewrite ``utcnow()`` / ``utcfromtimestamp(t)`` calls, whatever their spelling.

    ``sites`` — ``(line, col)`` positions from the analyzer — restricts the
    rewrite to exactly those calls; without it every call that resolves through
    this module's own imports is rewritten.
    """

    DESCRIPTION = "Replace datetime.utcnow() with datetime.now(timezone.utc)."
    METADATA_DEPENDENCIES = (ParentNodeProvider, PositionProvider, ScopeProvider)

    def __init__(self, context, sites: set[tuple[int, int]] | None = None) -> None:
        super().__init__(context)
        self.bindings: dict[str, str] = {}
        self.sites = sites
        #: repo-facing record of what changed, for the trajectory.
        self.edits: list[str] = []
        self.rewritten: set[int] = set()
        self.sync_docstrings = os.environ.get("MRA_SYNC_DOCSTRINGS", "1") != "0"

    def transform_module_impl(self, tree: cst.Module) -> cst.Module:
        # Bindings are collected up front rather than during traversal, so a
        # call inside a function defined above the import still resolves.
        self.bindings = bindings_of(tree, self.context.full_package_name or "")
        self.timezone_name = "timezone"
        identifiers = set(re.findall(r"\b\w+\b", tree.code))
        if "timezone" in identifiers:
            # A pre-existing name must keep its original meaning.
            self.timezone_name = "_mra_timezone"
            while self.timezone_name in identifiers:
                self.timezone_name += "_"
        self.needs_timezone = False
        tree = super().transform_module_impl(tree)
        if self.needs_timezone:
            if self.timezone_name != "timezone":
                AddImportsVisitor.add_needed_import(
                    self.context, "datetime", "timezone", asname=self.timezone_name
                )
                return tree
            inserter = _InsertTimezone()
            tree = tree.visit(inserter)
            if not inserter.done:
                placed = _place_timezone_import(tree)
                if placed is None:  # no top-level import block at all
                    AddImportsVisitor.add_needed_import(self.context, "datetime", "timezone")
                else:
                    tree = placed
        return tree

    def _timezone_in_scope(self, call: cst.Call) -> bool:
        scope = self.get_metadata(ScopeProvider, call, None)
        if scope is None:
            return False
        assignments = scope["timezone"]
        start = self.get_metadata(PositionProvider, call).start
        for assignment in assignments:
            if not isinstance(assignment, ImportAssignment) or {
                name.name for name in assignment.get_qualified_names_for("timezone")
            } != {"datetime.timezone"}:
                return False
            line = self.get_metadata(ParentNodeProvider, assignment.node)
            block = self.get_metadata(ParentNodeProvider, line)
            if not isinstance(block, cst.Module) and not (
                isinstance(block, cst.IndentedBlock)
                and isinstance(self.get_metadata(ParentNodeProvider, block), cst.FunctionDef)
            ):
                return False  # A conditional import may never have executed.
            binding = self.get_metadata(PositionProvider, assignment.node).start
            if (binding.line, binding.column) >= (start.line, start.column):
                return False
        return bool(assignments)

    def _form(self, original: cst.Call, head: cst.Name, attributes: list[str]) -> str | None:
        """``"class"`` / ``"module"`` binding of a call to migrate, or None to leave it."""
        if self.sites is not None:
            start = self.get_metadata(PositionProvider, original).start
            if (start.line, start.column) not in self.sites:
                return None
        base = self.bindings.get(head.value)
        if self.sites is not None and "exports" not in self.context.scratch:
            # Standalone callers supply resolved positions without a repo index.
            return "module" if base == _MODULE_BINDING and len(attributes) == 2 else "class"
        if base is None:
            return None
        exports = self.context.scratch.get("exports")
        if canonical(".".join([base, *attributes]), exports) not in TARGETS:
            return None
        # Only a receiver reached directly through the real datetime module
        # guarantees that its sibling timezone is available under this head.
        if canonical(base, exports) == _MODULE_BINDING and len(attributes) == 2:
            return "module"
        return "class"

    def leave_Call(self, original_node: cst.Call, updated_node: cst.Call) -> cst.BaseExpression:
        flattened = dotted_path(updated_node.func)
        if flattened is None or not flattened[1] or flattened[1][-1] not in _RENAMES:
            return updated_node
        head, attributes = flattened
        method = attributes[-1]
        # utcnow() takes no arguments, utcfromtimestamp(t) exactly one positional.
        arity = 0 if method == "utcnow" else 1
        if len(updated_node.args) != arity or any(a.keyword or a.star for a in updated_node.args):
            return updated_node
        form = self._form(original_node, head, attributes)
        if form is None:
            return updated_node

        # `.with_changes(attr=...)` keeps the receiver node untouched, so
        # whitespace, comments and the original spelling all survive (FR-5).
        new_func = updated_node.func.with_changes(attr=cst.Name(_RENAMES[method]))
        if form == "class":
            # Reuse the existing import only where the call can actually see it.
            name = "timezone"
            if not self._timezone_in_scope(original_node):
                self.needs_timezone = True
                name = self.timezone_name
            timezone = cst.Attribute(value=cst.Name(name), attr=cst.Name("utc"))
        else:
            # `dt.timezone` rides the import that is already there.
            timezone = cst.Attribute(
                value=cst.Attribute(value=cst.Name(head.value), attr=cst.Name("timezone")),
                attr=cst.Name("utc"),
            )
        self.rewritten.add(id(original_node))
        self.edits.append(f"{head.value}.{'.'.join(attributes)} -> {_RENAMES[method]}(...)")
        return updated_node.with_changes(func=new_func, args=_timezone_args(updated_node, timezone))

    def leave_FunctionDef(
        self, original_node: cst.FunctionDef, updated_node: cst.FunctionDef
    ) -> cst.FunctionDef:
        block = original_node.body
        if not self.sync_docstrings or not isinstance(block, cst.IndentedBlock):
            return updated_node
        returns = _Returns()
        block.visit(returns)
        if (
            returns.generator
            or not returns.values
            or any(id(value) not in self.rewritten for value in returns.values)
        ):
            return updated_node
        line = block.body[0]
        if not isinstance(line, cst.SimpleStatementLine) or not isinstance(line.body[0], cst.Expr):
            return updated_node
        literal = line.body[0].value
        if not isinstance(literal, cst.SimpleString) or "b" in literal.prefix.lower():
            return updated_node
        column = self.get_metadata(PositionProvider, literal).start.column
        synced = sync_docstring(literal.value, column)
        if synced == literal.value:
            return updated_node
        self.edits.append(f"docstring of {original_node.name.value}")
        # ``literal`` is original source: the traversal only rewrote calls, never this string.
        return updated_node.with_deep_changes(updated_node.body.body[0].body[0].value, value=synced)


def _timezone_args(call: cst.Call, timezone: cst.Attribute) -> list[cst.Arg]:
    """Keep comments on the existing timestamp argument when appending the zone."""
    tz = cst.Arg(value=timezone)
    if not call.args:
        return [tz]
    (timestamp,) = call.args
    comma = timestamp.comma
    tail = (
        comma.whitespace_after if isinstance(comma, cst.Comma) else timestamp.whitespace_after_arg
    )
    if not isinstance(tail, cst.ParenthesizedWhitespace):
        return [timestamp.with_changes(comma=cst.MaybeSentinel.DEFAULT), tz]

    start = call.whitespace_before_args
    indent = start.last_line if isinstance(start, cst.ParenthesizedWhitespace) else tail.last_line
    separator = cst.Comma(whitespace_after=tail.with_changes(last_line=indent))
    closing = tail.with_changes(
        first_line=cst.TrailingWhitespace(newline=tail.first_line.newline), empty_lines=[]
    )
    if isinstance(comma, cst.Comma):
        tz = tz.with_changes(comma=cst.Comma(whitespace_after=closing))
    else:
        tz = tz.with_changes(whitespace_after_arg=closing)
    return [
        timestamp.with_changes(comma=separator, whitespace_after_arg=cst.SimpleWhitespace("")),
        tz,
    ]


class _InsertTimezone(cst.CSTTransformer):
    """Add ``timezone`` to the first ``from datetime import ...`` binding the class.

    Inserted before the first name that sorts after it; the other names, their
    order and their commas are left exactly as written. An aliased statement
    gets a separate ``from datetime import timezone`` line after it instead.
    """

    def __init__(self) -> None:
        self.done = False

    def leave_SimpleStatementLine(
        self,
        original_node: cst.SimpleStatementLine,
        updated_node: cst.SimpleStatementLine,
    ) -> cst.SimpleStatementLine | cst.FlattenSentinel[cst.SimpleStatementLine]:
        if self.done or len(updated_node.body) != 1:
            return updated_node
        node = updated_node.body[0]
        if (
            not isinstance(node, cst.ImportFrom)
            or isinstance(node.names, cst.ImportStar)
            or node.relative
            or node.module is None
            or cst.Module([]).code_for_node(node.module) != "datetime"
            or not any(alias.evaluated_name == "datetime" for alias in node.names)
        ):
            return updated_node
        self.done = True
        if any(alias.asname is not None for alias in node.names):
            own_line = cst.SimpleStatementLine(
                body=[
                    cst.ImportFrom(
                        module=cst.Name("datetime"),
                        names=[cst.ImportAlias(name=cst.Name("timezone"))],
                    )
                ]
            )
            return cst.FlattenSentinel([updated_node, own_line])
        return updated_node.with_changes(body=[_with_timezone(node)])


def _import_key(line: cst.CSTNode) -> tuple[int, int, str] | None:
    """isort's order for a top-level import line: (section, from-ness, module)."""
    if not isinstance(line, cst.SimpleStatementLine) or len(line.body) != 1:
        return None
    node = line.body[0]
    if isinstance(node, cst.Import):
        module, kind = cst.Module([]).code_for_node(node.names[0].name), 0
    elif isinstance(node, cst.ImportFrom):
        if node.relative:
            return (4, 1, "")
        module, kind = cst.Module([]).code_for_node(node.module), 1
    else:
        return None
    top = module.split(".")[0]
    section = 0 if top == "__future__" else 1 if top in sys.stdlib_module_names else 2
    return (section, kind, module)


def _place_timezone_import(tree: cst.Module) -> cst.Module | None:
    """Insert ``from datetime import timezone`` where isort would put it.

    Used when no ``from datetime import ...`` exists to extend — e.g. ``datetime``
    arrived through a re-export. Goes before the first top-level import that
    sorts after it (stdlib < third/first party < relative), and a different
    section after it gets the blank line isort separates sections with.
    """
    new_key = (1, 1, "datetime")
    body = list(tree.body)
    imports = [i for i, line in enumerate(body) if _import_key(line) is not None]
    if not imports:
        return None
    later = next((i for i in imports if _import_key(body[i]) > new_key), None)
    new = cst.SimpleStatementLine(
        body=[
            cst.ImportFrom(
                module=cst.Name("datetime"), names=[cst.ImportAlias(name=cst.Name("timezone"))]
            )
        ]
    )
    if later is None:
        body.insert(imports[-1] + 1, new)
        return tree.with_changes(body=body)
    following = body[later]
    leading = following.leading_lines
    previous = [i for i in imports if i < later]
    if not previous or _import_key(body[previous[-1]])[0] != new_key[0]:
        # Take the separating whitespace while keeping comments on their import.
        split = next((i for i, line in enumerate(leading) if line.comment), len(leading))
        new = new.with_changes(leading_lines=leading[:split])
        leading = leading[split:]
    if _import_key(following)[0] != new_key[0] and (not leading or leading[0].comment):
        leading = (cst.EmptyLine(), *leading)
    following = following.with_changes(leading_lines=leading)
    body[later : later + 1] = [new, following]
    return tree.with_changes(body=body)


def _with_timezone(node: cst.ImportFrom) -> cst.ImportFrom:
    names = list(node.names)
    index = next(
        (i for i, alias in enumerate(names) if alias.evaluated_name > "timezone"), len(names)
    )
    # Reuse the list's own separator, so a one-per-line list stays one per line.
    comma = next(
        (alias.comma for alias in names[:-1] if isinstance(alias.comma, cst.Comma)),
        cst.Comma(whitespace_after=cst.SimpleWhitespace(" ")),
    )
    if index == len(names):
        # Appending: the old last name now needs a separator, and the new one
        # inherits whatever trailed it (nothing, or a trailing comma).
        last = names[-1]
        new = cst.ImportAlias(name=cst.Name("timezone"), comma=last.comma)
        names[-1] = last.with_changes(comma=comma)
    else:
        new = cst.ImportAlias(name=cst.Name("timezone"), comma=comma)
    names.insert(index, new)
    return node.with_changes(names=names)
