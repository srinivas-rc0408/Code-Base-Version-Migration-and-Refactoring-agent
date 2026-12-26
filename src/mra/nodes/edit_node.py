"""EDIT node: apply the migration codemod to the files the analyzer flagged.

It edits only files that hold a reported call site — never the whole tree — so
a file the analyzer did not flag cannot be touched by accident (NB-2).
:func:`apply_codemod` is the transform; :func:`make_edit_node` wraps it as the
LangGraph node, which consumes one batch of ``edit_batches`` per visit.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from libcst.codemod import CodemodContext

from mra.analysis.call_sites import exports_of, parse_repo
from mra.codemods.datetime_utcnow import ConvertUtcnowCommand


def apply_codemod(
    repo: Path | str,
    call_sites: dict[str, list[dict[str, Any]]],
    command_type: type[ConvertUtcnowCommand] = ConvertUtcnowCommand,
) -> list[str]:
    """Run the codemod over every file in ``call_sites``; return the ones that changed.

    Only the listed sites are rewritten (the analyzer is the one resolver). The
    file goes through as bytes, so line endings, indentation and an encoding
    cookie survive exactly as written. Writes in place, so ``repo`` must
    already be the writable copy — never the corpus source.
    """
    repo = Path(repo)
    root = repo.resolve()
    changed: list[str] = []
    if not call_sites:
        return changed
    parsed, _ = parse_repo(repo)
    exports = exports_of(repo, parsed)
    for relative in sorted(call_sites):
        path = repo / relative
        if not path.resolve().is_relative_to(root):
            raise ValueError(f"codemod target is outside the repository: {relative}")
        tree, package = parsed[path]
        source = tree.bytes
        sites = {(site["line"], site["col"]) for site in call_sites[relative]}
        command = command_type(
            CodemodContext(
                filename=str(path), full_package_name=package, scratch={"exports": exports}
            ),
            sites=sites,
        )
        # transform_module (not _impl) also runs the scheduled AddImportsVisitor.
        migrated = command.transform_module(tree).bytes
        if migrated != source:
            path.write_bytes(migrated)
            changed.append(relative)
    return changed


def make_edit_node(runs_dir_unused: Any = None):
    """Bind nothing and return the node LangGraph calls.

    The node edits ``edit_batches[current_batch]`` and then advances the index,
    so ``current_batch`` always names the batch that is *next*. docs/04 §2.3
    increments it inside ``route_after_test`` instead, which cannot work: a
    LangGraph router is handed a read-only view and its mutations are never
    written back as channel updates. The routing *decision* is unchanged; only
    the place the counter moves is.
    """

    def edit_node(state: dict[str, Any]) -> dict[str, Any]:
        from mra.sandbox import snapshot

        batches: list[list[str]] = state.get("edit_batches") or []
        index = int(state.get("current_batch", 0))
        if index >= len(batches):
            return {"note": {"action": "no batch left to edit", "detail": {"batch": index}}}

        batch = batches[index]
        repo = Path(state["repo_path"])
        sha = snapshot(repo, f"pre-edit snapshot for batch {index}")
        call_sites = state.get("call_sites") or {}
        changed = apply_codemod(repo, {file: call_sites.get(file, []) for file in batch})

        status = dict(state.get("file_status") or {})
        for file in batch:
            # A file the codemod did not touch was already migrated — by an
            # earlier recovery round, typically — not skipped.
            status[file] = "migrated"
        return {
            "current_batch": index + 1,
            "file_status": status,
            "note": {
                "action": f"batch {index}: codemod changed {len(changed)} of {len(batch)} file(s)",
                "detail": {"batch": index, "files": batch, "changed": changed, "sha": sha},
            },
        }

    return edit_node
