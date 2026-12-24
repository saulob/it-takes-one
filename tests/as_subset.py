"""Runs single production AngelScript functions written in a small subset (if/else, for, return, local declarations, boolean and
comparison operators, member access, array indexing, enum values, string methods) by translating them to Python line by line, so a test
exercises the shipped rule itself instead of a mirror of it. Anything outside the subset raises instead of guessing.
"""
import copy
import math
import re

TYPES = r"(?:const\s+)?(?:void|bool|int|uint|float|FString|FVector|FName|E\w+|F\w+|U\w+|A\w+)&?"
BARE_DECLARATION = re.compile(r"^(\s*)(TArray<[^;]+>|F\w+|U\w+|A\w+)\s+(\w+);$")
RANGE_FOR = re.compile(r"^for \((?:" + TYPES + r")\s+(\w+) : (.+)\)$")
COUNTED_FOR = re.compile(r"^for \(int (\w+) = ([^;]+); ([^;]+); (?:\+\+(\w+)|(\w+) ([+-])= ([^;]+))\)$")
DECLARATION = re.compile(r"^(\s*)" + TYPES + r"\s+(\w+)\s*=\s*(.+);$")
SIGNATURE = re.compile(r"^\s*(?:private\s+)?(?:" + TYPES + r")\s+(\w+)\s*\(([^)]*)\)\s*(?:const)?\s*$")


class Text(str):
    def Contains(self, other):
        return str(other) in self

    def IsEmpty(self):
        return len(self) == 0

    def ToLower(self):
        return Text(self.lower())

    def StartsWith(self, other):
        return self.startswith(other)

    def EndsWith(self, other):
        return self.endswith(other)

    def Find(self, other, SearchDir=None):
        return self.rfind(str(other)) if SearchDir == "ESearchDir::FromEnd" else self.find(str(other))

    def Left(self, count):
        return Text(self[:max(0, count)])

    def RightChop(self, count):
        return Text(self[max(0, count):])

    def Mid(self, start, count):
        return Text(self[start:start + count])

    def ToString(self):
        return self

    def Len(self):
        return len(self)

    def __add__(self, other):
        return Text(str.__add__(self, str(other)))

    def __radd__(self, other):
        return Text(str(other) + str(self))


class Vector:
    def __init__(self, x=0.0, y=0.0, z=0.0):
        self.X, self.Y, self.Z = float(x), float(y), float(z)

    def Distance(self, other):
        return math.dist((self.X, self.Y, self.Z), (other.X, other.Y, other.Z))

    def Dist2D(self, other):
        return math.hypot(self.X - other.X, self.Y - other.Y)

    def DistSquared2D(self, other):
        return self.Dist2D(other) ** 2

    def IsZero(self):
        return self.X == self.Y == self.Z == 0.0

    def __add__(self, other):
        return Vector(self.X + other.X, self.Y + other.Y, self.Z + other.Z)

    def __sub__(self, other):
        return Vector(self.X - other.X, self.Y - other.Y, self.Z - other.Z)

    def __mul__(self, scale):
        return Vector(self.X * scale, self.Y * scale, self.Z * scale)

    def __truediv__(self, scale):
        return self * (1.0 / scale)

    def DotProduct(self, other):
        return self.X * other.X + self.Y * other.Y + self.Z * other.Z

    def Size(self):
        return math.sqrt(self.DotProduct(self))

    def GetSafeNormal(self):
        size = self.Size()
        return self * (1.0 / size) if size > 1e-4 else Vector()

    def IsNearlyZero(self):
        return self.Size() < 1e-4

    def CrossProduct(self, other):
        return Vector(self.Y * other.Z - self.Z * other.Y, self.Z * other.X - self.X * other.Z, self.X * other.Y - self.Y * other.X)

    def ConstrainToPlane(self, normal):
        return self - normal * self.DotProduct(normal)

    def Size2D(self):
        return math.hypot(self.X, self.Y)

    def RotateAngleAxis(self, degrees, axis):
        """Around the vertical, as FVector::RotateAngleAxis with UpVector."""
        turn = math.radians(degrees)
        return Vector(self.X * math.cos(turn) - self.Y * math.sin(turn), self.X * math.sin(turn) + self.Y * math.cos(turn), self.Z)

    def GetSafeNormal2D(self):
        size = self.Size2D()
        return Vector(self.X / size, self.Y / size) if size > 1e-4 else Vector()


Vector.ZeroVector, Vector.UpVector, Vector.ForwardVector = Vector(), Vector(0, 0, 1), Vector(1, 0, 0)


class Array(list):
    def Num(self):
        return len(self)

    def Add(self, value):
        self.append(value)

    def Empty(self):
        self.clear()

    def Last(self):
        return self[-1]

    def IsValidIndex(self, index):
        return 0 <= index < len(self)

    def Swap(self, first, second):
        self[first], self[second] = self[second], self[first]

    def RemoveAt(self, index):
        del self[index]

    def Contains(self, value):
        return value in self

    def FindIndex(self, value):
        return next((i for i, held in enumerate(self) if held is value), -1)


