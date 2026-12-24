#!/usr/bin/env python3
"""Static checks for the mod scripts and the patched game scripts.

The game compiles AngelScript only at startup, so these checks catch what can be caught
without it: unbalanced braces, unresolved imports, missing module imports, patches that drop
original code, and adaptations that are not gated by the solo session checks.
"""
from __future__ import annotations

import argparse
import difflib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mechanism_catalog  # noqa: E402
import patcher  # noqa: E402
from common import ROOT, read_json, sha256_bytes  # noqa: E402
from install_profile import SCRIPT_DIR  # noqa: E402

MOD = ROOT / "mod"
NAMESPACE_MODULES = {
    "ItoLog::": "ItTakesOne.ItoLog",
    "ItoGardenForms::": "ItTakesOne.ItoGardenForms",
    "ItoMountTrail::": "ItTakesOne.ItoMountTrail",
    "ItoSapWall::": "ItTakesOne.ItoSapWall",
    "ItoFountain::": "ItTakesOne.ItoFountain", "ItoFishPads::": "ItTakesOne.ItoFishPads", "ItoFrogPond::": "ItTakesOne.ItoFrogPond",
    "ItoSolo::": "ItTakesOne.ItoSolo",
    "ItoLobby::": "ItTakesOne.ItoSolo",
    "ItoCutsceneSkip::": "ItTakesOne.ItoCutsceneSkip",
    "ItoGroundPoundPairs::": "ItTakesOne.ItoGroundPoundPairs",
    "ItoMechanisms::": "ItTakesOne.ItoMechanisms",
    "ItoMechanismCatalog::": "ItTakesOne.ItoMechanismCatalog",
    "ItoHammerNail::": "ItTakesOne.ItoHammerNail",
    "ItoAssist::": "ItTakesOne.ItoAssist",
    "ItoCoop::": "ItTakesOne.ItoCoop", "ItoRespawnGuard::": "ItTakesOne.ItoRespawnGuard", "ItoSnowGlobe::": "ItTakesOne.ItoSnowGlobe", "ItoCompanionMove::": "ItTakesOne.ItoCompanionMove",
    "ItoHoseAim::": "ItTakesOne.ItoHoseAssist",
    "ItoControl::": "ItTakesOne.ItoControl",
    "ItoNoclip::": "ItTakesOne.ItoNoclip",
    "ItoLethal::": "ItTakesOne.ItoLethal",
    "ItoSpinnerFlight::": "ItTakesOne.ItoSpinnerFlight",
    "ItoDinoLand::": "ItTakesOne.ItoDinoLand",
    "ItoDrawingToy::": "ItTakesOne.ItoDrawingToy",
    "ItoMinigames::": "ItTakesOne.ItoMinigames",
    "ItoCastleCheats::": "ItTakesOne.ItoCastleCheats",
    "ItoCastleChase::": "ItTakesOne.ItoCastleChase",
    "ItoCastleDoors::": "ItTakesOne.ItoCastleDoors",
    "ItoCastleHud::": "ItTakesOne.ItoCastleHud",
    "ItoCastleCombat::": "ItTakesOne.ItoCastleCombat",
    "ItoStation::": "ItTakesOne.ItoStation",
    "ItoMenu::": "ItTakesOne.ItoMenu",
    "ItoCompanionTrail::": "ItTakesOne.ItoCompanionCapability",
    "ItoBuildConfig::": "ItTakesOne.ItoBuildConfig",
    "ItoPerch::": "ItTakesOne.ItoPerch",
    "ItoStage::": "ItTakesOne.ItoStageCapability",
    "ItoSnowCannon::": "ItTakesOne.ItoSnowCannon",
    "ItoBigWheel::": "ItTakesOne.ItoBigWheel",
    "ItoPadRoute::": "ItTakesOne.ItoPadRoute",
    "ItoSecondHand::": "ItTakesOne.ItoSecondHand",
    "ItoCabin::": "ItTakesOne.ItoCabin",
    "ItoPassage::": "ItTakesOne.ItoPassage",
    "ItoIceMeet::": "ItTakesOne.ItoIceMeet",
    "ItoWindWalk::": "ItTakesOne.ItoWindWalk", "ItoLeafWalk::": "ItTakesOne.ItoLeafWalk", "ItoGardenPlant::": "ItTakesOne.ItoGardenPlant",
    "ItoIceRun::": "ItTakesOne.ItoIceRun",
    "ItoSkate::": "ItTakesOne.ItoSkate",
    "ItoRailHooks::": "ItTakesOne.ItoRailHooks",
    "ItoVortex::": "ItTakesOne.ItoVortex",
    "ItoWallClimb::": "ItTakesOne.ItoWallClimb",
    "ItoMovingWalls::": "ItTakesOne.ItoMovingWalls",
    "CVar_Ito": "ItTakesOne.ItoBuildConfig",
}
GATES = ("ItoSolo::IsHuman", "ItoSolo::IsCompanion", "ItoSolo::ShouldAdapt", "ItoSolo::IsSessionActive", "ShouldMirror(",
         "ItoCoop::CompanionFor", "ItoCoop::CompanionPartFor", "ItoCoop::HumanCountsForBoth", "ItoCoop::HumanOf", "ItoCoop::Simplifies")
