#!/usr/bin/env python3
"""Static API check of the mod scripts and the lines the patches add, against this game's own scripts and bindings.

This is not a compiler and the engine remains the only proof that the scripts compile. It checks imports, identifiers,
argument counts, const rules and type_check's type rules, resolves every `receiver.Member` and `Namespace::Name` of the mod
through api_model, and every call to a signature through call_check. What is proven wrong fails; what cannot be proven needs
a reviewed entry in api_reviews.json, and a reviewed call is still reported as unresolved, not as validated.
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import re
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import api_model  # noqa: E402
import call_check  # noqa: E402
import check_cache  # noqa: E402
import local_folders  # noqa: E402
import mechanism_catalog  # noqa: E402
import patcher  # noqa: E402
import prepare_game  # noqa: E402
import type_check  # noqa: E402
from common import ROOT, has_reparse_point, load_profiles, overlaps, read_json, safe_rmtree, sha256_of  # noqa: E402
from install_profile import EXE, SCRIPT_DIR, detect  # noqa: E402
from script_lint import balance_problems, module_path, strip_code, syntax_problems  # noqa: E402

MOD = ROOT / "mod"
IDENT = re.compile(r"[A-Za-z_]\w*")
KEYWORDS = set("""
if else for while do switch case default break continue return class struct enum namespace import event void bool int
int8 int16 int32 int64 uint uint8 uint16 uint32 uint64 float double const static override final default private
protected public property nullptr null true false this auto delegate mixin out in inout is not and or cast typedef
UFUNCTION UPROPERTY UCLASS USTRUCT Cast TArray TMap TSet TSubclassOf TSoftObjectPtr TPerPlayer TOptional FString FName
FText FVector FRotator FLinearColor FVector2D FQuat FTransform FHitResult FKey FGeometry FKeyEvent FEventReply FTimerHandle
""".split())
NOT_A_TYPE = {"return", "else", "case", "import", "delete", "new", "is", "not", "and", "or", "in", "out", "inout", "namespace", "class", "struct", "enum", "default", "event"}
STRING_RE = re.compile(rb"[\x20-\x7e]{3,}")
ENUM_PAIR = re.compile(rb"\bE[A-Z]\w+::\w+")
REVIEWS = Path(__file__).resolve().parent / "api_reviews.json"
EDITOR_SCRIPTS = f"{SCRIPT_DIR}/Editor/"


@dataclass
class Universe:
    native_types: set[str] = field(default_factory=set)
    native_ids: set[str] = field(default_factory=set)
    script_symbols: dict[str, set[str]] = field(default_factory=dict)
    script_ids: set[str] = field(default_factory=set)
    namespaces: dict[str, set[str]] = field(default_factory=dict)
    functions: dict[str, set[tuple[int, int]]] = field(default_factory=dict)
    imports: dict[str, set[str]] = field(default_factory=dict)


def split_params(text: str) -> list[str]:
    parts, depth, current = [], 0, []
    for char in text:
        if char in "(<[":
            depth += 1
        elif char in ")>]":
            depth -= 1
        if char == "," and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    tail = "".join(current).strip()
    if tail or parts:
        parts.append(tail)
    return [part for part in parts if part.strip()]


def arity(params: str) -> tuple[int, int]:
    items = split_params(params)
    required = sum(1 for item in items if "=" not in item)
    return required, len(items)


def read_native(script_dir: Path, exe: Path | None) -> tuple[set[str], set[str], dict[str, set[tuple[int, int]]]]:
    """Native types, identifiers and call shapes, for the identifier and argument-count checks."""
    types: set[str] = set()
    ids: set[str] = set()
    signatures: dict[str, set[tuple[int, int]]] = {}
    for name in ("Binds.Cache", "Binds.Cache.Headers"):
        strings = [m.decode() for m in STRING_RE.findall((script_dir / name).read_bytes())]
        for current, following in zip(strings, strings[1:]):
            if following.startswith("/Script/") and re.fullmatch(r"[A-Z]\w+", current):
                types.add(current)
        for index, text in enumerate(strings):
            if text.startswith("/Script/"):
                stem = text.rsplit(".", 1)[-1]
                types.add(stem if re.match(r"E[A-Z]", stem) else "F" + stem)
            ids.update(IDENT.findall(text))
            call = re.match(r"^(?:const\s+)?[\w<>,:& *]+?\s(\w+)\((.*)\)(?:\s*const)?$", text)
            if call:
                low, high = arity(call.group(2))
                signatures.setdefault(call.group(1), set()).add((max(low - 1, 0), high))
    if exe is not None and exe.is_file():
        for match in ENUM_PAIR.findall(exe.read_bytes()):
            enum, _, member = match.decode().partition("::")
            types.add(enum)
            ids.update((enum, member))
    ids.update(types)
    return types, ids, signatures


def top_level(code: str) -> tuple[str, list[tuple[str, str]]]:
    """Text outside every brace, and (namespace name, body) pairs."""
    outside, depth, namespaces, index = [], 0, [], 0
    while index < len(code):
        char = code[index]
        if char == "{":
            if depth == 0:
                header = "".join(outside[-80:])
                found = re.search(r"\bnamespace\s+(\w+)\s*$", header)
                end, level = index, 0
                while end < len(code):
                    level += {"{": 1, "}": -1}.get(code[end], 0)
                    if level == 0:
                        break
                    end += 1
                if found:
                    namespaces.append((found.group(1), code[index + 1:end]))
            depth += 1
        elif char == "}":
            depth -= 1
        elif depth == 0:
            outside.append(char)
        index += 1
    return "".join(outside), namespaces


Shapes = dict[str, set[tuple[int, int]]]


def declared_names(code: str) -> tuple[set[str], dict[str, set[str]], Shapes]:
    outside, namespaces = top_level(code)
    names = set(re.findall(r"\b(?:class|struct|enum)\s+(\w+)", outside))
    names |= set(re.findall(r"\bevent\s+void\s+(\w+)", outside))
    names |= set(re.findall(r"\bnamespace\s+(\w+)", outside))
    functions: Shapes = {}
    for match in re.finditer(r"(?<![\w.])(?:[\w<>,:&*]+\s+)(\w+)\s*\(([^()]*)\)", outside):
        if match.group(1) not in KEYWORDS:
            names.add(match.group(1))
            functions.setdefault(match.group(1), set()).add(arity(match.group(2)))
    for match in re.finditer(r"\bconst\s+[\w<>:]+\s+(\w+)\s*[=(]", outside):
        names.add(match.group(1))
    members: dict[str, set[str]] = {}
    for namespace, body in namespaces:
        found = set(re.findall(r"(?<![\w.])(?:[\w<>,:&*]+\s+)(\w+)\s*\(", body)) | set(re.findall(r"\bconst\s+[\w<>:]+\s+(\w+)\s*=", body))
        members.setdefault(namespace, set()).update(found)
    return names, members, functions


def closing(code: str, start: int) -> int:
    """Index after the parenthesis that closes the one opened just before `start`."""
    depth, index = 1, start
    while index < len(code) and depth:
        depth += {"(": 1, ")": -1}.get(code[index], 0)
        index += 1
    return index


def argument_counts(text: str) -> set[int]:
    """Possible counts of a call's arguments: strings are blanked, so an argument that is only a string leaves nothing but spaces."""
    if not text:
        return {0}
    if not text.strip():
        return {0, 1}
    depth = commas = 0
    for char in text:
        depth += {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}.get(char, 0)
        commas += char == "," and depth == 0
    return {commas + 1}


