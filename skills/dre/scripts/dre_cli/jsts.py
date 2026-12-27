"""First-class JS/TS static analysis: comment-safe lexing, import firewall, hotspots, stack & export discovery."""
from __future__ import annotations

import json
import posixpath
import re
from pathlib import Path
from typing import Any

CONTROL_KEYWORDS = {"if", "for", "while", "switch", "catch", "with", "else", "try", "do", "return", "throw", "typeof", "delete"}
STR_LIT = r"""(?:'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|`(?:\\.|[^`\\])*`)"""
STR_EXPR_RE = re.compile(rf"^\s*{STR_LIT}(?:\s*\+\s*{STR_LIT})*\s*$")
SINGLE_STR_RE = re.compile(STR_LIT)

ESM_FROM_RE = re.compile(
    r"""\b(?:import|export)\s+(?:type\s+)?([^;]*?\s+from\s+)(""" + STR_LIT + r""")""",
    re.MULTILINE,
)
ESM_SIDE_EFFECT_RE = re.compile(r"""^\s*import\s+(""" + STR_LIT + r""")""", re.MULTILINE)
CJS_REQUIRE_RE = re.compile(r"""(?<!\.)\brequire\s*\(([^)]*)\)""")
MOD_REQUIRE_RE = re.compile(r"""\b(?:module|createRequire\([^)]*\))\s*\.\s*require\s*\(([^)]*)\)""")
DYNAMIC_IMPORT_RE = re.compile(r"""\bimport\s*\(([^)]*)\)""")
REQUIRE_ALIAS_RE = re.compile(r"""\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:module\.)?require\b""")
CREATE_REQ_ALIAS_RE = re.compile(r"""\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*createRequire\s*\([^)]*\)""")
EVAL_CALL_RE = re.compile(r"""(?<!\.)\beval\s*\(|new\s+Function\s*\(""")
CONST_STR_BIND_RE = re.compile(rf"""\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*({STR_LIT}(?:\s*\+\s*{STR_LIT})*)\s*;?""")

FUNC_DECL_RE = re.compile(r"""\b(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)?\s*\(""")
ARROW_DECL_RE = re.compile(r"""\b(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*(?::[^=]+)?=>\s*\{""")
METHOD_DECL_RE = re.compile(r"""^\s*(?:public|private|protected|static|async|get|set|\s)*([A-Za-z_$][\w$]*)\s*\([^;]*\)\s*(?::[^{;]+)?\{""")
NEST_KW_RE = re.compile(r"""\b(if|for|while|switch|try|catch|with)\b""")
BRANCH_RE = re.compile(r"""\b(if|else\s+if|for|while|case|catch)\b|&&|\|\||\?\?|\?(?![.?])""")

EXPORT_NAMED_RE = re.compile(r"""\bexport\s+(?:async\s+)?(?:function\*?|const|let|var|class)\s+([A-Za-z_$][\w$]*)""")
EXPORT_LIST_RE = re.compile(r"""\bexport\s*\{([^}]+)\}""")
EXPORT_DEFAULT_RE = re.compile(r"""\bexport\s+default\b""")
CJS_EXPORT_PROP_RE = re.compile(r"""\b(?:module\.)?exports\.([A-Za-z_$][\w$]*)\s*=""")
CJS_EXPORT_OBJ_RE = re.compile(r"""\bmodule\.exports\s*=\s*\{([^}]+)\}""")


