#!/usr/bin/env python3
"""Type model of this game's AngelScript API, for checking member calls; not a compiler.

Native members come from Binds.Cache, the native class hierarchy from the shipping executable (Binds.Cache does not
record parents), script classes from the scripts. Each `receiver.Member` is resolved to a verdict: proven, incompatible
(the receiver's whole class chain is known and none of it binds the member as called), or undetermined.
"""
from __future__ import annotations

import bisect
import functools
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path

CALL = re.compile(r"^(?:const\s+)?([\w<>,:& *]+?)\s(\w+)\((.*)\)(\s*const)?$")
PROP = re.compile(r"^(?:const\s+)?([\w<>,:& *]+?)\s(\w+)$")
PRINTABLE = re.compile(rb"[\x20-\x7e]{2,}")
TOKEN = re.compile(r'[A-Za-z_]\w*|\d[\w.]*|""|::|&&|\|\||[-+*/%=<>!&|^~?:;,.(){}\[\]@#]')
PRIMITIVES = {"void", "bool", "int", "int8", "int16", "int32", "int64", "uint", "uint8", "uint16", "uint32", "uint64", "float",
              "float32", "float64", "double", "auto"}
BUILTINS = {"FString", "FName", "FText", "TArray", "TMap", "TSet", "TSubclassOf", "TSoftObjectPtr", "TSoftClassPtr",
            "TWeakObjectPtr", "TPerPlayer", "TOptional", "TInstigated"}
MODIFIERS = {"const", "private", "protected", "final", "override", "static", "property", "access", "mixin", "local", "shared"}
MACROS = {"UFUNCTION", "UPROPERTY", "UCLASS", "USTRUCT", "UENUM", "UMETA"}
INIT_END = {"=", ";", ",", ")", ":", "("}
COMPONENT_GETTERS = {"Get", "GetOrCreate"}
SHIPPING_DEFINES = {"EDITOR": False, "TEST": False, "RELEASE": True}


@dataclass
class Member:
    name: str
    kind: str
    type: str
    low: int = 0
    high: int = 0
    owner: str = ""
    shipping: bool = True
    visibility: str = ""
    params: tuple[str, ...] = ()
    script: bool = False
    mutable_refs: tuple[bool, ...] = ()


@dataclass
class Native:
    members: dict[str, dict[str, list[Member]]] = field(default_factory=dict)
    parents: dict[str, str] = field(default_factory=dict)
    mixins: dict[str, dict[str, list[Member]]] = field(default_factory=dict)
    namespaces: dict[str, dict[str, list[Member]]] = field(default_factory=dict)
    types: set[str] = field(default_factory=set)
    type_names: set[str] = field(default_factory=set)
    enums: dict[str, set[str]] = field(default_factory=dict)


@dataclass
class ScriptType:
    name: str
    kind: str
    parent: str | None
    module: str
    members: dict[str, list[Member]] = field(default_factory=dict)


@dataclass
class Body:
    start: int
    end: int
    cls: str | None
    namespace: str | None
    params: dict[str, str]


@dataclass
class Unit:
    module: str
    tokens: list[str]
    lines: list[int]
    bodies: list[Body] = field(default_factory=list)
    # `;` statements outside functions (defaults and initializers) with their class and namespace.
    statements: list[tuple[int, int, str | None, str | None]] = field(default_factory=list)


@dataclass
class Access:
    module: str
    line: int
    receiver: str
    member: str
    kind: str
    argc: int
    type: str | None
    verdict: str
    detail: str = ""
    context: str | None = None
    call: bool = False
    anchor: tuple[str, str] | None = None


def base_type(text: str) -> str:
    text = re.sub(r"\b(?:const|in|out|inout)\b|[&@]", " ", text).strip()
    return text.split("<", 1)[0].strip().split()[-1] if text else ""


def type_args(text: str) -> list[str]:
    inner = text[text.find("<") + 1:text.rfind(">")] if "<" in text else ""
    return split_top(inner) if inner else []


def split_top(text: str, sep: str = ",") -> list[str]:
    parts, depth, current = [], 0, []
    for char in text:
        depth += char in "(<[" and 1 or (char in ")>]" and -1) or 0
        if char == sep and depth == 0:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    tail = "".join(current).strip()
    return parts + [tail] if tail or parts else []


def normalize(text: str) -> str:
    return re.sub(r"\b(?:const)\b|[&@]|\s+(?:in|out|inout)\b", "", text).replace(" ", "").strip()


# --- native bindings ---------------------------------------------------------------------------------------------

def _fstring(data: bytes, offset: int) -> tuple[str, int]:
    length = struct.unpack_from("<i", data, offset)[0]
    if not 0 <= length <= 4096:
        raise ValueError(offset)
    return (data[offset + 4:offset + 3 + length].decode("latin-1") if length else ""), offset + 4 + length