class Names(dict):
    """Enum ordinals plus the scoped names of a module: `Own::X` becomes `X`, any other `Scope::X` becomes `Scope.X`."""

    def __init__(self, own, values):
        super().__init__(values)
        self.own = own

    def __contains__(self, token):
        return True

    def __getitem__(self, token):
        if super().__contains__(token):
            return super().__getitem__(token)
        scope, name = token.split("::")
        return name if scope == self.own else f"{scope}.{name}"


def counted(start, condition, step):
    value = start
    while condition(value):
        yield value
        value = step(value)


class Struct:
    """A script struct: fields set by keyword, value semantics through copy on assignment."""

    def __init__(self, **fields):
        self.__dict__.update({k: Text(v) if isinstance(v, str) else v for k, v in fields.items()})

    def __setattr__(self, name, value):
        super().__setattr__(name, Text(value) if isinstance(value, str) else value)


def enums(*sources):
    """Enum value names to their ordinal, from `enum EName { A, B }` blocks in the given sources."""
    values = {}
    for text in sources:
        for name, body in re.findall(r"enum\s+(\w+)\s*\{([^}]*)\}", text):
            for index, member in enumerate(m.strip() for m in body.split(",") if m.strip()):
                values[f"{name}::{member}"] = index
    return values


def constants(text):
    found = {}
    for kind, name, value in re.findall(r"const\s+(float|int)\s+(\w+)\s*=\s*(-?[\d.]+)f?;", text):
        found[name] = float(value) if kind == "float" else int(value)
    for name, value in re.findall(r'const\s+FString\s+(\w+)\s*=\s*"([^"\\]*)";', text):
        found[name] = Text(value)
    return found