def strip_js_comments(text: str, *, blank_strings: bool = False) -> str:
    """Strip // and /* */ comments while preserving line numbers and string literals."""
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            i += 2
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
        elif ch == "/" and nxt == "*":
            out.extend("  ")
            i += 2
            while i < n and not (text[i] == "*" and i + 1 < n and text[i + 1] == "/"):
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            if i < n:
                out.extend("  ")
                i += 2
        elif ch in ("'", '"', "`"):
            quote = ch
            out.append(" " if blank_strings else ch)
            i += 1
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    out.append(" " if blank_strings else c)
                    nxt_c = text[i + 1]
                    out.append("\n" if nxt_c == "\n" else (" " if blank_strings else nxt_c))
                    i += 2
                    continue
                if c == quote:
                    out.append(" " if blank_strings else c)
                    i += 1
                    break
                out.append("\n" if c == "\n" else (" " if blank_strings else c))
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _eval_js_str_expr(expr: str, consts: dict[str, str]) -> str | None:
    parts = [p.strip() for p in expr.split("+")]
    if not parts:
        return None
    buf: list[str] = []
    for part in parts:
        if len(part) >= 2 and part[0] == part[-1] and part[0] in ("'", '"', "`"):
            if part[0] == "`" and "${" in part:
                return None
            buf.append(part[1:-1])
        elif part in consts:
            buf.append(consts[part])
        else:
            return None
    return "".join(buf)


def _strip_js_ext(path_str: str) -> str:
    return re.sub(r"\.(?:[cm]?js|tsx?|jsx)$", "", path_str)


def _matches_js_specifier(
    spec: str,
    rel_file: str,
    forbidden_mods: list[str],
    old_paths: list[str],
) -> str | None:
    norm_spec = spec.replace("\\", "/").strip()
    if not norm_spec:
        return None
    candidates = [norm_spec, _strip_js_ext(norm_spec)]
    if norm_spec.startswith("."):
        base_dir = posixpath.dirname(rel_file.replace("\\", "/"))
        resolved = posixpath.normpath(posixpath.join(base_dir, norm_spec))
        candidates.extend([resolved, _strip_js_ext(resolved)])

    for op in old_paths:
        op_norm = op.replace("\\", "/").rstrip("/")
        op_stem = _strip_js_ext(op_norm)
        for cand in candidates:
            if not op_norm:
                continue
            if cand == op_norm or cand.startswith(op_norm + "/") or cand == op_stem:
                return op
            if op_norm.endswith("/" + cand.lstrip("./")) and cand.startswith("."):
                return op
    for fm in forbidden_mods:
        fm_norm = fm.replace("\\", "/").replace(".", "/").strip("/")
        fm_dot = fm.strip(".")
        if not fm_norm:
            continue
        for cand in candidates:
            c_no_lead = cand.lstrip("./")
            segs = [s for s in c_no_lead.split("/") if s and s != ".."]
            if (
                cand == fm_dot
                or cand == fm_norm
                or c_no_lead.startswith(fm_norm + "/")
                or fm_norm in segs
                or fm_dot in segs
            ):
                return fm
    return None


def _collect_js_consts(code: str) -> dict[str, str]:
    consts: dict[str, str] = {}
    for m in CONST_STR_BIND_RE.finditer(code):
        val = _eval_js_str_expr(m.group(2), consts)
        if val is not None:
            consts[m.group(1)] = val
    return consts


def _check_spec_match(
    errs: list[str],
    rel: str,
    lineno: int,
    kind: str,
    spec: str,
    forbidden_mods: list[str],
    old_paths: list[str],
) -> None:
    hit = _matches_js_specifier(spec, rel, forbidden_mods, old_paths)
    if hit:
        errs.append(f"{rel}:{lineno}: JS/TS {kind} targets forbidden {spec!r} (matches {hit!r})")


def _check_call_arg(
    errs: list[str],
    code: str,
    m: re.Match[str],
    rel: str,
    kind: str,
    consts: dict[str, str],
    forbidden_mods: list[str],
    old_paths: list[str],
    allow_dynamic: bool,
) -> None:
    arg = m.group(1).strip()
    lineno = _line_of(code, m.start())
    val = _eval_js_str_expr(arg, consts)
    if val is not None:
        _check_spec_match(errs, rel, lineno, kind, val, forbidden_mods, old_paths)
    elif not allow_dynamic:
        errs.append(f"{rel}:{lineno}: JS/TS {kind}({arg[:40]!r}) with non-literal argument blocked (bypass risk)")