def own_shapes(code: str) -> Shapes:
    """Every function with a body in the file: globals, namespace members and class methods, all reachable without a qualifier."""
    shapes: Shapes = {}
    for match in re.finditer(r"[\w>&*]\s+(\w+)\s*\(", code):
        if match.group(1) in KEYWORDS:
            continue
        end = closing(code, match.end())
        if re.match(r"\)(?:\s+\w+)*\s*\{", code[end - 1:end + 80]):
            shapes.setdefault(match.group(1), set()).add(arity(code[match.end():end - 1]))
    return shapes


def add_to_universe(universe: Universe, rel: str, text: str) -> None:
    code = cached_strip(text)
    # An unqualified call never reaches another file's namespace, so only global functions are candidates everywhere.
    names, members, functions = declared_names(code)
    for name in names:
        universe.script_symbols.setdefault(name, set()).add(rel.lower())
    for namespace, found in members.items():
        universe.namespaces.setdefault(namespace, set()).update(found)
    for name, shapes in functions.items():
        universe.functions.setdefault(name, set()).update(shapes)
    universe.script_ids.update(IDENT.findall(code))
    universe.imports[rel.lower()] = imports_of(text)


def build_universe(game: Path, own_modules: dict[str, str]) -> Universe:
    """Every module contributes by union alone, so the originals' share is cached and the mod's added to it."""
    originals = {}
    for path in (game / SCRIPT_DIR).rglob("*.as"):
        rel = path.relative_to(game).as_posix()
        if rel not in own_modules:
            originals[rel] = path.read_text(encoding="utf-8", errors="replace")
    key = check_cache.key("universe", native_key(game), check_cache.text_digest(originals))
    universe = check_cache.load("universe", key, game)
    if universe is None:
        universe = Universe()
        universe.native_types, universe.native_ids, signatures = read_native(game / SCRIPT_DIR, game / EXE)
        universe.functions = signatures
        for rel, text in originals.items():
            add_to_universe(universe, rel, text)
        check_cache.store("universe", key, game, universe)
    for rel, text in own_modules.items():
        add_to_universe(universe, rel, text)
    save_strips()
    return universe