GATED_ENTRY_POINTS = (
    "ItoCutsceneSkip::OnPlayerHold", "ItoCutsceneSkip::MirrorForCompanion",
    "ItoLobby::UpdateChapterSelect", "ItoLobby::UpdateCharacterSelect", "ItoLobby::IsSoloCompanionIdentity",
    "UItoSoloViewCapability", "UItoCompanionCapability", "UItoPlayerMonitorCapability", "UItoHoseAssistCapability", "UItoCoopBypassCapability",
    "UItoControlCapability", "ItoDamage::Scale", "ItoVehicleHealth::Absorbs", "ItoVehicleHealth::PreventsCrash",
    "ItoMeleeHealth::BeforeDamage", "ItoMeleeHealth::AfterDamage", "UItoNoclipCapability",
    "ItoLethal::SparesCombatKill", "ItoLethal::NoteStructural", "ItoSpinnerFlight::SteerLift", "ItoDrawingToy::SteerValve",
    "ItoCastleCheats::NoCooldown", "ItoCastleCheats::FastUltimate", "ItoCastleChase::ReplacesKill", "ItoCoop::TakeOriginalDeath",
    "ItoCastleHud::LimitWobble", "ItoMainMenu::HideOnlinePlay",
)
SKIP_CALLS = re.compile(r"\b(Net)?SetPlayerWantsToSkipSequence\s*\(|\bNetInitiateSkipSequence\b")


def strip_code(text: str) -> str:
    """Source with comments and string/name literals blanked, line structure kept."""
    out, i, n = [], 0, len(text)
    while i < n:
        two = text[i:i + 2]
        if two == "//":
            while i < n and text[i] != "\n":
                i += 1
        elif two == "/*":
            end = text.find("*/", i + 2)
            end = n if end < 0 else end + 2
            out.append(re.sub(r"[^\n]", " ", text[i:end]))
            i = end
        elif text[i] in "\"'":
            quote = text[i]
            i += 1
            while i < n and text[i] != quote:
                i += 2 if text[i] == "\\" else 1
            i += 1
            out.append('""')
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def new_balance_problems(rel: str, text: str, original: str | None) -> list[str]:
    """Only inherit diagnostics on unchanged lines of the shipping source."""
    problems = balance_problems(rel, text)
    if not problems or original is None:
        return problems
    before = set(balance_problems(rel, original))
    matcher = difflib.SequenceMatcher(None, original.splitlines(), text.splitlines(), autojunk=False)
    inherited = set()
    for old, new, length in matcher.get_matching_blocks():
        for offset in range(1, length + 1):
            prefix = f"{rel}:{old + offset}:"
            for problem in before:
                if problem.startswith(prefix):
                    inherited.add(f"{rel}:{new + offset}:" + problem[len(prefix):])
    return [problem for problem in problems if problem not in inherited]