def js_firewall_errors(
    rel: str,
    text: str,
    forbidden_mods: list[str],
    old_paths: list[str],
    allow_dynamic: bool,
) -> list[str]:
    """Static JS/TS import firewall covering ESM, CJS require, dynamic import(), and eval/Function."""
    code = strip_js_comments(text)
    consts = _collect_js_consts(code)
    errs: list[str] = []

    for m in ESM_FROM_RE.finditer(code):
        val = _eval_js_str_expr(m.group(2), consts)
        if val is not None:
            _check_spec_match(errs, rel, _line_of(code, m.start()), "ESM import/export", val, forbidden_mods, old_paths)
    for m in ESM_SIDE_EFFECT_RE.finditer(code):
        val = _eval_js_str_expr(m.group(1), consts)
        if val is not None:
            _check_spec_match(errs, rel, _line_of(code, m.start()), "ESM side-effect import", val, forbidden_mods, old_paths)

    req_aliases = {m.group(1) for m in REQUIRE_ALIAS_RE.finditer(code)}
    req_aliases.update(m.group(1) for m in CREATE_REQ_ALIAS_RE.finditer(code))
    for m in CJS_REQUIRE_RE.finditer(code):
        _check_call_arg(errs, code, m, rel, "require", consts, forbidden_mods, old_paths, allow_dynamic)
    for m in MOD_REQUIRE_RE.finditer(code):
        _check_call_arg(errs, code, m, rel, "module.require", consts, forbidden_mods, old_paths, allow_dynamic)
    for alias in sorted(req_aliases):
        alias_rx = re.compile(rf"(?<!\.)\b{re.escape(alias)}\s*\(([^)]*)\)")
        for m in alias_rx.finditer(code):
            _check_call_arg(errs, code, m, rel, f"aliased require ({alias})", consts, forbidden_mods, old_paths, allow_dynamic)
    for m in DYNAMIC_IMPORT_RE.finditer(code):
        _check_call_arg(errs, code, m, rel, "dynamic import", consts, forbidden_mods, old_paths, allow_dynamic)
    if not allow_dynamic:
        for m in EVAL_CALL_RE.finditer(code):
            errs.append(f"{rel}:{_line_of(code, m.start())}: JS/TS {m.group(0).strip()} blocked as potential firewall bypass")
    # Deduplicate preserving order (e.g. side-effect vs from overlap).
    return list(dict.fromkeys(errs))


def _find_matching_brace(code: str, open_idx: int) -> int:
    depth = 0
    for i in range(open_idx, len(code)):
        if code[i] == "{":
            depth += 1
        elif code[i] == "}":
            depth -= 1
            if depth == 0:
                return i
    return len(code) - 1


def _js_body_metrics(body: str) -> tuple[int, int]:
    depth = 0
    max_depth = 0
    for line in body.splitlines():
        opens = line.count("{")
        closes = line.count("}")
        if NEST_KW_RE.search(line) and opens > 0:
            depth += opens
            max_depth = max(max_depth, depth)
            depth = max(0, depth - closes)
        else:
            depth = max(0, depth + opens - closes)
    branches = len(BRANCH_RE.findall(body))
    return max_depth, branches


def _extract_js_fn_starts(code_no_str: str) -> list[tuple[str, int, int]]:
    found: list[tuple[str, int, int]] = []
    seen_braces: set[int] = set()
    for m in FUNC_DECL_RE.finditer(code_no_str):
        brace = code_no_str.find("{", m.end())
        if brace != -1 and brace not in seen_braces:
            seen_braces.add(brace)
            found.append((m.group(1) or "<anonymous>", m.start(), brace))
    for m in ARROW_DECL_RE.finditer(code_no_str):
        brace = m.end() - 1
        if brace not in seen_braces:
            seen_braces.add(brace)
            found.append((m.group(1), m.start(), brace))
    for m in METHOD_DECL_RE.finditer(code_no_str):
        name = m.group(1)
        if name in CONTROL_KEYWORDS or name in ("function", "export", "const", "let", "var"):
            continue
        brace = m.end() - 1
        if brace not in seen_braces:
            seen_braces.add(brace)
            found.append((name, m.start(), brace))
    return sorted(found, key=lambda item: item[1])