def local_names(code: str) -> set[str]:
    declared = set()
    for match in re.finditer(r"([\w>&\]]+)\s+(\w+)\s*(?=[=;,)(\[:])", code):
        if match.group(1) not in NOT_A_TYPE:
            declared.add(match.group(2))
    for match in re.finditer(r"\b(?:class|struct|enum|namespace)\s+(\w+)", code):
        declared.add(match.group(1))
    for body in re.findall(r"\benum\s+\w+\s*\{([^}]*)\}", code):
        declared.update(IDENT.findall(body))
    return declared


def imports_of(text: str) -> set[str]:
    """Module paths, lower-cased: module names are matched without regard to case."""
    return {module_path(m).lower() for m in re.findall(r"^import\s+([\w.]+)\s*;", text, re.M)}


def visible_modules(direct: set[str], universe: Universe) -> set[str]:
    """Imports are transitive in this game's scripts: originals use types only their imports import."""
    seen: set[str] = set()
    pending = list(direct)
    while pending:
        module = pending.pop()
        if module not in seen:
            seen.add(module)
            pending.extend(universe.imports.get(module, ()))
    return seen


def check_code(rel: str, code: str, imported: set[str], universe: Universe, own_code: str | None = None) -> list[str]:
    """Problems for the identifiers in `code`; `own_code` is the whole module, used for local declarations."""
    problems: list[str] = []
    scope = own_code if own_code is not None else code
    in_file, _, in_file_functions = declared_names(scope)
    own_functions = own_shapes(scope)
    locals_ = local_names(scope) | in_file
    reported: set[tuple[str, str]] = set()
    imported = visible_modules(imported, universe)

    def report(kind: str, message: str) -> None:
        if (kind, message) not in reported:
            reported.add((kind, message))
            problems.append(f"{rel}: {message}")

    for match in IDENT.finditer(code):
        name = match.group(0)
        before = code[max(0, match.start() - 2):match.start()]
        after = code[match.end():match.end() + 2]
        if name in KEYWORDS or before.endswith("."):
            continue
        if before == "::":
            qualifier = re.search(r"(\w+)::$", code[:match.start()])
            namespace = qualifier.group(1) if qualifier else None
            if name != "StaticClass" and namespace in universe.namespaces and name not in universe.namespaces[namespace] and name not in universe.native_ids:
                report("member", f"{namespace}::{name} is not declared in any script namespace {namespace}")
            continue
        if name in locals_:
            continue
        modules = universe.script_symbols.get(name)
        is_native_type = name in universe.native_types
        if modules and not is_native_type:
            if not (modules & imported):
                report("import", f"{name} is declared in {sorted(modules)[0].removeprefix(SCRIPT_DIR + '/')} but that module is not imported")
            continue
        if modules or is_native_type or name in universe.native_ids or name in universe.script_ids:
            continue
        report("unknown", f"{name} is not a native binding or a script identifier")
        if after.startswith("("):
            continue

    for match in re.finditer(r"(?<![\w.:])(\w+)\s*\(", code):
        name = match.group(1)
        shapes = universe.functions.get(name, set()) | in_file_functions.get(name, set()) | own_functions.get(name, set())
        if not shapes or name in KEYWORDS or name in universe.native_types:
            continue
        counts = argument_counts(code[match.end():closing(code, match.end()) - 1])
        if not any(low <= count <= high for count in counts for low, high in shapes):
            report("arity", f"{name}() called with {max(counts)} argument(s); declarations take {sorted(shapes)}")
    return problems


def added_lines(diff: str) -> set[int]:
    """Line numbers, in the patched file, of the lines a patch adds."""
    lines: set[int] = set()
    for hunk in patcher.parse(diff):
        number = hunk.new_start
        for line in hunk.lines:
            if line[:1] == "+":
                lines.add(number)
            if line[:1] in "+ ":
                number += 1
    return lines


def manifest_patches(game: Path) -> list[dict]:
    return prepare_game.load_manifest(game)["patches"]


