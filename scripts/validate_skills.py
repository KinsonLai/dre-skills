#!/usr/bin/env python3
"""Validate SKILL.md frontmatter, sibling deps, progressive disclosure budget, relative links, and Claude plugin manifests.

Standard library only (validates the strict portable YAML frontmatter subset).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
LINK_RE = re.compile(r"\[[^\]]+\]\(([^)#]+)(?:#[^)]*)?\)")
ALLOWED_KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
MAX_SKILL_LINES = 250


def parse_frontmatter(text: str) -> tuple[dict[str, object], str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("missing opening '---' YAML frontmatter delimiter")
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        raise ValueError("missing closing '---' YAML frontmatter delimiter")

    data: dict[str, object] = {}
    current_map: str | None = None
    for raw in lines[1:end_idx]:
        if "\t" in raw:
            raise ValueError(f"tab indentation not allowed in YAML frontmatter: {raw!r}")
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if raw.startswith("  "):
            if current_map is None:
                raise ValueError(f"unexpected indented line: {raw!r}")
            sub = raw.strip()
            if ":" not in sub:
                raise ValueError(f"invalid metadata entry: {raw!r}")
            k, v = sub.split(":", 1)
            nested = data[current_map]
            assert isinstance(nested, dict)
            nested[k.strip()] = v.strip().strip('"').strip("'")
            continue
        current_map = None
        if ":" not in raw:
            raise ValueError(f"invalid YAML line: {raw!r}")
        k, v = raw.split(":", 1)
        key = k.strip()
        val = v.strip()
        if not val:
            data[key] = {}
            current_map = key
        else:
            data[key] = val.strip('"').strip("'")
    body = "\n".join(lines[end_idx + 1 :])
    return data, body


def validate_skill_dir(skill_dir: Path, known_skills: set[str]) -> list[str]:
    errs: list[str] = []
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return [f"{skill_dir.name}: missing SKILL.md"]
    text = skill_md.read_text(encoding="utf-8")
    line_count = len(text.splitlines())
    if line_count > MAX_SKILL_LINES:
        errs.append(f"{skill_dir.name}: SKILL.md has {line_count} lines (budget <= {MAX_SKILL_LINES})")
    try:
        fm, body = parse_frontmatter(text)
    except ValueError as exc:
        return [f"{skill_dir.name}: {exc}"]

    extra = set(fm) - ALLOWED_KEYS
    if extra:
        errs.append(f"{skill_dir.name}: unexpected frontmatter keys: {sorted(extra)}")
    name = fm.get("name")
    desc = fm.get("description")
    if not isinstance(name, str) or not NAME_RE.match(name) or len(name) > 64:
        errs.append(f"{skill_dir.name}: invalid name {name!r}")
    elif name != skill_dir.name:
        errs.append(f"{skill_dir.name}: frontmatter name {name!r} != directory name {skill_dir.name!r}")
    if not isinstance(desc, str) or not desc.strip() or len(desc) > 1024:
        errs.append(f"{skill_dir.name}: description must be 1..1024 chars")
    if not body.strip():
        errs.append(f"{skill_dir.name}: SKILL.md body is empty")

    # Validate optional sibling dependency metadata (metadata.requires).
    meta = fm.get("metadata")
    if isinstance(meta, dict):
        req = meta.get("requires")
        if isinstance(req, str) and req.strip():
            for dep in (x.strip() for x in req.split(",") if x.strip()):
                if dep not in known_skills:
                    errs.append(f"{skill_dir.name}: metadata.requires references unknown sibling skill {dep!r}")
    if "scripts/dre.py" in body and skill_dir.name != "dre":
        if not (isinstance(meta, dict) and "dre" in str(meta.get("requires", "")).split(",")):
            errs.append(f"{skill_dir.name}: references scripts/dre.py but lacks metadata.requires: \"dre\"")

    for target in LINK_RE.findall(body):
        if target.startswith(("http://", "https://", "mailto:")):
            continue
        resolved = (skill_dir / target).resolve()
        if not resolved.exists():
            errs.append(f"{skill_dir.name}: broken relative link {target!r}")
    return errs


def validate_claude_manifests(root: Path) -> list[str]:
    errs: list[str] = []
    plugin_path = root / ".claude-plugin" / "plugin.json"
    market_path = root / ".claude-plugin" / "marketplace.json"
    if not plugin_path.is_file():
        return ["missing .claude-plugin/plugin.json"]
    if not market_path.is_file():
        return ["missing .claude-plugin/marketplace.json"]

    plugin = json.loads(plugin_path.read_text(encoding="utf-8"))
    for key in ("name", "version", "description", "skills"):
        if key not in plugin or not plugin[key]:
            errs.append(f"plugin.json: missing or empty {key!r}")
    skills = plugin.get("skills")
    if not isinstance(skills, list) or not all(isinstance(s, str) for s in skills):
        errs.append("plugin.json: 'skills' must be an array of string paths")
    else:
        for raw in skills:
            if not raw.startswith("./"):
                errs.append(f"plugin.json: skill path must start with './': {raw!r}")
                continue
            target = (root / raw).resolve()
            if root.resolve() not in target.parents and target != root.resolve():
                errs.append(f"plugin.json: skill path escapes plugin root: {raw!r}")
            elif not target.is_dir() or not (target / "SKILL.md").is_file():
                errs.append(f"plugin.json: skill directory missing SKILL.md: {raw!r}")

    market = json.loads(market_path.read_text(encoding="utf-8"))
    if not market.get("name"):
        errs.append("marketplace.json: missing 'name'")
    if not isinstance(market.get("owner"), dict) or not market["owner"].get("name"):
        errs.append("marketplace.json: missing owner.name")
    plugins = market.get("plugins")
    if not isinstance(plugins, list) or not plugins:
        errs.append("marketplace.json: 'plugins' must be a non-empty array")
    else:
        for idx, entry in enumerate(plugins):
            if not isinstance(entry, dict):
                errs.append(f"marketplace.json: plugins[{idx}] must be an object")
                continue
            for key in ("name", "source"):
                if not entry.get(key):
                    errs.append(f"marketplace.json: plugins[{idx}] missing {key!r}")
            # Avoid Claude Code conflicting-manifests error when plugin.json already declares skills.
            if entry.get("source") == "./" and "skills" in entry and entry.get("strict", True) is not False:
                errs.append(
                    f"marketplace.json: plugins[{idx}] defines 'skills' alongside root plugin.json without strict=false"
                )
    return errs


def main() -> int:
    skills_root = ROOT / "skills"
    dirs = sorted(p for p in skills_root.iterdir() if p.is_dir())
    if not dirs:
        print("FAIL: no skill directories found under skills/")
        return 1
    known_skills = {d.name for d in dirs}
    all_errs: list[str] = []
    for d in dirs:
        errs = validate_skill_dir(d, known_skills)
        if errs:
            all_errs.extend(errs)
        else:
            lines = len((d / "SKILL.md").read_text(encoding="utf-8").splitlines())
            print(f"OK: {d.name} ({lines} lines, frontmatter + deps + links valid)")
    manifest_errs = validate_claude_manifests(ROOT)
    if manifest_errs:
        all_errs.extend(manifest_errs)
    else:
        print("OK: .claude-plugin/plugin.json + marketplace.json valid")
    if all_errs:
        for e in all_errs:
            print(f"FAIL: {e}")
        return 1
    print(f"Validated {len(dirs)} skill(s) and Claude plugin manifests cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