def js_hotspots(rel: str, text: str) -> list[dict[str, Any]]:
    """Detect long, deeply nested, or branchy JS/TS functions/methods/arrow functions."""
    code = strip_js_comments(text, blank_strings=True)
    hotspots: list[dict[str, Any]] = []
    for name, start_idx, open_brace in _extract_js_fn_starts(code):
        close_brace = _find_matching_brace(code, open_brace)
        start_line = _line_of(code, start_idx)
        end_line = _line_of(code, close_brace)
        length = max(1, end_line - start_line + 1)
        body = code[open_brace : close_brace + 1]
        nesting, branches = _js_body_metrics(body)
        if length >= 25 or nesting >= 3 or branches >= 6:
            hotspots.append({
                "kind": "function",
                "source": f"code:{rel}:{start_line}",
                "name": name,
                "lines": length,
                "max_nesting": nesting,
                "branches": branches,
            })
    return hotspots


def detect_js_stack(root: Path, counts: dict[str, int]) -> dict[str, Any]:
    """Read package.json, tsconfig.json, and lockfiles to detect JS/TS runner and module system."""
    hints: list[str] = []
    module_system: str | None = None
    pkg_manager: str | None = None
    has_ts = counts.get("typescript", 0) > 0 or (root / "tsconfig.json").is_file()

    for lock, mgr in (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"), ("bun.lockb", "bun"), ("bun.lock", "bun"), ("package-lock.json", "npm")):
        if (root / lock).is_file():
            pkg_manager = mgr
            break

    pkg_path = root / "package.json"
    if pkg_path.is_file():
        try:
            pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pkg = {}
        module_system = "esm" if pkg.get("type") == "module" else "commonjs"
        deps = {**(pkg.get("dependencies") or {}), **(pkg.get("devDependencies") or {})}
        scripts = pkg.get("scripts") or {}
        test_script = str(scripts.get("test", ""))
        if "typescript" in deps:
            has_ts = True
        for runner in ("vitest", "jest", "mocha", "ava"):
            if runner in deps or runner in test_script:
                hints.append(runner)
        if "bun test" in test_script or pkg_manager == "bun":
            hints.append("bun test")
        if "node --test" in test_script:
            hints.append("node --test")
        if test_script and "no test specified" not in test_script:
            hints.append(f"{pkg_manager or 'npm'} test")
    elif counts.get("javascript", 0) > 0 or counts.get("typescript", 0) > 0:
        hints.append("node --test")

    if not hints and (counts.get("javascript", 0) > 0 or counts.get("typescript", 0) > 0):
        hints.append("node --test")
    return {
        "has_typescript": has_ts,
        "module_system": module_system,
        "package_manager": pkg_manager,
        "test_runner_hints": list(dict.fromkeys(hints)),
    }


def discover_js_exports(path: Path) -> list[str]:
    """Best-effort export discovery for JS/TS starter harnesses."""
    try:
        code = strip_js_comments(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, OSError):
        return []
    names: list[str] = []
    names.extend(m.group(1) for m in EXPORT_NAMED_RE.finditer(code))
    for m in EXPORT_LIST_RE.finditer(code):
        for part in m.group(1).split(","):
            tok = part.strip().split(" as ")[-1].strip()
            if re.match(r"^[A-Za-z_$][\w$]*$", tok):
                names.append(tok)
    if EXPORT_DEFAULT_RE.search(code):
        names.append("default")
    names.extend(m.group(1) for m in CJS_EXPORT_PROP_RE.finditer(code))
    for m in CJS_EXPORT_OBJ_RE.finditer(code):
        for part in m.group(1).split(","):
            tok = part.strip().split(":")[0].strip()
            if re.match(r"^[A-Za-z_$][\w$]*$", tok):
                names.append(tok)
    return list(dict.fromkeys(names))