def patched_sources(game: Path) -> dict[str, str]:
    """The originals the manifest patches, with their patches applied."""
    found = {}
    for entry in manifest_patches(game):
        original, _ = patcher.decode_script((game / entry["path"]).read_bytes())
        found[entry["path"]] = patcher.apply(original, (MOD / entry["patch"]).read_text(encoding="utf-8"))
    return found


def final_sources(game: Path, modules: dict[str, str], patched: dict[str, str] | None = None) -> tuple[dict[str, str], dict[str, set[int]]]:
    """Every script as the engine compiles it (originals, patched originals, mod modules) and the lines each patch adds."""
    sources = {p.relative_to(game).as_posix(): p.read_text(encoding="utf-8", errors="replace") for p in (game / SCRIPT_DIR).rglob("*.as")}
    sources.update(patched_sources(game) if patched is None else patched)
    added = {entry["path"]: added_lines((MOD / entry["patch"]).read_text(encoding="utf-8"))
             for entry in manifest_patches(game)}
    sources.update(modules)
    return sources, added


@functools.lru_cache(maxsize=8)
def _file_digest(path: str, size: int, mtime: int) -> str:
    return sha256_of(Path(path))


def file_digest(path: Path) -> str:
    if not path.is_file():
        return "-"
    info = path.stat()
    return _file_digest(str(path), info.st_size, info.st_mtime_ns)


@functools.lru_cache(maxsize=1)
def main_executable() -> Path:
    return Path(local_folders.folders()["game"]) / EXE


def parents_executable(game: Path) -> Path | None:
    """The main version's executable for one that EA's protection may have encrypted on disk; native class parents are the same in every version."""
    if not (game / EXE).is_file() or not main_executable().is_file():
        return None
    with open(game / EXE, "rb") as handle:
        return main_executable() if b".ooa\0" in handle.read(4096) else None


def native_key(game: Path) -> str:
    """The shipping bindings and executables every native lookup is read from."""
    parents = parents_executable(game)
    return check_cache.key("native", *(file_digest(game / SCRIPT_DIR / name) for name in ("Binds.Cache", "Binds.Cache.Headers")),
                           file_digest(game / EXE), *([file_digest(parents)] if parents else []))


def model_native(game: Path) -> api_model.Native:
    key = check_cache.key("model native", native_key(game))
    native = check_cache.load("native", key, game)
    if native is None:
        native = api_model.read_native(game / SCRIPT_DIR, game / EXE)
        parents = parents_executable(game)
        if parents and not native.parents:
            native.parents = api_model.Executable(parents).parents({name for name in native.types if name[:1] in "AU"})
        check_cache.store("native", key, game, native)
    return native


_strips: dict[bytes, str] | None = None
_strips_used: set[bytes] = set()
_strips_added = False


def cached_strip(text: str) -> str:
    """strip_code is a pure function of the text; its results persist by content."""
    global _strips, _strips_added
    if _strips is None:
        _strips = check_cache.load("strip", check_cache.key("strip"), ROOT) or {}
    digest = hashlib.sha256(text.encode("utf-8", "surrogatepass")).digest()
    _strips_used.add(digest)
    found = _strips.get(digest)
    if found is None:
        found = _strips[digest] = strip_code(text)
        _strips_added = True
    return found


def save_strips() -> None:
    global _strips_added
    if _strips_added and _strips is not None:
        check_cache.store("strip", check_cache.key("strip"), ROOT, {d: _strips[d] for d in _strips_used if d in _strips})
        _strips_added = False


def evidence_key(game: Path, sources: dict[str, str], modules: dict[str, str], added: dict[str, set[int]]) -> str:
    """Everything the evidence of the originals depends on: bindings, every original as compiled, the lines patches
    add, and the declarations of the mod modules (never their bodies: analysis reads only the unit it analyzes)."""
    declarations = api_model.Model(api_model.Native(), dict(sorted(modules.items())), cached_strip)
    shape = repr((sorted(declarations.types.items()), sorted(declarations.namespaces.items())))
    return check_cache.key("evidence", native_key(game), check_cache.text_digest({r: t for r, t in sources.items() if r not in modules}),
                           json.dumps(sorted((rel, sorted(lines)) for rel, lines in added.items())), shape)


MODEL_STATE = ("learned", "observed", "observed_static", "observed_paths")


