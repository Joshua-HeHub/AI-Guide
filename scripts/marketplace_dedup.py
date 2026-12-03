#!/usr/bin/env python3
"""Deduplicate Copilot skills: the marketplace copy wins, deletions stay local.

Upstream marketplace repositories are read-only for this script. It moves
duplicates out of the locally installed plugin cache and out of workspace
skill folders, first into a quarantine area, so every action is reversible.
Run it again after every plugin install, full reinstall or update: a plugin
reinstall restores the plugin cache and brings duplicates back, which is the
moment this script must run once more.

Rules implemented (user plan, 2026-12-03):
1. The same skill shipped by two marketplaces -> keep the higher-priority
   marketplace (default: iasi), quarantine the other copy from the local
   plugin cache. Content is not compared for this case: priority decides.
2. A workspace-local skill shadowing a marketplace skill -> quarantine the
   local copy only when identical to the marketplace copy; a differing copy
   is reported for a human decision instead of being removed.
"""
from __future__ import annotations

import argparse
import filecmp
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

MANIFEST_SUFFIX = "manifest.json"


def marketplace_skills(plugins_root):
    """Yield (marketplace_label, skills_dir) for every locally visible plugin.

    Two layouts are understood:
    - installed plugins: <root>/<marketplace>/<plugin>/skills
    - live (never-copied) marketplaces: <root>/plugins/<plugin>/skills
    """
    direct_plugins = plugins_root / "plugins"
    if direct_plugins.is_dir():
        manifest = plugins_root / ".github" / "plugin" / "marketplace.json"
        label = plugins_root.name.lower()
        if manifest.is_file():
            label = json.loads(manifest.read_text(encoding="utf-8"))["name"].lower()
        for plugin in sorted(direct_plugins.iterdir()):
            skills = plugin / "skills"
            if skills.is_dir():
                yield label, skills
        return
    if plugins_root.is_dir():
        for marketplace in sorted(plugins_root.iterdir()):
            if not marketplace.is_dir():
                continue
            live_plugins = marketplace / "plugins"
            if live_plugins.is_dir():
                for plugin in sorted(live_plugins.iterdir()):
                    skills = plugin / "skills"
                    if skills.is_dir():
                        yield marketplace.name.lower(), skills
                continue
            for plugin in sorted(marketplace.iterdir()):
                skills = plugin / "skills"
                if skills.is_dir():
                    yield marketplace.name.lower(), skills


def collect_skills(base):
    if not base.is_dir():
        return {}
    return {entry.name: entry for entry in sorted(base.iterdir()) if (entry / "SKILL.md").is_file()}


def tree_digest(path):
    digest = hashlib.sha256()
    for file in sorted(item for item in path.rglob("*") if item.is_file()):
        digest.update(file.relative_to(path).as_posix().encode("utf-8"))
        digest.update(file.read_bytes())
    return digest.hexdigest()


def identical_trees(left, right):
    left_entries = {entry.relative_to(left): entry for entry in left.rglob("*")}
    right_entries = {entry.relative_to(right): entry for entry in right.rglob("*")}
    if left_entries.keys() != right_entries.keys():
        return False
    for relative, left_entry in left_entries.items():
        right_entry = right_entries[relative]
        if left_entry.is_symlink() or right_entry.is_symlink():
            if not (left_entry.is_symlink() and right_entry.is_symlink()):
                return False
            if left_entry.readlink() != right_entry.readlink():
                return False
        elif left_entry.is_dir() != right_entry.is_dir():
            return False
        elif left_entry.is_file():
            if not right_entry.is_file() or not filecmp.cmp(left_entry, right_entry, shallow=False):
                return False
        elif not left_entry.is_dir():
            return False
    return True


def local_skill_roots(workspace):
    for relative in (".github/skills", ".claude/skills", ".copilot/skills", ".agents/skills"):
        base = workspace / relative
        if base.is_dir():
            yield base


def priority_rank(item, priority):
    label, _skills = item
    matches = [index for index, token in enumerate(priority) if token in label]
    return matches[0] if matches else len(priority)


def build_plan_multi(plugins_roots, workspace, priority, scope="marketplaces"):
    entries = {}
    for root in plugins_roots:
        for label, base in marketplace_skills(root):
            entries.setdefault(base.resolve(), (label, base))
    ordered = sorted(entries.values(), key=lambda item: priority_rank(item, priority))
    return build_plan_from_inventory(ordered, workspace, priority, scope)


def build_plan(plugins_root, workspace, priority, scope="marketplaces"):
    return build_plan_multi([plugins_root], workspace, priority, scope)


def build_plan_from_inventory(ordered, workspace, priority, scope):
    inventory = {}
    for label, base in ordered:
        for name, path in collect_skills(base).items():
            inventory.setdefault(name, []).append((label, path))

    roots = list(local_skill_roots(workspace)) if scope == "all" else []
    moves = []
    review = []
    for name in sorted(inventory):
        entries = inventory[name]
        keeper_label, keeper_path = entries[0]
        for label, path in entries[1:]:
            moves.append((path, f"marketplace:{label}", f"skill '{name}' shadowed by marketplace '{keeper_label}'"))
        for base in roots:
            local = collect_skills(base).get(name)
            if local is None:
                continue
            if local.resolve() == keeper_path.resolve():
                continue
            if local.is_symlink():
                review.append((local, f"skill '{name}' is a symbolic link; manual decision needed"))
                continue
            if identical_trees(local, keeper_path):
                moves.append((local.resolve(), f"workspace:{base}", f"skill '{name}' identical to marketplace '{keeper_label}' copy"))
            else:
                review.append((local, f"skill '{name}' differs from marketplace '{keeper_label}' copy; manual decision needed"))
    return moves, review, keeper_names(inventory)