def function_text(text, name):
    """The full text of `name`'s definition, signature to closing brace."""
    match = re.search(r"^[ \t]*(?:private\s+)?(?:" + TYPES + r")\s+" + name + r"\s*\([^)]*\)\s*(?:const)?\s*\n", text, re.M)
    if not match:
        raise LookupError(f"function {name} not found")
    depth = 0
    for index in range(match.end(), len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[match.start():index + 1]
    raise LookupError(f"function {name} not closed")


def _expression(code, enum_values):
    strings = []

    def keep(match):
        strings.append(match.group(1))
        return f"__S{len(strings) - 1}__"

    code = re.sub(r'(?:\bn)?"([^"\\]*)"', keep, code)
    code = re.sub(r"\bCast<(\w+)>\(", r"Cast('\1', ", code)
    code = re.sub(r"\b(\w+::\w+)\b", lambda m: _enum(m.group(1), enum_values), code)
    code = re.sub(r"(\d+(?:\.\d*)?)f\b", r"\1", code)
    code = code.replace("&&", " and ").replace("||", " or ")
    code = re.sub(r"!(?!=)", " not ", code)
    code = re.sub(r"\btrue\b", "True", code)
    code = re.sub(r"\bfalse\b", "False", code)
    code = re.sub(r"\bnullptr\b", "None", code)
    if "?" in code:
        code = _conditional(code)
    if re.search(r"[{};?]|\+\+|--", code):
        raise ValueError(f"outside the subset: {code}")
    return re.sub(r"__S(\d+)__", lambda m: "_Text(" + repr(strings[int(m.group(1))]) + ")", code)


def _conditional(code):
    """C conditionals as Python ones, inside every parenthesis and argument on its own."""
    groups, flat, index = [], "", 0
    while index < len(code):
        if code[index] not in "([":
            flat += code[index]
            index += 1
            continue
        start, depth = index, 0
        while True:
            depth += {"(": 1, "[": 1, ")": -1, "]": -1}.get(code[index], 0)
            index += 1
            if depth == 0:
                break
        groups.append(code[start] + _conditional(code[start + 1:index - 1]) + code[index - 1])
        flat += f"\0{len(groups) - 1}\0"
    parts = []
    for part in flat.split(","):
        if "?" in part:
            condition, rest = part.split("?", 1)
            if "?" in rest:
                raise ValueError(f"nested conditional outside the subset: {code}")
            chosen, other = re.split(r"(?<!:):(?!:)", rest, maxsplit=1)
            part = f" ({chosen.strip()} if {condition.strip()} else {other.strip()})"
        parts.append(part)
    return re.sub("\0(\\d+)\0", lambda m: groups[int(m.group(1))], ",".join(parts))


def _enum(token, enum_values):
    if token in enum_values:
        return str(enum_values[token])
    return repr(token)


def _logical_lines(lines):
    """Physical lines joined into statements: an unbalanced parenthesis or a missing semicolon continues the statement."""
    joined, pending = [], None
    for raw in lines:
        stripped = raw.strip()
        if pending is not None:
            pending += " " + stripped
        elif stripped and not stripped.startswith("//"):
            pending = raw.rstrip()
        else:
            continue
        body = pending.strip()
        code = re.sub(r'"[^"\\]*"', '""', body)
        if code.count("(") > code.count(")"):
            continue
        if body not in ("{", "}", "else") and not body.startswith(("if ", "else if ", "for ", "while ")) and not body.endswith(";"):
            continue
        joined.append(pending)
        pending = None
    if pending is not None:
        raise ValueError(f"unterminated statement: {pending}")
    return joined


def translate(text, name, enum_values):
    source = function_text(text, name)
    lines = source.splitlines()
    signature = SIGNATURE.match(lines[0])
    if not signature:
        raise ValueError(f"signature outside the subset: {lines[0]}")
    given = [p.split("=", 1) for p in signature.group(2).split(",") if p.strip()]
    params = [p[0].strip().split()[-1].lstrip("&") for p in given]
    heads = [name_ if len(p) == 1 else f"{name_}={_expression(p[1].strip(), enum_values)}" for name_, p in zip(params, given)]
    base = len(lines[0]) - len(lines[0].lstrip("\t"))
    out = [f"def {name}({', '.join(heads)}):"]
    for raw in _logical_lines(lines[1:]):
        stripped = raw.strip()
        if stripped in ("{", "}"):
            continue
        indent = "    " * (len(raw) - len(raw.lstrip("\t")) - base)
        if m := re.match(r"^else if \((.*)\)$", stripped):
            out.append(f"{indent}elif {_expression(m.group(1), enum_values)}:")
        elif m := re.match(r"^if \((.*)\)$", stripped):
            out.append(f"{indent}if {_expression(m.group(1), enum_values)}:")
        elif m := re.match(r"^while \((.*)\)$", stripped):
            out.append(f"{indent}while {_expression(m.group(1), enum_values)}:")
        elif stripped == "else":
            out.append(f"{indent}else:")
        elif m := RANGE_FOR.match(stripped):
            out.append(f"{indent}for {m.group(1)} in list({_expression(m.group(2), enum_values)}):")
        elif m := COUNTED_FOR.match(re.sub(r"; --(\w+)\)$", r"; \1 -= 1)", stripped)):
            name_, step = m.group(1), f"+ {_expression('1', enum_values)}" if m.group(4) else f"{m.group(6)} {_expression(m.group(7), enum_values)}"
            if (m.group(4) or m.group(5)) != name_:
                raise ValueError(f"loop outside the subset in {name}: {stripped}")
            out.append(f"{indent}for {name_} in _counted({_expression(m.group(2), enum_values)}, "
                       f"lambda {name_}: {_expression(m.group(3), enum_values)}, lambda {name_}: {name_} {step}):")
        elif stripped in ("continue;", "break;"):
            out.append(f"{indent}{stripped[:-1]}")
        elif m := BARE_DECLARATION.match(raw):
            kind = m.group(2)
            out.append(f"{indent}{m.group(3)} = " + ("_Array()" if kind.startswith("TArray") else f"{kind}()" if kind.startswith("F") else "None"))
        elif m := re.match(r"^(\+\+|--)([\w.]+);$", stripped):
            out.append(f"{indent}{m.group(2)} {m.group(1)[0]}= 1")
        elif m := re.match(r"^return(?: (.*))?;$", stripped):
            out.append(f"{indent}return {_expression(m.group(1) or 'None', enum_values)}")
        elif m := DECLARATION.match(raw):
            out.append(f"{indent}{m.group(2)} = _copy({_expression(m.group(3), enum_values)})")
        elif m := re.match(r"^([\w.]+(?:\[[^=]+\](?:\.\w+)*)?)\s*([+-]?=)(?!=)\s*(.+);$", stripped):
            out.append(f"{indent}{m.group(1)} {m.group(2)} {_expression(m.group(3), enum_values)}")
        elif re.match(r"^[\w.:]+\(.*\);$", stripped):
            out.append(f"{indent}{_expression(stripped[:-1], enum_values)}")
        else:
            raise ValueError(f"statement outside the subset in {name}: {stripped}")
    local = set(params) | {m.group(1) for line in out for m in re.finditer(r"^\s*(?:for )?(\w+) (?:= _copy\(|= _Array|in )", line)}
    local |= {m.group(3) for raw in _logical_lines(lines[1:]) if (m := BARE_DECLARATION.match(raw))}
    members = {m.group(1) for line in out[1:] if (m := re.match(r"^\s*(\w+) [+-]?= ", line))} - local
    if members:
        out.insert(1, f"    global {', '.join(sorted(members))}")
    return "\n".join(out)


def _copy(value):
    return copy.copy(value) if isinstance(value, Struct) else value


def load(text, names, enum_values=None, scope=None):
    """Python callables for the named functions of one source, sharing one scope (constants, helpers, members)."""
    enum_values = enum_values if enum_values is not None else enums(text)
    namespace = {"Text": Text, "_Text": Text, "FString": Text, "_copy": _copy, "_counted": counted, "_Array": Array, "FVector": Vector, **constants(text), **(scope or {})}
    for name in names:
        exec(translate(text, name, enum_values), namespace)
    return {name: _wrap(namespace[name]) for name in names}, namespace


def _wrap(function):
    def call(*args):
        return function(*[Text(a) if isinstance(a, str) else a for a in args])
    call.__name__ = function.__name__
    return call