def build_model(game: Path, modules: dict[str, str], patched: dict[str, str] | None = None
                ) -> tuple[api_model.Model, dict[str, set[int]], dict[str, str]]:
    """The model of the final scripts, with what the shipping-compiled originals use recorded as evidence."""
    sources, added = final_sources(game, modules, patched)
    model = api_model.Model(model_native(game), sources, cached_strip)
    model.cache = (evidence_key(game, sources, modules, added), game)
    save_strips()
    state = check_cache.load("model", model.cache[0], game)
    if state is not None:
        for name in MODEL_STATE:
            setattr(model, name, state[name])
        return model, added, sources
    originals = [rel for rel in sources if rel not in modules and not rel.startswith(EDITOR_SCRIPTS)]
    model.learn_types(originals)
    evidence = []
    for rel in originals:
        lines = added.get(rel, set())
        evidence += [access for access in model.analyze(rel) if access.line not in lines]
    model.observe(evidence)
    check_cache.store("model", model.cache[0], game, {name: getattr(model, name) for name in MODEL_STATE})
    return model, added, sources


def mod_accesses(model: api_model.Model, modules: dict[str, str], added: dict[str, set[int]]) -> list[api_model.Access]:
    found = []
    for rel in modules:
        found += model.judge(model.analyze(rel))
    for rel, lines in added.items():
        found += [access for access in model.judge(model.analyze(rel)) if access.line in lines]
    return found


def call_resolver(model: api_model.Model, modules: dict[str, str], added: dict[str, set[int]]) -> call_check.Resolver:
    key, game = getattr(model, "cache", (None, None))
    state = check_cache.load("calls", key, game) if key else None
    if state is not None:
        resolver = call_check.Resolver(model)
        model.typed, resolver.evidence = state["typed"], state["evidence"]
        return resolver
    originals = {rel: added.get(rel, set()) for rel in model.units if rel not in modules and not rel.startswith(EDITOR_SCRIPTS)}
    resolver = call_check.resolver(model, originals)
    if key:
        check_cache.store("calls", key, game, {"typed": model.typed, "evidence": resolver.evidence})
    return resolver


def mod_calls(model: api_model.Model, modules: dict[str, str], added: dict[str, set[int]]) -> list[call_check.Call]:
    """Every call of the mod modules and of the lines the patches add, with its verdict."""
    resolver = call_resolver(model, modules, added)
    return [resolver.judge(call) for rel in [*modules, *added] for call in call_check.body_calls(model, rel)
            if rel in modules or call.line in added[rel]]


def reviewed_for_another_version(game: Path) -> bool:
    """The reviews are made on the manifest's main version; on another known one the bindings may prove a reviewed line by themselves."""
    main, digest = read_json(MOD / "manifest.json")["profile"], file_digest(game / SCRIPT_DIR / "Binds.Cache")
    return any(profile["id"] != main and profile["binds_sha256"] == digest for profile in load_profiles()["profiles"])


def call_problems(game: Path, calls: list[call_check.Call], reviews: list[dict], call_reviews: list[dict],
                  sources: dict[str, str]) -> list[str]:
    """An incompatible call fails. An unresolved one fails unless a review covers its source line: an entry of `calls`,
    or the member review of the same name on the same line."""
    texts = {rel.rsplit("/", 1)[-1]: text for rel, text in sources.items()}
    listed = {(r.get("module"), r.get("name"), r.get("source")): r for r in call_reviews}
    covered = {(r.get("module"), r.get("member"), r.get("source")) for r in reviews}
    used, problems = set(), []
    for call in calls:
        module = call.module.rsplit("/", 1)[-1]
        where = f"{call.module}:{call.line}: {call.text()}"
        if call.verdict == call_check.INCOMPATIBLE:
            problems.append(f"{where}: {call.detail}")
        elif call.verdict == call_check.UNRESOLVED:
            key = module, call.name, sources[call.module].split("\n")[call.line - 1].strip()
            if key in listed:
                used.add(key)
            elif key not in covered:
                problems.append(f"{where}: no signature is proven to take this call ({call.detail}); "
                                "review it and add it to the calls of api_reviews.json")
    for key, review in listed.items():
        if key not in used:
            if reviewed_for_another_version(game):
                continue
            problems.append(f"api_reviews.json: stale call entry {key[0]}: {key[1]} is no longer unresolved there")
        else:
            problems += evidence_problems(game, review, texts.get(key[0], ""))
    return sorted(set(problems))


def review_key(access: api_model.Access) -> tuple[str, str, str, str, int]:
    return access.module.rsplit("/", 1)[-1], access.receiver, access.member, access.kind, access.argc


def load_reviews(path: Path = REVIEWS, kind: str = "reviews") -> list[dict]:
    return read_json(path).get(kind, []) if path.is_file() else []