def read_binds(path: Path, shipping_names=None) -> Native:
    """Class blocks are a name, a /Script/ path, then records. A method record is its declaration, the native function
    name, a static flag, a namespace flag, two words, the hidden WorldContext parameter index, then the mixin target or
    namespace and the script alias."""
    data = path.read_bytes()
    strings = [(m.start(), m.group().decode()) for m in PRINTABLE.finditer(data)]
    native = Native()
    current = None
    for index, (offset, text) in enumerate(strings):
        following = strings[index + 1][1] if index + 1 < len(strings) else ""
        if following.startswith("/Script/") and re.fullmatch(r"[A-Z]\w+", text):
            current = text
            native.types.add(text)
            native.members.setdefault(text, {})
            continue
        if current is None or offset < 4 or struct.unpack_from("<i", data, offset - 4)[0] != len(text) + 1:
            continue
        call = CALL.match(text)
        if call:
            try:
                native_name, cursor = _fstring(data, offset + len(text) + 1)
                is_static, in_namespace, _, _, world_context = struct.unpack_from("<IIIIi", data, cursor)
                target, _ = _fstring(data, cursor + 20)
            except (ValueError, struct.error):
                continue
            params = split_top(call.group(3))
            if 0 <= world_context < len(params):
                params = params[:world_context] + params[world_context + 1:]
            native.type_names.update(re.findall(r"\b[UAFE][A-Z]\w*", text))
            low = 0 if native_name.startswith("K2_") else sum("=" not in p for p in params)
            member = Member(call.group(2), "method", normalize(call.group(1)), low, len(params),
                            current, shipping_names is None or shipping_names(native_name),
                            params=tuple(normalize(p.split("=")[0].strip().rsplit(" ", 1)[0]) for p in params),
                            mutable_refs=tuple("&" in p and "&in " not in p and not re.search(r"\bconst\b", p) for p in params))
            if is_static and in_namespace:
                native.namespaces.setdefault(target, {}).setdefault(member.name, []).append(member)
            elif is_static and target:
                native.mixins.setdefault(target, {}).setdefault(member.name, []).append(member)
            else:
                native.members[current].setdefault(member.name, []).append(member)
            continue
        prop = PROP.match(text)
        if prop and following == prop.group(2) and not text.startswith("/"):
            native.type_names.update(re.findall(r"\b[UAFE][A-Z]\w*", prop.group(1)))
            native.members[current].setdefault(prop.group(2), []).append(Member(prop.group(2), "property", normalize(prop.group(1)), owner=current))
    return native


class Executable:
    """Reads what the shipping executable registers: class parents and the native function names it contains."""

    def __init__(self, path: Path):
        self.data = data = path.read_bytes()
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        count = struct.unpack_from("<H", data, pe + 6)[0]
        optional = struct.unpack_from("<H", data, pe + 20)[0]
        self.sections = {}
        for index in range(count):
            name, size, address, raw_size, raw = struct.unpack_from("<8sIIII", data, pe + 24 + optional + 40 * index)
            self.sections[name.rstrip(b"\0").decode()] = (address, size, raw, raw_size)

    def section(self, name: str) -> tuple[int, int, int]:
        address, size, raw, raw_size = self.sections[name]
        return address, raw, min(size, raw_size)

    def has_name(self):
        """Whether a native function name is in the executable; the linker may keep it only as the tail of a longer string."""
        _, raw, size = self.section(".rdata")
        rdata = self.data[raw:raw + size]
        whole = {m.group(1).decode() for m in re.finditer(rb"\x00([A-Za-z_]\w{1,80})(?=\x00)", rdata)}
        return lambda name: name in whole or rdata.find(name.encode() + b"\x00") >= 0

    def enums(self) -> dict[str, set[str]]:
        found: dict[str, set[str]] = {}
        for match in re.finditer(rb"\bE[A-Z]\w+::\w+", self.data):
            enum, _, value = match.group().decode().partition("::")
            found.setdefault(enum, set()).add(value)
        return found

    def parents(self, class_names: set[str]) -> dict[str, str]:
        """GetPrivateStaticClassBody receives the class name as TEXT("AName") + 1 in rdx and Super::StaticClass in the
        stack slot [r11-0x28] (`mov [r11-28h], rax`, filled by the `lea rax` before it). StaticClass functions are
        found from their name argument and matched to a parent through that slot, following jump thunks."""
        data = self.data
        text_va, text_raw, text_size = self.section(".text")
        rdata_va, rdata_raw, rdata_size = self.section(".rdata")
        pdata_va, pdata_raw, pdata_size = self.section(".pdata")
        starts = sorted(struct.unpack_from("<I", data, pdata_raw + i)[0] for i in range(0, pdata_size - 11, 12))
        names: dict[int, str] = {}
        for match in re.finditer(rb"(?:[A-Za-z0-9_]\x00){3,}\x00\x00", data[rdata_raw:rdata_raw + rdata_size]):
            text = match.group()[:-2].decode("utf-16le")
            for k, char in enumerate(text):
                if char in "AU" and text[k:] in class_names:
                    names[rdata_va + match.start() + 2 * k + 2] = text[k:]
        to_raw = lambda va: text_raw + va - text_va  # noqa: E731
        own: dict[int, str] = {}
        super_fn: dict[str, int] = {}
        for match in re.finditer(rb"\x48\x8d\x15", data[text_raw:text_raw + text_size]):
            site = text_va + match.start()
            target = site + 7 + struct.unpack_from("<i", data, text_raw + match.start() + 3)[0]
            name = names.get(target)
            if name is None:
                continue
            function = starts[bisect.bisect_right(starts, site) - 1]
            begin = to_raw(function)
            store = data.find(b"\x49\x89\x43\xd8", begin, begin + 0x200)
            lea = data.rfind(b"\x48\x8d\x05", begin, store) if store > 0 else -1
            if lea < 0:
                continue
            own.setdefault(function, name)
            super_fn[name] = text_va + (lea - text_raw) + 7 + struct.unpack_from("<i", data, lea + 3)[0]

        def follow(va: int) -> int:
            for _ in range(4):
                raw = to_raw(va)
                if not 0 <= raw < len(data) or data[raw] != 0xE9:
                    break
                va = va + 5 + struct.unpack_from("<i", data, raw + 1)[0]
            return va
        parents = {}
        for name, function in super_fn.items():
            parent = own.get(follow(function))
            if parent and parent != name:
                parents[name] = parent
        return parents