def balance_problems(rel: str, text: str) -> list[str]:
    code = strip_code(text)
    problems = []
    for opener, closer in ("{}", "()", "[]"):
        depth = 0
        for line_no, line in enumerate(code.split("\n"), 1):
            for char in line:
                depth += (char == opener) - (char == closer)
                if depth < 0:
                    problems.append(f"{rel}:{line_no}: unmatched '{closer}'")
                    depth = 0
        if depth:
            problems.append(f"{rel}: {depth} unclosed '{opener}'")
    return problems


NUMERIC_DECL = re.compile(r"\b(?:const\s+)?(?:int|int32|uint|uint32|float|double|bool)\s+(\w+)")
FOR_INIT_CALL = re.compile(r"\bfor\s*\(\s*(?:const\s+)?\w+\s+\w+\s*=\s*[^;]*\w::\w+\s*\(")
NUMBER_CAST_FIRST = re.compile(r'(?:^|[(,=]|\breturn)\s*(?:int|int32|uint|uint32|float|double|bool)\s*\((?:[^()]|\([^()]*\))*\)\s*\+\s*"')
CAPABILITY_CLASS = re.compile(r"^class \w+ : UHazeCapability\b", re.MULTILINE)
NAME_DECLARATION = re.compile(r"(?<![.\w])(?!return\b|else\b)\w+\s+Name\s*[,);=:]")
FNAME_TERNARY = re.compile(r'\?\s*[\w.]*\.GetName\(\)(?!\s*\.\s*ToString\b)\s*:\s*"|\?\s*"[^"]*"\s*:\s*[\w.]*\.GetName\(\)(?!\s*\.\s*ToString\b)')


def syntax_problems(rel: str, text: str) -> list[str]:
    """Constructs the game compiler rejected or that no original script uses; not a compiler."""
    code = "\n".join(re.sub(r"//.*", "", line) for line in text.split("\n"))
    numeric = set(NUMERIC_DECL.findall(code))
    problems = []
    for line_no, line in enumerate(code.split("\n"), 1):
        for name in numeric:
            if re.search(rf"(?:^|[(,=]|\breturn)\s*{name}\s*\+\s*\"", line):
                problems.append(f"{rel}:{line_no}: number '{name}' starts a string concatenation, start with a string: \"\" + {name}")
        if FOR_INIT_CALL.search(line):
            problems.append(f"{rel}:{line_no}: namespace call in a for initializer, compute it in a variable first")
        if NUMBER_CAST_FIRST.search(line):
            problems.append(f"{rel}:{line_no}: number cast starts a string concatenation, start with a string: \"\" + int(...)")
        if FNAME_TERNARY.search(line):
            problems.append(f"{rel}:{line_no}: ternary branch GetName() returns FName, not FString: add .ToString()")
    return problems


CONST_HANDLE_LOCAL = re.compile(r"^\s*const\s+[AU][A-Z]\w*\s+\w+\s*=")


def const_handle_problems(rel: str, text: str) -> list[str]:
    """A const object handle local converts to no non-const parameter (build 088); the static checks do not model it."""
    return [f"{rel}:{line_no}: const object handle local, drop const: it cannot be passed to a non-const parameter"
            for line_no, line in enumerate(strip_code(text).split("\n"), 1) if CONST_HANDLE_LOCAL.search(line)]


STRUCT_DECLARATION = re.compile(r"^\s*struct\s+(F\w+)", re.MULTILINE)
CONDITIONAL = re.compile(r"\?|&&|\|\|")