def evidence_problems(game: Path, review: dict, source_text: str) -> list[str]:
    """A review names the reviewed line and a shipping-compiled original line that uses the same member,
    `engine:<session log>` when the unchanged line already compiled in the game, or `cache:PrecompiledScript.Cache` when the
    game's compiled scripts declare the member on that class (generated functions no original source calls)."""
    name = review.get("name")
    label = f"api_reviews.json {review.get('module')}: " + (name or f"{review.get('receiver')}.{review.get('member')}")
    if not review.get("source") or review["source"] not in {line.strip() for line in source_text.split("\n")}:
        return [f"{label}: the reviewed source line is gone or changed; review the new line"]
    if not review.get("why"):
        return [f"{label}: say why the evidence applies to this receiver"]
    if review.get("evidence", "").startswith("engine:"):
        return []
    if review.get("evidence") == "cache:PrecompiledScript.Cache":
        declared = re.escape(review.get("member", "").encode()) + rb"\x00.{4}" + re.escape(review.get("receiver", "").encode()) + rb"\x00"
        cache = game / SCRIPT_DIR / "PrecompiledScript.Cache"
        if not cache.is_file() or not re.search(declared, cache.read_bytes(), re.DOTALL):
            return [f"{label}: PrecompiledScript.Cache declares no such function on {review.get('receiver')}"]
        return []
    file, _, line = review.get("evidence", "").rpartition(":")
    path = game / SCRIPT_DIR / file
    if not file or not line.isdigit() or not path.is_file() or file.startswith("Editor/"):
        return [f"{label}: evidence must be 'path/under/Nuts/Script.as:line' of a non-editor original"]
    lines = path.read_text(encoding="utf-8", errors="replace").split("\n")
    member = name or review.get("member", "")
    text = lines[int(line) - 1] if 0 < int(line) <= len(lines) else ""
    use = rf"(?<!\w){re.escape(member)}\s*[(<]" if name else rf"(\.|::)\s*{re.escape(member)}\b"
    if not re.search(use, text):
        return [f"{label}: {review['evidence']} does not use {member}"]
    return []


def member_problems(game: Path, accesses: list[api_model.Access], reviews: list[dict], sources: dict[str, str]) -> list[str]:
    problems = []
    reviewed = {(r.get("module"), r.get("receiver"), r.get("member"), r.get("kind"), r.get("argc")): r for r in reviews}
    used = set()
    for access in accesses:
        where = f"{access.module}:{access.line}: {access.receiver}{'::' if access.kind == 'static' else '.'}{access.member}"
        if access.verdict == "incompatible":
            problems.append(f"{where}: {access.detail}")
        elif access.verdict == "undetermined":
            key = review_key(access)
            if key in reviewed:
                used.add(key)
            else:
                problems.append(f"{where}: not provable from the bindings ({access.detail}); review it against an original and add it to api_reviews.json")
    texts = {rel.rsplit("/", 1)[-1]: text for rel, text in sources.items()}
    for key, review in reviewed.items():
        if key not in used:
            if reviewed_for_another_version(game):
                continue
            problems.append(f"api_reviews.json: stale entry {key[0]}: {key[1]}.{key[2]} no longer needs a review")
        else:
            problems += evidence_problems(game, review, texts.get(key[0], ""))
    return sorted(set(problems))


def type_problems(model: api_model.Model, rel: str) -> list[str]:
    return [str(found) for found in type_check.check_module(model, rel)]


def matching_brace(code: str, open_index: int) -> int:
    depth = 0
    for index in range(open_index, len(code)):
        depth += {"{": 1, "}": -1}.get(code[index], 0)
        if depth == 0:
            return index
    return len(code)


METHOD = re.compile(r"(?<![\w.:])(?:[\w<>,:&*]+\s+)+(\w+)\s*\(([^()]*)\)\s*(const)?\s*(?:override\s*)?(?:final\s*)?\{")


def const_problems(rel: str, code: str) -> list[str]:
    """A const method may not call a method of its own class that is not const."""
    problems = []
    for class_match in re.finditer(r"\b(?:class|struct)\s+(\w+)[^{;]*\{", code):
        start = class_match.end() - 1
        body = code[start + 1:matching_brace(code, start)]
        methods: dict[str, list[tuple[bool, int, int]]] = {}
        for method in METHOD.finditer(body):
            if method.group(1) in KEYWORDS:
                continue
            end = matching_brace(body, method.end() - 1)
            methods.setdefault(method.group(1), []).append((bool(method.group(3)), method.end(), end))
        for name, overloads in methods.items():
            for is_const, begin, end in overloads:
                if not is_const:
                    continue
                for call in re.finditer(r"(?<![\w.:])(\w+)\s*\(", body[begin:end]):
                    target = methods.get(call.group(1))
                    if target and not any(flag for flag, _, _ in target):
                        problems.append(f"{rel}: const method {class_match.group(1)}::{name} calls non-const {call.group(1)}()")
    return sorted(set(problems))