def read_native(script_dir: Path, exe: Path | None) -> Native:
    files = [script_dir / "Binds.Cache"] + ([exe] if exe is not None and exe.is_file() else [])
    return _read_native(str(script_dir), str(exe) if len(files) > 1 else None, tuple(f.stat().st_mtime_ns for f in files))


@functools.lru_cache(maxsize=2)
def _read_native(script_dir: str, exe: str | None, _stamps: tuple[int, ...]) -> Native:
    script_dir = Path(script_dir)
    executable = Executable(Path(exe)) if exe else None
    native = read_binds(script_dir / "Binds.Cache", executable.has_name() if executable else None)
    if executable:
        native.parents = executable.parents({t for t in native.types if t[:1] in "AU"})
        native.enums = executable.enums()
        native.type_names |= set(native.enums)
    return native


# --- scripts ---------------------------------------------------------------------------------------------------------

def shipping_code(code: str) -> str:
    """Blanks the #if branches a shipping build does not compile (EDITOR and TEST off, RELEASE on), keeping line numbers."""
    out, stack = [], []
    for line in code.split("\n"):
        directive = re.match(r"\s*#\s*(if|elif|else|endif)\b(.*)", line)
        if directive:
            word, condition = directive.groups()
            if word == "if":
                stack.append([evaluate(condition), False])
                stack[-1][1] = stack[-1][0]
            elif word == "elif" and stack:
                stack[-1][0] = not stack[-1][1] and evaluate(condition)
                stack[-1][1] |= stack[-1][0]
            elif word == "else" and stack:
                stack[-1][0] = not stack[-1][1]
            elif word == "endif" and stack:
                stack.pop()
            out.append("")
        else:
            out.append(line if all(active for active, _ in stack) else "")
    return "\n".join(out)


def evaluate(condition: str) -> bool:
    expression = re.sub(r"\b[A-Za-z_]\w*\b", lambda m: str(SHIPPING_DEFINES.get(m.group().upper(), False)), condition.split("//")[0])
    expression = expression.replace("!", " not ").replace("&&", " and ").replace("||", " or ")
    try:
        return bool(eval(expression, {"__builtins__": {}}, {}))  # noqa: S307 - only True/False/and/or/not remain
    except SyntaxError:
        return False


def tokenize(code: str) -> tuple[list[str], list[int]]:
    tokens, lines, line, last = [], [], 1, 0
    for match in TOKEN.finditer(code):
        line += code.count("\n", last, match.start())
        last = match.start()
        tokens.append(match.group())
        lines.append(line)
    return tokens, lines


def matching(tokens: list[str], index: int, opener: str, closer: str) -> int:
    depth = 0
    for k in range(index, len(tokens)):
        if tokens[k] == opener:
            depth += 1
        elif tokens[k] == closer:
            depth -= 1
            if depth == 0:
                return k
    return len(tokens) - 1


def read_type(tokens: list[str], k: int) -> tuple[str | None, int]:
    """A type starting at k (modifiers skipped): returns its text and the index after it."""
    while k < len(tokens) and tokens[k] in MODIFIERS:
        k += 1
    if k >= len(tokens) or not re.match(r"[A-Za-z_]", tokens[k]):
        return None, k
    parts = [tokens[k]]
    k += 1
    while k + 1 < len(tokens) and tokens[k] == "::" and re.match(r"[A-Za-z_]", tokens[k + 1]):
        parts = [tokens[k + 1]]
        k += 2
    text = parts[0]
    if k < len(tokens) and tokens[k] == "<":
        depth, start = 0, k
        while k < len(tokens):
            depth += (tokens[k] == "<") - (tokens[k] == ">")
            k += 1
            if depth == 0:
                break
        text += "".join(tokens[start:k])
    while k < len(tokens) and tokens[k] in ("&", "@", "in", "out", "inout"):
        k += 1
    return text, k


def parse_params(tokens: list[str], open_index: int, close_index: int) -> list[tuple[str, str, bool, list[str]]]:
    """Type, name, whether there is a default, and the declaration tokens before it."""
    params, start, depth = [], open_index + 1, 0
    for k in range(open_index + 1, close_index + 1):
        depth += tokens[k] in "(<[" and 1 or (tokens[k] in ")>]" and -1) or 0
        if (tokens[k] == "," and depth == 0) or k == close_index:
            piece = tokens[start:k]
            start = k + 1
            if not piece:
                continue
            type_text, after = read_type(piece, 0)
            name = piece[after] if after < len(piece) and re.match(r"[A-Za-z_]", piece[after]) else ""
            declared = piece[:piece.index("=")] if "=" in piece else piece
            params.append((type_text or "", name, "=" in piece, declared))
    return params