def struct_returning_functions(sources: dict[str, str]) -> set[str]:
    """Mod functions that return a mod script struct by value."""
    structs = set()
    for text in sources.values():
        structs |= set(STRUCT_DECLARATION.findall(text))
    if not structs:
        return set()
    declaration = re.compile(r"^\s*(?:const\s+)?(?:" + "|".join(sorted(structs)) + r")\s+(\w+)\s*\(", re.MULTILINE)
    return {match.group(1) for text in sources.values() for match in declaration.finditer(text)}


def conditional_temporary_problems(rel: str, text: str, functions: set[str]) -> list[str]:
    """A struct returned by value inside a branch the script may skip: the engine can destroy that temporary unconstructed."""
    if not functions:
        return []
    call = re.compile(r"(?<![\w.])(?:\w+::)*(" + "|".join(sorted(functions)) + r")\s*\(")
    problems = []
    for line_no, line in enumerate(strip_code(text).split("\n"), 1):
        operator = CONDITIONAL.search(line)
        found = call.search(line, operator.end()) if operator else None
        if found:
            problems.append(f"{rel}:{line_no}: {found.group(1)}() returns a struct by value inside ?:, && or ||: assign it in a statement first")
    return problems


def capability_name_problems(rel: str, text: str) -> list[str]:
    """A capability class has a GetName accessor, so a parameter or local named Name shadows it (compiler warning)."""
    problems = []
    for start in CAPABILITY_CLASS.finditer(text):
        end = re.search(r"^}", text[start.end():], re.MULTILINE)
        body = text[start.end(): start.end() + (end.start() if end else len(text))]
        first_line = text.count("\n", 0, start.end()) + 1
        for offset, line in enumerate(body.split("\n")):
            if NAME_DECLARATION.search(re.sub(r"//.*", "", line)):
                problems.append(f"{rel}:{first_line + offset}: 'Name' shadows the GetName accessor of a capability class: rename it")
    return problems


CLASS_DECLARATION = re.compile(r"^\s*(?:class|struct)\s+(\w+)")
MEMBER_DECLARATION = re.compile(r"^\s*(?:(?:private|protected|UPROPERTY\s*\([^)]*\))\s+)*(?:const\s+)?(?!default\b|return\b)[\w:]+(?:<[^;=()]*>)?\s+(\w+)\s*(?:=[^;]*)?;")


def duplicate_member_problems(rel: str, text: str) -> list[str]:
    """The game compiler rejects a property declared twice in one class (build 060)."""
    problems = []
    depth = 0
    owner = ""
    members: set[str] = set()
    for line_no, line in enumerate(strip_code(text).split("\n"), 1):
        declaration = CLASS_DECLARATION.match(line) if depth == 0 else None
        if declaration:
            owner, members = declaration.group(1), set()
        member = MEMBER_DECLARATION.match(line) if depth == 1 and owner else None
        if member:
            if member.group(1) in members:
                problems.append(f"{rel}:{line_no}: '{member.group(1)}' is declared twice in {owner}")
            members.add(member.group(1))
        depth += line.count("{") - line.count("}")
        if depth == 0 and "}" in line:
            owner = ""
    return problems


def module_path(module: str) -> str:
    return f"{SCRIPT_DIR}/{module.replace('.', '/')}.as"


def import_problems(rel: str, text: str, known: set[str]) -> list[str]:
    problems = []
    imports = set(re.findall(r"^import\s+([\w.]+)\s*;", text, re.M))
    # The engine resolves module names case-insensitively; originals import SnowFolk files as Snowfolk.
    known_folded = {path.casefold() for path in known}
    for module in sorted(imports):
        if module_path(module).casefold() not in known_folded:
            problems.append(f"{rel}: import {module} does not resolve")
    code = strip_code(text)
    own = rel.rsplit("/", 1)[-1][:-3]
    for token, module in NAMESPACE_MODULES.items():
        if token in code and module not in imports and module.rsplit(".", 1)[-1] != own:
            problems.append(f"{rel}: uses {token} without import {module}")
    return problems