def added_code(diff: str) -> str:
    return "\n".join(line for hunk in patcher.parse(diff) for line in hunk.added)


def own_module_sources() -> dict[str, str]:
    modules = {f"{SCRIPT_DIR}/ItTakesOne/{p.name}": p.read_text(encoding="utf-8") for p in sorted((MOD / "Script" / "ItTakesOne").glob("*.as"))}
    template = (MOD / "templates" / "ItoBuildConfig.as.in").read_text(encoding="utf-8")
    modules[f"{SCRIPT_DIR}/ItTakesOne/ItoBuildConfig.as"] = re.sub(r"\{\{\w+\}\}", "0", template)
    modules[f"{SCRIPT_DIR}/{mechanism_catalog.MODULE}"] = mechanism_catalog.render(mechanism_catalog.example())
    return modules


def prepared_module_sources(prepared: Path) -> dict[str, str]:
    """The mod modules exactly as a prepared folder hands them to the engine, generated catalog included."""
    folder = prepared / SCRIPT_DIR / "ItTakesOne"
    return {f"{SCRIPT_DIR}/ItTakesOne/{p.name}": p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.as"))}


def module_set_problems(modules: dict[str, str]) -> list[str]:
    expected, found = set(own_module_sources()), set(modules)
    return ([f"{rel}: stale module, not part of the mod" for rel in sorted(found - expected)]
            + [f"{rel}: missing from the prepared folder" for rel in sorted(expected - found)])


def check(game: Path, modules: dict[str, str] | None = None, patched: dict[str, str] | None = None,
          counts: dict[str, int] | None = None) -> list[str]:
    """The problems of the mod modules and patched originals; `counts` receives how many calls got each verdict."""
    patched = patched_sources(game) if patched is None else patched
    modules = own_module_sources() if modules is None else modules
    universe = build_universe(game, modules)
    problems: list[str] = []
    for rel, text in modules.items():
        code = strip_code(text)
        problems += balance_problems(rel, text) + syntax_problems(rel, text)
        problems += check_code(rel, code, imports_of(text), universe) + const_problems(rel, code)
    for entry in manifest_patches(game):
        diff = (MOD / entry["patch"]).read_text(encoding="utf-8")
        final = patched[entry["path"]]
        problems += check_code(entry["path"], strip_code(added_code(diff)), imports_of(final), universe, own_code=strip_code(final))
        problems += const_problems(entry["path"], strip_code(final))
    model, added, sources = build_model(game, modules, patched)
    problems += member_problems(game, mod_accesses(model, modules, added), load_reviews(), sources)
    calls = mod_calls(model, modules, added)
    problems += call_problems(game, calls, load_reviews(), load_reviews(kind="calls"), sources)
    if counts is not None:
        for call in calls:
            counts[call.verdict] = counts.get(call.verdict, 0) + 1
    for rel in [*modules, *added]:
        problems += type_problems(model, rel)
    return problems


def catalog_for_build(game: Path, prepared: Path) -> tuple[str, str]:
    """The catalog module the next build would use, read without writing: its cache when current, else the example."""
    cache = prepare_game.catalog_cache(prepared)
    fingerprint = mechanism_catalog.pak_fingerprint(game) if (game / mechanism_catalog.PAK_DIR).is_dir() else "no-paks"
    try:
        data = read_json(cache)
        if data.get("fingerprint") == fingerprint and isinstance(data.get("module"), str):
            return data["module"], f"catalog cache {cache}"
    except (OSError, ValueError):
        pass
    return mechanism_catalog.render(mechanism_catalog.example()), "example catalog (no current cache)"


def staged_sources(game: Path, prepared: Path, folder: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Writes the mod modules and the patched originals into `folder` as build_tree does (real settings and profile, the
    same newlines) and reads them back, so the check sees the bytes the next build hands the engine."""
    texts = {**prepare_game.mod_scripts(), prepare_game.CONFIG_SCRIPT: prepare_game.render_config(
        load_profiles()["defaults"]["settings"], detect(game)["profile"] or "unknown")}
    texts[f"{SCRIPT_DIR}/{mechanism_catalog.MODULE}"], source = catalog_for_build(game, prepared)
    print(f"staged in {folder} with the {source}")
    outputs = {rel: patcher.encode_script(text, "\r\n") for rel, text in texts.items()}
    patched = patched_sources(game)
    outputs.update({rel: patcher.encode_script(text, patcher.decode_script((game / rel).read_bytes())[1])
                    for rel, text in patched.items()})
    for rel, data in outputs.items():
        target = folder / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    read = lambda names: {rel: patcher.decode_script((folder / rel).read_bytes())[0] for rel in names}
    return read(texts), read(patched)


def staged_check(game: Path, prepared: Path, counts: dict[str, int] | None = None) -> list[str]:
    base = Path(tempfile.gettempdir()).resolve()
    if overlaps(base, ROOT) or base == Path(base.anchor) or has_reparse_point(base):
        return [f"unsafe temp folder for staging: {base}"]
    folder = Path(tempfile.mkdtemp(prefix="ito_apistage_", dir=base)).resolve()
    try:
        modules, patched = staged_sources(game, prepared, folder)
        return module_set_problems(modules) + check(game, modules, patched, counts)
    finally:
        safe_rmtree(folder, base)


def calibrate(game: Path) -> tuple[list[str], dict[str, int]]:
    """Judges every shipping-compiled original against the evidence of the other originals; they all compile, so every
    incompatible verdict or type rule finding is a fault of the model."""
    sources, added = final_sources(game, {})
    key = check_cache.key("calibration", evidence_key(game, sources, {}, added))
    cached = check_cache.load("calibration", key, game)
    if cached is not None:
        return cached
    model, added, _ = build_model(game, {})
    counts: dict[str, int] = {}
    problems = []
    resolver = call_resolver(model, {}, added)
    for rel in model.units:
        if rel.startswith(EDITOR_SCRIPTS):
            continue
        problems += type_problems(model, rel)
        for access in model.judge(model.analyze(rel)):
            counts[access.verdict] = counts.get(access.verdict, 0) + 1
            if access.verdict == "incompatible":
                problems.append(f"{rel}:{access.line}: {access.receiver}.{access.member}: {access.detail}")
        for call in call_check.body_calls(model, rel):
            if call.line in added.get(rel, set()):
                continue
            resolver.judge(call)
            counts[f"calls {call.verdict}"] = counts.get(f"calls {call.verdict}", 0) + 1
            if call.verdict == call_check.INCOMPATIBLE:
                problems.append(f"{rel}:{call.line}: {call.text()}: {call.detail}")
    check_cache.store("calibration", key, game, (problems, counts))
    return problems, counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("--calibrate", action="store_true", help="judge every original script; any incompatible verdict is a checker fault")
    parser.add_argument("--prepared", type=Path, help="check the mod modules of this prepared folder, as the engine will read them")
    parser.add_argument("--staged", type=Path, metavar="PREPARED", help="check the modules the next build would write next to PREPARED, staged in a temp folder")
    parser.add_argument("--list", action="store_true", help="print every member access and every call of the mod with its verdict")
    args = parser.parse_args(argv)
    calls: dict[str, int] = {}
    if args.calibrate:
        problems, counts = calibrate(args.game)
        print("calibration verdicts: " + ", ".join(f"{count} {verdict}" for verdict, count in sorted(counts.items())))
    elif args.list:
        modules = own_module_sources()
        model, added, _ = build_model(args.game, modules)
        for access in mod_accesses(model, modules, added):
            print(f"{access.verdict:12} {access.module.rsplit('/', 1)[-1]}:{access.line} {access.receiver}"
                  f"{'::' if access.kind == 'static' else '.'}{access.member} [{access.kind} {access.argc}] {access.type or ''} | {access.detail}")
        for call in mod_calls(model, modules, added):
            print(f"{call.verdict:12} {call.module.rsplit('/', 1)[-1]}:{call.line} {call.text()} | {call.detail}")
        return 0
    elif args.staged is not None:
        problems = staged_check(args.game, args.staged, calls)
    elif args.prepared is not None:
        modules = prepared_module_sources(args.prepared)
        problems = module_set_problems(modules) + check(args.game, modules, counts=calls)
    else:
        problems = check(args.game, counts=calls)
    if calls:
        print(f"calls: {calls.get('proven', 0)} proven, {calls.get('incompatible', 0)} incompatible, "
              f"{calls.get('unresolved', 0)} unresolved (reviewed or listed below, not validated)")
    for problem in problems:
        print(f"problem: {problem}")
    print("api check ok" if not problems else f"{len(problems)} problem(s)")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