def parse_unit(module: str, code: str, types: dict[str, ScriptType], namespaces: dict[str, dict[str, list[Member]]]) -> Unit:
    tokens, lines = tokenize(shipping_code(code))
    unit = Unit(module, tokens, lines)
    scopes: list[tuple[str, str | None]] = [("global", None)]
    k, statement = 0, 0
    while k < len(tokens):
        token = tokens[k]
        if token == "}":
            if len(scopes) > 1:
                scopes.pop()
            k += 1
            statement = k
            continue
        if token in MACROS and k + 1 < len(tokens) and tokens[k + 1] == "(":
            # Specifiers end with their line: some originals leave them unbalanced and still compile.
            line = lines[k]
            k = matching(tokens, k + 1, "(", ")") + 1
            if lines[k - 1] != line:
                k = next((i for i in range(statement, len(tokens)) if lines[i] > line), len(tokens))
            while k < len(tokens) and tokens[k] == ")" and lines[k] == line:
                k += 1
            statement = k
            continue
        if token not in (";", "{"):
            k += 1
            continue
        piece = tokens[statement:k]
        kind, owner = scopes[-1]
        cls = owner if kind == "class" else None
        namespace = owner if kind == "namespace" else None
        if token == ";":
            unit.statements.append((statement, k, cls, namespace))
            declare_statement(piece, cls, namespace, module, types, namespaces)
            k += 1
            statement = k
            continue
        head = piece[0] if piece else ""
        if head == "namespace" and len(piece) >= 2:
            scopes.append(("namespace", piece[1]))
        elif head in ("class", "struct") and len(piece) >= 2:
            parent = piece[3] if len(piece) >= 4 and piece[2] == ":" else None
            types.setdefault(piece[1], ScriptType(piece[1], head, parent, module))
            if namespace:
                namespaces.setdefault(namespace, {}).setdefault(piece[1], []).append(Member(piece[1], "type", piece[1], owner=module))
            scopes.append(("class", piece[1]))
        elif head == "enum" and len(piece) >= 2:
            types.setdefault(piece[1], ScriptType(piece[1], "enum", None, module))
            if namespace:
                namespaces.setdefault(namespace, {}).setdefault(piece[1], []).append(Member(piece[1], "type", piece[1], owner=module))
            k = matching(tokens, k, "{", "}")
        elif "(" in piece and kind in ("class", "namespace", "global"):
            member, params = declare_function(piece, cls, module)
            end = matching(tokens, k, "{", "}")
            if member is not None:
                target = types[cls].members if cls else namespaces.setdefault(namespace or "", {})
                target.setdefault(member.name, []).append(member)
                unit.bodies.append(Body(statement, end, cls, namespace, params))
            k = end
        else:
            k = matching(tokens, k, "{", "}")
        k += 1
        statement = k
    return unit


def mutable_reference(declared: list[str]) -> bool:
    """A `T&`, `&out` or `&inout` parameter: it needs a value the callee may write to."""
    return "&" in declared and "const" not in declared and declared[declared.index("&") + 1:][:1] != ["in"]


def declare_function(piece: list[str], cls: str | None, module: str) -> tuple[Member | None, dict[str, str]]:
    paren = piece.index("(")
    if paren < 1 or not re.match(r"[A-Za-z_]", piece[paren - 1]):
        return None, {}
    name = piece[paren - 1]
    type_text, _ = read_type(piece, 0)
    close = matching(piece, paren, "(", ")")
    params = parse_params(piece, paren, close)
    visibility = next((t for t in piece[:paren] if t in ("private", "protected")), "")
    is_constructor = cls is not None and name == cls
    member = Member(name, "method", normalize(type_text or "void") if not is_constructor else cls, sum(not d for _, _, d, _ in params),
                    len(params), cls or module, True, visibility, tuple(normalize(t) for t, _, _, _ in params),
                    True, tuple(mutable_reference(declared) for _, _, _, declared in params))
    return member, {n: t for t, n, _, _ in params if n}


def declare_statement(piece: list[str], cls: str | None, namespace: str | None, module: str,
                      types: dict[str, ScriptType], namespaces: dict[str, dict[str, list[Member]]]) -> None:
    if not piece or piece[0] in ("import", "default", "return", "typedef"):
        return
    if piece[0] in ("delegate", "event"):
        paren = piece.index("(") if "(" in piece else 0
        if paren > 1:
            types.setdefault(piece[paren - 1], ScriptType(piece[paren - 1], "delegate", None, module))
        return
    type_text, after = read_type(piece, 0)
    if type_text is None or after >= len(piece) or not re.match(r"[A-Za-z_]", piece[after]):
        return
    name = piece[after]
    literal_args = after + 2 < len(piece) and (piece[after + 2] in ('""', "n", "true", "false") or piece[after + 2][:1].isdigit())
    if after + 1 < len(piece) and piece[after + 1] == "(" and "=" not in piece[:after + 1] and not literal_args:
        member, _ = declare_function(piece, cls, module)
        if member is None:
            return
    else:
        visibility = next((t for t in piece[:after] if t in ("private", "protected")), "")
        member = Member(name, "property", normalize(type_text), owner=cls or module, visibility=visibility)
    target = types[cls].members if cls in types else namespaces.setdefault(namespace or "", {})
    target.setdefault(member.name, []).append(member)


# --- model and resolution ----------------------------------------------------------------------------------------------