def keeper_names(inventory):
    return {name: entries[0][0] for name, entries in inventory.items()}


def link_marketplaces(plugins_roots, workspace, priority):
    providers = {}
    entries = sorted(
        (entry for root in plugins_roots for entry in marketplace_skills(root)),
        key=lambda item: priority_rank(item, priority),
    )
    for label, base in entries:
        for name, source in collect_skills(base).items():
            providers.setdefault(name, source.resolve())
    if not providers:
        raise ValueError("no marketplace skills found")
    target = (workspace / ".github" / "skills").resolve()
    plan = []
    for name, source in providers.items():
        destination = target / name
        if destination.exists() or destination.is_symlink():
            if destination.resolve() != source:
                raise ValueError(f"existing entry preserved; cannot overwrite: {destination}")
        else:
            plan.append((destination, source))
    target.mkdir(parents=True, exist_ok=True)
    for destination, source in plan:
        destination.symlink_to(source, target_is_directory=True)
    return plan


def quarantine_move(quarantine_root, source, label, reason):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    slug = label.replace("/", "_").replace(":", "_").replace("\\", "_")
    destination = quarantine_root / stamp / slug / source.name
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(destination))
    manifest = {
        "source": str(source),
        "label": label,
        "reason": reason,
        "tree_digest": tree_digest(destination),
        "archived_at": stamp,
    }
    (destination.parent / f"{source.name}.{MANIFEST_SUFFIX}").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return destination


def restore_marketplace(quarantine_root, marketplace_root):
    restored = []
    for manifest_path in sorted(quarantine_root.rglob(f"*.{MANIFEST_SUFFIX}"), reverse=True):
        record = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not record["label"].startswith("marketplace:"):
            continue
        source = Path(record["source"]).absolute()
        try:
            relative = source.relative_to(marketplace_root)
        except ValueError:
            continue
        if len(relative.parts) != 4 or relative.parts[0] != "plugins" or relative.parts[2] != "skills":
            continue
        if source.exists() or source.is_symlink():
            continue
        archived = manifest_path.parent / source.name
        if tree_digest(archived) != record["tree_digest"] or not archived.is_dir():
            raise ValueError(f"quarantined copy changed: {archived}")
        source.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(archived, source, symlinks=True)
        restored.append(source)
    return restored


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--plugins-root", type=Path,
        default=Path.home() / ".copilot" / "installed-plugins",
        help="locally installed Copilot plugins root (default: %(default)s)",
    )
    parser.add_argument(
        "--extra-plugins-root", type=Path, action="append", default=[],
        metavar="DIR",
        help="additional plugin root to scan, e.g. a live marketplace directory; repeatable",
    )
    parser.add_argument("--workspace", type=Path, default=Path.cwd(), help="workspace root to scan for local skills")
    parser.add_argument(
        "--scope", choices=("marketplaces", "all"), default="marketplaces",
        help="marketplaces only by default; all also considers workspace skills",
    )
    parser.add_argument(
        "--quarantine-root", type=Path,
        default=Path.home() / ".local" / "share" / "copilot-skill-quarantine",
        help="where moved copies are archived (default: %(default)s)",
    )
    parser.add_argument("--priority", default="iasi", help="comma-separated marketplace priority; earlier wins; each token matches as a substring of the marketplace folder name (default: %(default)s)")
    parser.add_argument("--apply", action="store_true", help="actually move duplicates; without it only print the plan")
    parser.add_argument(
        "--restore-marketplace", type=Path, metavar="DIR",
        help="restore this tool's quarantined live-marketplace copies before updating; existing files stay untouched",
    )
    parser.add_argument(
        "--link-marketplaces", action="store_true",
        help="expose market originals through standard .github/skills symlinks; no content is copied",
    )
    args = parser.parse_args(argv)

    plugins_root = args.plugins_root.expanduser().absolute()
    workspace = args.workspace.expanduser().absolute()
    quarantine_root = args.quarantine_root.expanduser().absolute()
    priority = [item.strip().lower() for item in args.priority.split(",") if item.strip()]

    if args.restore_marketplace is not None:
        if not args.apply:
            parser.error("--restore-marketplace requires --apply")
        for source in restore_marketplace(
            quarantine_root, args.restore_marketplace.expanduser().absolute(),
        ):
            print(f"RESTORED {source}")
        return 0

    roots = [plugins_root, *[path.expanduser().absolute() for path in args.extra_plugins_root]]
    if args.link_marketplaces:
        if not args.apply:
            parser.error("--link-marketplaces requires --apply")
        for destination, source in link_marketplaces(roots, workspace, priority):
            print(f"LINKED {destination} -> {source}")
        print("PASS: standard skill entry links ready; market files remain the only content source")
        return 0
    moves, review, keepers = build_plan_multi(roots, workspace, priority, args.scope)
    mode = "APPLY" if args.apply else "DRY-RUN"
    print(f"mode={mode} scope={args.scope} plugins_root={plugins_root} workspace={workspace}")
    print(f"marketplace skills={len(keepers)} moves={len(moves)} review={len(review)}")

    if args.apply:
        archived = []
        for source, label, reason in moves:
            target = quarantine_move(quarantine_root, source, label, reason)
            archived.append(f"{source} -> {target}")
        for line in archived:
            print(f"ARCHIVED {line}")
    for source, label, reason in moves:
        print(f"MOVE [{label}] {source} :: {reason}")
    for source, message in review:
        print(f"REVIEW {source} :: {message}")
    if review and not args.apply:
        print("differing copies were reported for manual review; nothing was moved without --apply")
    return 0


if __name__ == "__main__":
    sys.exit(main())