def gate_problems(rel: str, diff: str) -> list[str]:
    added = "\n".join(line for hunk in patcher.parse(diff) for line in hunk.added)
    code = strip_code(added)
    if any(gate in code for gate in GATES) or any(entry in code for entry in GATED_ENTRY_POINTS):
        return []
    remaining = re.sub(r"ItoLog::\w+\([^;]*;", "", code)
    if "Ito" not in re.sub(r"import ItTakesOne\.\w+;", "", remaining):
        return []
    return [f"{rel}: patch changes behavior without a solo gate"]


def skip_call_problems(rel: str, text: str, original_calls: int) -> list[str]:
    calls = len(SKIP_CALLS.findall(strip_code(text)))
    if rel.endswith("ItTakesOne/ItoCutsceneSkip.as"):
        expected = 2
    else:
        expected = original_calls
    if "NetInitiateSkipSequence" in strip_code(text) and not original_calls:
        return [f"{rel}: initiates a sequence skip"]
    return [] if calls == expected else [f"{rel}: {calls} skip calls, expected {expected}"]


def lint(game: Path | None) -> list[str]:
    manifest = read_json(MOD / "manifest.json")
    problems: list[str] = []
    known: set[str] = set()
    if game is not None:
        known |= {p.relative_to(game).as_posix() for p in (game / SCRIPT_DIR).rglob("*.as")}
    sources: dict[str, str] = {}
    originals: dict[str, str] = {}
    for path in sorted((MOD / "Script" / "ItTakesOne").glob("*.as")):
        rel = f"{SCRIPT_DIR}/ItTakesOne/{path.name}"
        sources[rel] = path.read_text(encoding="utf-8")
        known.add(rel)
    known.add(f"{SCRIPT_DIR}/ItTakesOne/ItoBuildConfig.as")
    sources[f"{SCRIPT_DIR}/ItTakesOne/ItoBuildConfig.as"] = (MOD / "templates" / "ItoBuildConfig.as.in").read_text(encoding="utf-8")
    known.add(f"{SCRIPT_DIR}/{mechanism_catalog.MODULE}")
    sources[f"{SCRIPT_DIR}/{mechanism_catalog.MODULE}"] = mechanism_catalog.render(mechanism_catalog.example())

    for entry in manifest["patches"]:
        rel = entry["path"]
        if game is not None:
            entry = patcher.for_original(entry, sha256_bytes((game / rel).read_bytes()))
        diff = (MOD / entry["patch"]).read_text(encoding="utf-8")
        for removed in patcher.is_extension_only(diff):
            problems.append(f"{rel}: patch drops original code: {removed}")
        problems += gate_problems(rel, diff)
        if game is not None:
            original, _ = patcher.decode_script((game / rel).read_bytes())
            try:
                patched = patcher.apply(original, diff)
            except patcher.PatchError as error:
                problems.append(f"{rel}: {error}")
                continue
            problems += skip_call_problems(rel, patched, len(SKIP_CALLS.findall(strip_code(original))))
            sources[rel] = patched
            originals[rel] = original

    mod_sources = {rel: text for rel, text in sources.items() if rel.startswith(f"{SCRIPT_DIR}/ItTakesOne/")}
    struct_functions = struct_returning_functions(mod_sources)
    for rel, text in sources.items():
        problems += new_balance_problems(rel, text, originals.get(rel))
        problems += duplicate_member_problems(rel, text)
        if rel in mod_sources:
            problems += syntax_problems(rel, text)
            problems += const_handle_problems(rel, text)
            problems += capability_name_problems(rel, text)
            problems += conditional_temporary_problems(rel, text, struct_functions)
        if game is not None:
            problems += import_problems(rel, text, known)
        if rel.startswith(f"{SCRIPT_DIR}/ItTakesOne/"):
            problems += skip_call_problems(rel, text, 0)
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, help="installed game, read-only; enables import and patch checks")
    args = parser.parse_args(argv)
    problems = lint(args.game)
    for problem in problems:
        print(f"problem: {problem}")
    print("lint ok" if not problems else f"{len(problems)} problem(s)")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