class Model:
    def __init__(self, native: Native, sources: dict[str, str], strip):
        self.native = native
        self.types: dict[str, ScriptType] = {}
        self.namespaces: dict[str, dict[str, list[Member]]] = {}
        self.units = {rel: parse_unit(rel, strip(text), self.types, self.namespaces) for rel, text in sources.items()}
        self.script_mixins: dict[str, dict[str, list[Member]]] = {}
        for name, items in self.namespaces.get("", {}).items():
            for member in items:
                if member.kind == "method" and member.params and base_type(member.params[0]) not in PRIMITIVES | BUILTINS:
                    mixin = Member(name, "method", member.type, max(member.low - 1, 0), member.high - 1, member.owner, params=member.params[1:],
                                   script=True, mutable_refs=member.mutable_refs[1:])
                    self.script_mixins.setdefault(base_type(member.params[0]), {}).setdefault(name, []).append(mixin)
        self.observed: dict[str, dict[str, dict[tuple[str, int], set[str]]]] = {}
        self.observed_static: dict[tuple[str, str], dict[int, set[str]]] = {}
        self.observed_paths: dict[str, dict[str, dict[tuple[str, int], set[str]]]] = {}
        self._members: dict[str, dict[str, list[Member]]] = {}
        self._children: dict[str, set[str]] | None = None
        self._owners: dict[str, set[str]] | None = None
        self.learning = False
        self.learned: dict[tuple[str, str], set[str]] = {}
        # Value types the originals give expressions no signature types, keyed by (form, owner, name, argument types).
        self.typed: dict[tuple, set[str]] = {}
        self.typing = False
        self.type_names = native.types | native.type_names | set(self.types) | PRIMITIVES | BUILTINS

    # members ----------------------------------------------------------------------------------------------------------
    def chain(self, name: str) -> tuple[list[str], bool]:
        """The type and its ancestors; complete when every link is known up to UObject or a parentless script struct."""
        seen, current = [], name
        while current and current not in seen:
            seen.append(current)
            script = self.types.get(current)
            if script is not None:
                if script.parent is None:
                    return seen, script.kind in ("struct", "enum")
                current = script.parent
            elif current in self.native.types:
                if current == "UObject":
                    return seen, True
                current = self.native.parents.get(current)
            else:
                return seen, False
        return seen, False

    def members(self, name: str) -> dict[str, list[Member]]:
        if name not in self._members:
            found: dict[str, list[Member]] = {}
            for link in self.chain(name)[0]:
                sources = [self.types[link].members] if link in self.types else []
                sources += [self.native.members.get(link, {}), self.native.mixins.get(link, {}), self.script_mixins.get(link, {})]
                for source in sources:
                    for member, items in source.items():
                        found.setdefault(member, []).extend(items)
            self._members[name] = found
        return self._members[name]

    @staticmethod
    def names_for(member: str, kind: str) -> list[str]:
        if kind == "call":
            return [member]
        return [member, ("Set" if kind == "assign" else "Get") + member]

    def lookup(self, type_name: str, member: str, kind: str) -> list[Member]:
        found = self.members(type_name)
        if kind == "call":
            return found.get(member, [])
        accessor = self.names_for(member, kind)[1]
        return found.get(member, []) + [m for m in found.get(accessor, []) if m.kind == "method" and m.low <= (kind == "assign")]

    def is_component(self, name: str) -> bool:
        return "UActorComponent" in self.chain(name)[0]

    def related(self, name: str) -> set[str]:
        """The type, its ancestors and its descendants: a member used on any of them may live on the type."""
        if self._children is None:
            self._children = {}
            edges = list(self.native.parents.items()) + [(t.name, t.parent) for t in self.types.values() if t.parent]
            for child, parent in edges:
                self._children.setdefault(parent, set()).add(child)
        found, pending = set(self.chain(name)[0]), [name]
        while pending:
            for child in self._children.get(pending.pop(), ()):
                if child not in found:
                    found.add(child)
                    pending.append(child)
        return found

    def owners(self, member: str, kind: str) -> set[str]:
        """Every class that binds the member, wherever it is."""
        if self._owners is None:
            self._owners = {}
            sources = [(cls, members) for cls, members in self.native.members.items()]
            sources += list(self.native.mixins.items()) + list(self.script_mixins.items())
            sources += [(name, t.members) for name, t in self.types.items() if t.kind in ("class", "struct")]
            for cls, members in sources:
                for name in members:
                    self._owners.setdefault(name, set()).add(cls)
        found = set()
        for name in self.names_for(member, kind):
            found |= self._owners.get(name, set())
        return found

    # observations from the original scripts ---------------------------------------------------------------------------
    def observe(self, accesses: list[Access]) -> None:
        for access in accesses:
            if access.kind == "static":
                self.observed_static.setdefault((access.receiver, access.member), {}).setdefault(access.argc, set()).add(access.module)
            elif access.type:
                slot = self.observed.setdefault(base_type(access.type), {}).setdefault(access.member, {})
                slot.setdefault((access.kind, access.argc), set()).add(access.module)
            elif access.anchor:
                slot = self.observed_paths.setdefault(access.anchor[0], {}).setdefault(access.anchor[1], {})
                slot.setdefault((access.kind, access.argc), set()).add(access.module)

    def seen(self, types, member: str, kind: str, argc: int | None, module: str) -> bool:
        """Whether another original script uses the member this way on one of the types; reads and writes count alike."""
        kinds = {kind} if kind == "call" else {"property", "assign"}
        for name in types:
            for (seen_kind, seen_argc), modules in self.observed.get(name, {}).get(member, {}).items():
                if seen_kind in kinds and (argc is None or seen_argc == argc) and modules - {module}:
                    return True
        return False

    # verdicts ---------------------------------------------------------------------------------------------------------
    def analyze(self, rel: str) -> list[Access]:
        unit = self.units[rel]
        accesses: list[Access] = []
        for body in unit.bodies:
            Resolver(self, unit, body, accesses).run()
        return accesses

    def judge(self, accesses: list[Access]) -> list[Access]:
        for access in accesses:
            if access.kind == "static":
                access.verdict, access.detail = self.static_verdict(access.receiver, access.member, access.argc > 0 or access.call, access.argc, access.module)
            else:
                access.verdict, access.detail, _ = self.verdict(access.type, access.member, access.kind, access.argc, access.context, access.module)
                if not access.type and access.anchor:
                    access.verdict, access.detail = self.path_verdict(access)
        return accesses

    def visible(self, member: Member, context: str | None) -> bool:
        if member.visibility == "private":
            return member.owner == context
        if member.visibility == "protected":
            return context is not None and member.owner in self.chain(context)[0]
        return True

    def verdict(self, type_text: str | None, member: str, kind: str, argc: int, context: str | None, module: str = "") -> tuple[str, str, str | None]:
        if not type_text:
            return "undetermined", "receiver type not resolved", None
        name = base_type(type_text)
        chain, complete = self.chain(name)
        candidates = self.lookup(name, member, kind)
        seen_here = self.seen(chain, member, kind, argc if kind == "call" else None, module)
        if candidates:
            if kind == "call":
                fits = [m for m in candidates if m.kind != "method" or m.low <= argc <= m.high]
                if not fits and not seen_here:
                    shapes = sorted({(m.low, m.high) for m in candidates if m.kind == "method"})
                    message = f"{name}.{member}() takes {shapes} argument(s), called with {argc}"
                    if any(m.owner in self.types or m.owner.endswith(".as") for m in candidates):
                        return "incompatible", message, None
                    return "undetermined", message + "; native bindings may add overloads the cache does not list", None
                candidates = fits or candidates
            if all(not m.shipping for m in candidates) and not seen_here:
                return "incompatible", f"{name}.{member} is only bound in development builds (absent from the shipping executable)", None
            visible = [m for m in candidates if self.visible(m, context)]
            if not visible and not seen_here:
                return "incompatible", f"{name}.{member} is {candidates[0].visibility} to {candidates[0].owner}", None
            first = (visible or candidates)[0]
            return "proven", f"declared on {first.owner}", self.member_type(first, type_text)
        if seen_here:
            return "proven", "used the same way by other original scripts", None
        # Binds.Cache lists every reflected method but not every property, so only a call can be proven unbound.
        owners = self.owners(member, kind) if kind == "call" else set()
        unexplained = [t for t in self.related(name) if not owners & set(self.chain(t)[0])]
        if owners and complete and not self.seen(unexplained, member, kind, None, module):
            return "incompatible", (f"{member} is bound only on {', '.join(sorted(owners)[:4])}; {' -> '.join(chain)} does not derive from "
                                    f"{'it' if len(owners) == 1 else 'them'} and no original script uses it on this type"), None
        return "undetermined", f"{name}.{member} is not in the bindings and no original script uses it on {name} or its ancestors", None

    def path_verdict(self, access: Access) -> tuple[str, str]:
        """A chain whose type is lost after a known type is proven when another original runs the same path on that
        type or one of its ancestors."""
        anchor, path = access.anchor
        for link in self.chain(anchor)[0]:
            for (kind, argc), modules in self.observed_paths.get(link, {}).get(path, {}).items():
                if kind == access.kind and argc == access.argc and modules - {access.module}:
                    return "proven", f"other original scripts use {link}.{path} the same way"
        return "undetermined", f"the type after {anchor} is not known and no original script uses {anchor}.{path}"

    def static_verdict(self, qualifier: str, name: str, is_call: bool, argc: int, module: str = "") -> tuple[str, str]:
        seen = any(modules - {module} for count, modules in self.observed_static.get((qualifier, name), {}).items() if count == argc)
        found = self.namespaces.get(qualifier, {}).get(name, []) + self.native.namespaces.get(qualifier, {}).get(name, [])
        if found:
            methods = [m for m in found if m.kind == "method"]
            if is_call and methods and not any(m.low <= argc <= m.high for m in methods) and not seen:
                return "incompatible", f"{qualifier}::{name}() takes {sorted({(m.low, m.high) for m in methods})} argument(s), called with {argc}"
            if all(not m.shipping for m in found) and not seen:
                return "incompatible", f"{qualifier}::{name} is only bound in development builds"
            return "proven", "declared"
        if name == "StaticClass" or (is_call and name in COMPONENT_GETTERS and self.is_component(qualifier)):
            return "proven", "generated for every class"
        script = self.types.get(qualifier)
        if script is not None and script.kind == "enum" or name in self.native.enums.get(qualifier, ()):
            return "proven", "enum value"
        if seen:
            return "proven", "used the same way by other original scripts"
        if qualifier in self.namespaces and qualifier not in self.native.namespaces and qualifier not in self.native.types:
            return "incompatible", f"{qualifier}::{name} is not declared in any script namespace {qualifier}"
        return "undetermined", f"{qualifier}::{name} is not in the bindings and no original script uses it"

    def result_type(self, type_text: str | None, member: str, kind: str, argc: int) -> str | None:
        if not type_text:
            return None
        candidates = self.lookup(base_type(type_text), member, kind)
        fits = [m for m in candidates if kind != "call" or m.kind != "method" or m.low <= argc <= m.high] or candidates
        if fits:
            return self.member_type(fits[0], type_text)
        if kind != "call" or argc == 0:
            for link in self.chain(base_type(type_text))[0]:
                learned = self.learned.get((link, member), set())
                if len(learned) == 1:
                    return next(iter(learned))
        return None

    def learn_types(self, modules) -> None:
        """Member types the originals declare for members the bindings do not list; only unambiguous ones are used."""
        self.learning = True
        for rel in modules:
            self.analyze(rel)
        self.learning = False

    def qualified_type(self, qualifier: str, name: str, is_call: bool) -> str | None:
        for source in (self.namespaces.get(qualifier, {}), self.native.namespaces.get(qualifier, {})):
            for member in source.get(name, []):
                return member.type if member.type != "void" else None
        if name == "StaticClass":
            return "UClass"
        if is_call and name in COMPONENT_GETTERS and self.is_component(qualifier):
            return qualifier
        script = self.types.get(qualifier)
        if script is not None and script.kind == "enum" or qualifier.startswith("E"):
            return qualifier
        return None

    def member_type(self, member: Member, receiver: str) -> str | None:
        result = member.type
        if result in ("void", ""):
            return None
        if result in ("T", "Element") and type_args(receiver):
            return type_args(receiver)[0]
        return result


class Resolver:
    def __init__(self, model: Model, unit: Unit, body: Body, out: list[Access]):
        self.model, self.unit, self.body, self.out = model, unit, body, out
        self.tokens = unit.tokens
        self.locals: dict[str, list[tuple[int, str]]] = {}
        self.recording = False
        self.last: tuple[str, str] | None = None

    def run(self) -> None:
        tokens, body = self.tokens, self.body
        brace = body.start
        while brace < body.end and tokens[brace] != "{":
            brace += 1
        self.collect_locals(brace, body.end)
        recorded: set[int] = set()
        for k in range(brace, body.end):
            token = tokens[k]
            prev = tokens[k - 1]
            string_group = token == "(" and tokens[k + 1] == '""' and not re.match(r"[A-Za-z_]", prev)
            if prev in (".", "::") or not (re.match(r"[A-Za-z_]", token) or token == '""' or string_group):
                continue
            self.resolve(k, recorded)
        for k in range(brace, body.end):
            if tokens[k] == "." and k + 1 < len(tokens) and re.match(r"[A-Za-z_]", tokens[k + 1]) and k not in recorded \
                    and not re.match(r"\d", tokens[k - 1]):
                self.record(k, "<expression>", None, recorded)

    def collect_locals(self, start: int, end: int) -> None:
        tokens = self.tokens
        k = start
        while k < end:
            token = tokens[k]
            if (token in self.model.type_names or token in ("const",)) and tokens[k - 1] not in (".", "::", "new"):
                type_text, after = read_type(tokens, k)
                if type_text and after < end and re.match(r"[A-Za-z_]", tokens[after]) and tokens[after + 1] in INIT_END \
                        and base_type(type_text) in self.model.type_names and tokens[after] not in self.model.type_names:
                    declared = type_text
                    if base_type(type_text) == "auto" and tokens[after + 1] == "=":
                        declared = self.expression_type(after + 2) or ""
                    elif base_type(type_text) == "auto" and tokens[after + 1] == ":":
                        container, _ = self.resolve(after + 2, set(), record=False)
                        arguments = type_args(container) if container else []
                        declared = arguments[0] if arguments and base_type(container) in ("TArray", "TSet") else ""
                    elif tokens[after + 1] == "=" and self.model.learning:
                        self.learn(after + 2, type_text)
                    if declared:
                        self.locals.setdefault(tokens[after], []).append((after, declared))
                    k = after
            k += 1

    def learn(self, k: int, declared: str) -> None:
        """`Type Var = Receiver.Member;` in an original tells the type of a member the bindings do not list."""
        self.last = None
        result, end = self.resolve(k, set(), record=False)
        if result is None and self.last is not None and end < len(self.tokens) and self.tokens[end] == ";" \
                and "<" not in self.last[0] and base_type(self.last[0]) not in BUILTINS:
            receiver, member = self.last
            self.model.learned.setdefault((base_type(receiver), member), set()).add(normalize(declared))

    def variable(self, name: str, at: int) -> str | None:
        for position, declared in reversed(self.locals.get(name, [])):
            if position < at:
                return declared
        if name in self.body.params:
            return self.body.params[name]
        if self.body.cls:
            for member in self.model.members(self.body.cls).get(name, []):
                if member.kind == "property":
                    return member.type
        for namespace in (self.body.namespace, ""):
            for member in self.model.namespaces.get(namespace or "", {}).get(name, []):
                if member.kind == "property":
                    return member.type
        return None

    def expression_type(self, k: int) -> str | None:
        result = self.resolve(k, set(), record=False)
        end = result[1]
        return result[0] if end < len(self.tokens) and self.tokens[end] in (";", ",", ")") else None

    def call_args(self, open_index: int) -> tuple[int, int]:
        close = matching(self.tokens, open_index, "(", ")")
        inner = self.tokens[open_index + 1:close]
        count = 0 if not inner else 1 + sum(1 for i, t in enumerate(inner) if t == "," and self.depth(inner, i) == 0)
        return count, close

    @staticmethod
    def depth(tokens: list[str], index: int) -> int:
        depth = 0
        for t in tokens[:index]:
            depth += (t in "([{") - (t in ")]}")
        return depth

    def primary(self, k: int) -> tuple[str | None, int]:
        tokens, model = self.tokens, self.model
        token = tokens[k]
        nxt = tokens[k + 1] if k + 1 < len(tokens) else ""
        if token == '""':
            return "FString", k + 1
        if token == "(" and nxt == '""':
            return "FString", matching(tokens, k, "(", ")") + 1
        if token == "n" and nxt == '""':
            return "FName", k + 2
        if token == "this":
            return self.body.cls, k + 1
        if token == "Cast" and nxt == "<":
            close = matching(tokens, k + 1, "<", ">")
            target = "".join(tokens[k + 2:close])
            if close + 1 < len(tokens) and tokens[close + 1] == "(":
                return target, matching(tokens, close + 1, "(", ")") + 1
            return None, close + 1
        if nxt == "::":
            qualifier, k2 = token, k + 2
            while k2 + 1 < len(tokens) and tokens[k2 + 1] == "::":
                qualifier, k2 = tokens[k2], k2 + 2
            name = tokens[k2] if k2 < len(tokens) else ""
            after = k2 + 1
            if name == "n" and after < len(tokens) and tokens[after] == '""':
                return "FName", after + 1
            is_call = after < len(tokens) and tokens[after] == "("
            argc, close = self.call_args(after) if is_call else (0, after - 1)
            if self.recording:
                self.out.append(Access(self.unit.module, self.unit.lines[k], qualifier, name, "static", argc, None, "", "", self.body.cls, is_call))
            return model.qualified_type(qualifier, name, is_call), close + 1
        if nxt == "(":
            end = self.call_args(k + 1)[1] + 1
            if token in model.type_names and token not in PRIMITIVES:
                return token, end
            if self.body.cls:
                for member in model.lookup(self.body.cls, token, "call"):
                    if member.kind == "method":
                        return model.member_type(member, self.body.cls), end
            for namespace in (self.body.namespace, ""):
                for member in model.namespaces.get(namespace or "", {}).get(token, []):
                    if member.kind == "method":
                        return (member.type if member.type != "void" else None), end
            return None, end
        if token in model.type_names and nxt not in (".",):
            return None, k + 1
        return self.variable(token, k), k + 1

    def resolve(self, k: int, recorded: set[int], record: bool = True) -> tuple[str | None, int]:
        tokens = self.tokens
        self.recording = record
        first = k
        current, k = self.primary(k)
        self.recording = False
        anchor, path = None, []
        if current is None and self.body.cls and k == first + 1 and re.match(r"[A-Za-z_]", tokens[first]) \
                and tokens[first] not in self.locals and tokens[first] not in self.body.params and tokens[first] not in self.model.type_names:
            anchor, path = self.body.cls, [tokens[first]]
        while k < len(tokens):
            if tokens[k] == "." and k + 1 < len(tokens) and re.match(r"[A-Za-z_]", tokens[k + 1]):
                member = tokens[k + 1]
                kind, argc = self.member_kind(k)
                self.last = (current, member) if current and argc == 0 else None
                if current:
                    anchor, path = current, []
                path.append(member)
                if record:
                    current = self.record(k, self.receiver_text(k), current, recorded,
                                          (base_type(anchor), ".".join(path)) if anchor and not current else None)
                else:
                    current = self.member_type(current, k)
                k = self.after_member(k)
            elif tokens[k] == "[":
                close = matching(tokens, k, "[", "]")
                args = type_args(current) if current else []
                current = args[-1] if args and base_type(current) in ("TArray", "TMap", "TPerPlayer", "TSet") else None
                anchor, path = None, []
                k = close + 1
            else:
                break
        return current, k

    def receiver_text(self, dot: int) -> str:
        tokens, k = self.tokens, dot - 1
        while k > 0:
            if tokens[k] in (")", "]"):
                opener = "(" if tokens[k] == ")" else "["
                depth = 0
                while k > 0:
                    depth += (tokens[k] == tokens[k] and tokens[k] in ")]") - (tokens[k] == opener)
                    if depth == 0:
                        break
                    k -= 1
                k -= 1
                if k > 0 and tokens[k] == ">":
                    while k > 0 and tokens[k] != "<":
                        k -= 1
                    k -= 1
                if not re.match(r"[A-Za-z_]", tokens[k]):
                    k += 1
                    break
            if not (re.match(r"[A-Za-z_]", tokens[k]) or tokens[k] == '""'):
                k += 1
                break
            if tokens[k - 1] not in (".", "::"):
                break
            k -= 2
        return "".join(tokens[max(k, 0):dot])

    def after_member(self, dot: int) -> int:
        k = dot + 2
        if k < len(self.tokens) and self.tokens[k] == "(":
            k = matching(self.tokens, k, "(", ")") + 1
        return k

    def member_kind(self, dot: int) -> tuple[str, int]:
        k = dot + 2
        if k < len(self.tokens) and self.tokens[k] == "(":
            return "call", self.call_args(k)[0]
        if k < len(self.tokens) and self.tokens[k] == "=" and self.tokens[k + 1] != "=":
            return "assign", 0
        return "property", 0

    def member_type(self, current: str | None, dot: int) -> str | None:
        kind, argc = self.member_kind(dot)
        return self.model.result_type(current, self.tokens[dot + 1], kind, argc)

    def record(self, dot: int, receiver: str, current: str | None, recorded: set[int], anchor=None) -> str | None:
        recorded.add(dot)
        kind, argc = self.member_kind(dot)
        member = self.tokens[dot + 1]
        self.out.append(Access(self.unit.module, self.unit.lines[dot], receiver, member, kind, argc, current, "", "", self.body.cls, anchor=anchor))
        return self.model.result_type(current, member, kind, argc)
