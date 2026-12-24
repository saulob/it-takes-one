#!/usr/bin/env python3
"""Statement parser and the diagnostics of the game's script compiler that api_model can decide; not a compiler.

A finding needs every type involved to be known: an unresolved type silences the rule. No shipping-compiled original may
trigger a rule; a rule that reports one is wrong and does not belong here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import api_model
from api_model import Body, Model, Unit, base_type, read_type, type_args

INTEGERS = {"int", "int8", "int16", "int32", "int64", "uint", "uint8", "uint16", "uint32", "uint64"}
FLOATS = {"float", "float32", "float64", "double"}
NUMBERS = INTEGERS | FLOATS
CASTS = NUMBERS | {"bool"}
VECTORS = {"FVector", "FVector2D", "FRotator", "FLinearColor", "FQuat"}
OBJECT_PROPERTIES = {"Name": "FName", "Class": "UClass"}
FIELDS = {"FVector": {"X", "Y", "Z"}, "FVector2D": {"X", "Y"}, "FRotator": {"Pitch", "Yaw", "Roll"}, "FLinearColor": {"R", "G", "B", "A"}}
# Return types of the string binds, which Binds.Cache does not list.
STRING_RESULTS = {"Len": "int", "Find": "int", "Left": "FString", "Right": "FString", "Mid": "FString", "LeftChop": "FString",
                  "RightChop": "FString", "ToString": "FString", "ToUpper": "FString", "ToLower": "FString", "IsEmpty": "bool",
                  "StartsWith": "bool", "EndsWith": "bool", "Contains": "bool", "Split": "bool", "IsNone": "bool"}
NULL = "nullptr"
BINARY = (("||", "^^", "or", "xor"), ("&&", "and"), ("|",), ("^",), ("&",), ("==", "!=", "is", "!is"), ("<", ">", "<=", ">="),
          ("<<", ">>"), ("+", "-"), ("*", "/", "%"))
TWO = {("=", "="), ("!", "="), ("<", "="), (">", "="), ("+", "="), ("-", "="), ("*", "="), ("/", "="), ("|", "="), ("&", "="),
       ("%", "="), ("+", "+"), ("-", "-"), ("<", "<")}
ASSIGN = {"=", "+=", "-=", "*=", "/=", "|=", "&=", "%=", "^="}


class Unparsed(Exception):
    pass


@dataclass
class Finding:
    module: str
    line: int
    kind: str
    message: str

    def __str__(self) -> str:
        return f"{self.module}:{self.line}: {self.kind}: {self.message}"


def clean(type_text: str | None) -> str | None:
    """A comparable type: no const or reference marks; None when unknown."""
    if not type_text:
        return None
    text = api_model.normalize(type_text)
    return None if text in ("", "void", "auto", "?") or text.startswith("?") else text


class Checker:
    def __init__(self, model: Model, unit: Unit, body: Body, out: list[Finding], signature: bool = True):
        self.model, self.unit, self.body, self.out = model, unit, body, out
        self.tokens = unit.tokens
        self.scopes: list[dict[str, str | None]] = [{n: clean(t) for n, t in body.params.items()}]
        self.constants: list[set[str]] = [set()]
        self.const_method = False
        self.spans: list[list[str]] = []
        self.keys: list[tuple | None] = []
        self.untyped: tuple[int, tuple] | None = None
        self.named: dict[int, str] = {}
        self.k = 0
        self.end = body.end
        if signature:
            self.read_signature()

    def read_signature(self) -> None:
        paren = self.tokens.index("(", self.body.start)
        close = api_model.matching(self.tokens, paren, "(", ")")
        self.constants[0] = {name for _, name, _, declared in api_model.parse_params(self.tokens, paren, close) if "const" in declared}
        tail = self.tokens[close + 1:self.body.end]
        self.const_method = "const" in tail[:tail.index("{")] if "{" in tail else False

    # tokens -----------------------------------------------------------------------------------------------------------
    def peek(self, offset: int = 0) -> str:
        k = self.k
        for _ in range(offset):
            k += len(self.operator_at(k))
        return "".join(self.operator_at(k))

    def operator_at(self, k: int) -> tuple[str, ...]:
        if k >= len(self.tokens):
            return ("",)
        pair = (self.tokens[k], self.tokens[k + 1] if k + 1 < len(self.tokens) else "")
        if pair in TWO:
            if pair == ("<", "<") and not (k + 2 < len(self.tokens) and self.tokens[k + 2] != "<"):
                return (pair[0],)
            return pair
        if pair == ("!", "is"):
            return pair
        return (self.tokens[k],)

    def take(self, expected: str | None = None) -> str:
        parts = self.operator_at(self.k)
        text = "".join(parts)
        if expected is not None and text != expected:
            raise Unparsed(f"expected '{expected}', found '{text}'")
        self.k += len(parts)
        return text

    def line(self) -> int:
        return self.unit.lines[min(self.k, len(self.unit.lines) - 1)]

    def report(self, kind: str, message: str, line: int | None = None) -> None:
        self.out.append(Finding(self.unit.module, line or self.line(), kind, message))

    # types ------------------------------------------------------------------------------------------------------------
    def is_enum(self, name: str) -> bool:
        script = self.model.types.get(name)
        return (script is not None and script.kind == "enum") or name in self.model.native.enums

    def is_object(self, name: str) -> bool:
        if name.startswith(("TSubclassOf", "TSoft", "TWeak")):
            return True
        script = self.model.types.get(name)
        if script is not None:
            return script.kind in ("class", "delegate")
        return name[:1] in "AU" and name[1:2].isupper()

    def converts(self, source: str | None, target: str | None) -> bool:
        source, target = clean(source), clean(target)
        if source is None or target is None or source == target or "?" in target or target in ("T", "Element", "ValueType", "KeyType"):
            return True
        if source == NULL:
            return self.is_object(target) or target not in NUMBERS | {"bool", "FString", "FName", "FText", "FVector"}
        if source in NUMBERS:
            return target in NUMBERS
        if self.is_enum(source):
            return target in INTEGERS
        a, b = base_type(source), base_type(target)
        if a == b:
            left, right = type_args(source), type_args(target)
            return a not in ("TArray", "TMap", "TSet") or len(left) != len(right) or all(self.converts(x, y) for x, y in zip(left, right))
        if a == "UClass" and b in ("TSubclassOf", "TSoftClassPtr") or a == "TSubclassOf" and b == "UClass":
            return True
        if a in api_model.BUILTINS or b in api_model.BUILTINS:
            if b in ("TSoftObjectPtr", "TWeakObjectPtr", "TSoftClassPtr", "TPerPlayer", "TInstigated", "TOptional"):
                return True
            if a in ("TSoftObjectPtr", "TWeakObjectPtr") and self.is_object(b):
                return True
            return False
        if b in CASTS:
            return False
        if self.is_object(a) and self.is_object(b):
            chain, complete = self.model.chain(a)
            return b in chain or not complete
        if a in CASTS:
            return False
        return a not in self.model.types or b not in self.model.types

    def binary(self, op: str, left: str | None, right: str | None, line: int) -> str | None:
        if op in ("||", "&&", "^^", "or", "and", "xor"):
            for side in (left, right):
                self.require_bool(side, f"operand of '{op}'", line)
            return "bool"
        if op in ("==", "!=", "is", "!is", "<", ">", "<=", ">="):
            return "bool"
        if op == "+" and "FString" in (left, right):
            return "FString"
        if left in NUMBERS and right in NUMBERS:
            return "float" if left in FLOATS or right in FLOATS else left
        if op in ("+", "-", "*", "/") and (left in VECTORS or right in VECTORS):
            if left == right or right in NUMBERS:
                return left
            if left in NUMBERS:
                return right
        if op in ("&", "|") and left == right:
            return left
        return None

    def require_bool(self, type_text: str | None, what: str, line: int) -> None:
        if type_text is not None and type_text != "bool":
            self.report("condition", f"{what} is {type_text}, not bool", line)

    # names ------------------------------------------------------------------------------------------------------------
    def variable(self, name: str) -> str | None:
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        if self.body.cls:
            for member in self.model.members(self.body.cls).get(name, []):
                if member.kind == "property":
                    return clean(member.type)
            for member in self.model.members(self.body.cls).get("Get" + name, []):
                if member.kind == "method" and not member.low:
                    return clean(member.type)
        for namespace in (self.body.namespace, ""):
            for member in self.model.namespaces.get(namespace or "", {}).get(name, []):
                if member.kind == "property":
                    return clean(member.type)
        if self.body.cls and name in OBJECT_PROPERTIES and self.is_object(self.body.cls):
            return OBJECT_PROPERTIES[name]
        return None

    def rejects(self, source: str | None, target: str | None) -> bool:
        """Whether the compiler is known not to convert an argument of a script function."""
        source, target = clean(source), clean(target)
        if source is None or target is None or source == NULL:
            return False
        a, b = base_type(source), base_type(target)
        if a == "UClass" and b == "TSubclassOf":
            return True
        if "bool" in (a, b):
            return a != b and (a in NUMBERS or b in NUMBERS)
        if a == b or a.startswith("T") or b.startswith("T") or not (self.is_object(a) and self.is_object(b)):
            return False
        chain, complete = self.model.chain(a)
        return complete and b not in chain

    def constant(self, span: list[str]) -> bool:
        """A lone name the callee may not write to."""
        if len(span) != 1:
            return False
        name = span[0]
        for scope, constants in zip(reversed(self.scopes), reversed(self.constants)):
            if name in scope:
                return name in constants
        if not (self.const_method and self.body.cls):
            return False
        return any(m.kind == "property" and m.type and not self.is_object(base_type(m.type))
                   for m in self.model.members(self.body.cls).get(name, []))

    def mismatch(self, method, args: list[str | None], spans: list[list[str]]) -> str | None:
        for index, (source, target) in enumerate(zip(args, method.params)):
            if self.rejects(source, target):
                return f"argument {index + 1} is {source} and does not convert to {target}"
            if index < len(method.mutable_refs) and method.mutable_refs[index] and self.constant(spans[index]):
                return f"argument {index + 1} is const and the parameter is a writable reference"
        return None

    def check_arguments(self, methods: list, args: list[str | None], spans: list[list[str]], line: int) -> None:
        fits = [m for m in methods if m.low <= len(args) <= m.high]
        if not fits or not all(m.script for m in methods) or any(not span for span in spans):
            return
        problems = [self.mismatch(m, args, spans) for m in fits]
        if all(problems):
            self.report("argument", f"no overload of '{fits[0].name}' matches: {problems[0]}", line)

    def site(self, form: str, receiver: str | None, name: str, args: list[str | None], at: int) -> None:
        """Every call, as read; `spans` holds the argument tokens. call_check resolves them."""

    def call(self, candidates: list, args: list[str | None]) -> str | None:
        methods = [m for m in candidates if m.kind == "method"]
        if not methods:
            return None
        self.check_arguments(methods, args, self.spans, self.line())
        fits = [m for m in methods if m.low <= len(args) <= m.high] or methods
        typed = [m for m in fits if len(m.params) < len(args) or all(self.converts(a, p) for a, p in zip(args, m.params))]
        results = {clean(m.type) for m in typed or fits[:1]}
        return results.pop() if len(results) == 1 else None

    # expressions ------------------------------------------------------------------------------------------------------
    def expression(self) -> str | None:
        target = self.ternary()
        if self.peek() in ASSIGN:
            self.take()
            self.expression()
        return target

    def ternary(self) -> str | None:
        line = self.line()
        condition = self.level(0)
        if self.peek() != "?":
            return condition
        self.take("?")
        self.require_bool(condition, "ternary condition", line)
        first = self.expression()
        self.take(":")
        second = self.expression()
        if first is None or first == NULL:
            return second
        # CompileCondition types the result by the first branch and only converts the second into it.
        if second and not self.converts(second, first):
            self.report("ternary", f"ternary branches are {first} and {second}; the second must convert to the first", line)
        return first

    def level(self, depth: int) -> str | None:
        if depth == len(BINARY):
            return self.unary()
        left = self.level(depth + 1)
        while self.peek() in BINARY[depth]:
            line = self.line()
            op = self.take()
            right = self.level(depth + 1)
            left = self.binary(op, left, right, line)
        return left

    def unary(self) -> str | None:
        op = self.peek()
        if op in ("!", "not"):
            line = self.line()
            self.take()
            self.require_bool(self.unary(), "operand of '!'", line)
            return "bool"
        if op in ("-", "+", "~", "++", "--", "@"):
            self.take()
            return self.unary()
        return self.postfix(self.primary())

    def arguments(self, closer: str = ")") -> list[str | None]:
        """The argument types; `spans` keeps their tokens, empty for a named argument."""
        self.take()
        found: list[str | None] = []
        spans: list[list[str]] = []
        keys: list[tuple | None] = []
        named: dict[int, str] = {}
        while self.peek() != closer:
            if self.k >= self.end:
                raise Unparsed("unterminated argument list")
            if re.match(r"[A-Za-z_]", self.peek()) and self.peek(1) == "=":
                label = self.take()
                self.take("=")
                value = self.expression()
                if value:
                    named[len(found)] = f"{label}={clean(value)}"
                found.append(None)
                spans.append([])
                keys.append(None)
            else:
                start = self.k
                self.untyped = None
                found.append(self.expression())
                spans.append(self.tokens[start:self.k])
                keys.append(self.untyped[1] if found[-1] is None and self.untyped and self.untyped[0] == self.k else None)
            if self.peek() != closer:
                self.take(",")
        self.take(closer)
        self.spans, self.keys, self.named = spans, keys, named
        return found

    def primary(self) -> str | None:
        token = self.peek()
        if token == "(":
            self.take()
            inner = self.expression()
            self.take(")")
            return inner
        if token == '""':
            self.take()
            while self.peek() == '""':
                self.take()
            return "FString"
        if token in ("n", "f") and self.peek(1) == '""':
            self.take()
            self.take()
            return "FName" if token == "n" else "FString"
        if token[:1].isdigit():
            self.take()
            while self.peek() == "." or token.endswith(("e", "E")) and self.peek() in "+-":
                self.take()
                if self.peek()[:1].isdigit():
                    self.take()
                return "float"
            return "float" if "." in token or token.endswith("f") and not token.startswith("0x") else "int"
        if token == ".":
            self.take()
            self.take()
            return "float"
        if token in ("true", "false"):
            self.take()
            return "bool"
        if token == "nullptr":
            self.take()
            return NULL
        if token == "this":
            self.take()
            return self.body.cls
        if token == "{":
            self.arguments("}")
            return None
        if not re.match(r"[A-Za-z_]", token):
            raise Unparsed(f"unexpected '{token}'")
        if token == "Cast" and self.peek(1) == "<":
            self.take()
            target, self.k = self.angle(self.k)
            if self.peek() != "(":
                raise Unparsed("Cast without an argument")
            self.arguments()
            return clean(target)
        if token in self.model.type_names and (self.peek(1) == "<" and token.startswith("T")):
            target, self.k = read_type(self.tokens, self.k)
            if self.peek() == "(":
                self.arguments()
            return clean(target)
        at = self.k
        self.take()
        if self.peek() == "::":
            qualifier, name = token, ""
            while self.peek() == "::":
                self.take()
                if name:
                    qualifier = name
                at = self.k
                name = self.take()
            if name == "n" and self.peek() == '""':
                self.take()
                return "FName"
            found = self.model.namespaces.get(qualifier, {}).get(name, []) + self.model.native.namespaces.get(qualifier, {}).get(name, [])
            if self.peek() == "(":
                args = self.arguments()
                self.site("static", qualifier, name, args, at)
                if found:
                    return self.call(found, args)
                return clean(self.model.qualified_type(qualifier, name, True)) or self.known("static", qualifier, name, args)
            if found:
                return clean(found[0].type)
            if qualifier in VECTORS:
                return qualifier
            return clean(self.model.qualified_type(qualifier, name, False)) or self.known("static", qualifier, name, None)
        if self.peek() == "(":
            args = self.arguments()
            if token in CASTS or token in self.model.type_names:
                self.site("construct", None, token, args, at)
                return token
            candidates = []
            if self.body.cls:
                candidates += self.model.lookup(self.body.cls, token, "call")
            if not candidates:
                for namespace in dict.fromkeys((self.body.namespace or "", "")):
                    candidates += self.model.namespaces.get(namespace, {}).get(token, [])
            self.site("plain", None, token, args, at)
            return self.call(candidates, args) if candidates else self.known("plain", None, token, args)
        return self.variable(token)

    def angle(self, k: int) -> tuple[str, int]:
        """`<Type>` starting at k."""
        depth, start = 0, k
        while k < self.end:
            depth += (self.tokens[k] == "<") - (self.tokens[k] == ">")
            k += 1
            if depth == 0:
                return "".join(self.tokens[start + 1:k - 1]), k
        raise Unparsed("unterminated type arguments")

    def postfix(self, current: str | None) -> str | None:
        while True:
            op = self.peek()
            if op == ".":
                self.take()
                self.at = self.k
                member = self.take()
                current = self.member(current, member)
            elif op == "[":
                self.arguments("]")
                args = type_args(current) if current else []
                current = clean(args[-1]) if args and base_type(current) in ("TArray", "TMap", "TPerPlayer", "TSet") else None
            elif op in ("++", "--"):
                self.take()
            elif op == "(":
                self.arguments()
                current = None
            else:
                return current

    def member(self, receiver: str | None, name: str) -> str | None:
        calls = self.peek() == "("
        at = self.at
        args = self.arguments() if calls else []
        if calls:
            self.site("member", receiver, name, args, at)
        if receiver is None:
            return None
        base = base_type(receiver)
        owner = clean(receiver) if base in ("TArray", "TMap", "TSet", "TPerPlayer") else base
        return self.member_result(receiver, name, calls, args) or self.known("member", owner, name, args if calls else None)

    def member_result(self, receiver: str, name: str, calls: bool, args: list[str | None]) -> str | None:
        base = base_type(receiver)
        if base == "TMap" and name == "FindOrAdd" and len(type_args(receiver)) == 2:
            return clean(type_args(receiver)[1])
        if base == "TArray" and calls and type_args(receiver):
            if name == "Last":
                return clean(type_args(receiver)[0])
            return "int" if name in ("Num", "FindIndex") else "bool" if name in ("Contains", "IsValidIndex") else None
        if base in ("FString", "FName", "FText") and calls:
            return STRING_RESULTS.get(name)
        if base in api_model.BUILTINS:
            return None
        if calls:
            found = self.model.lookup(base, name, "call")
            if found:
                return self.call(found, args)
            return "FString" if name == "ToString" and not args else None
        if base in FIELDS and name in FIELDS[base]:
            return "float"
        found = self.model.lookup(base, name, "property")
        types = {clean(self.model.member_type(m, receiver)) for m in found}
        if not found:
            learned = clean(self.model.result_type(receiver, name, "property", 0))
            # UObject::GetName and ::GetClass, bound as properties without a listed record.
            return learned or (OBJECT_PROPERTIES.get(name) if self.is_object(base) else None)
        return types.pop() if len(types) == 1 else None

    def known(self, form: str, owner: str, name: str, args: list[str | None] | None) -> str | None:
        """The one type the originals give this access; None, noting the key, when they do not agree on one."""
        if args is not None and any(a is None for a in args):
            return None
        types = None if args is None else tuple(clean(a) for a in args)
        key = (form, owner, name, types)
        owners = self.model.chain(owner)[0] if form == "member" else [owner]
        for link in owners:
            found = self.model.typed.get((form, link, name, types), set())
            if len(found) == 1:
                return next(iter(found))
        self.untyped = (self.k, key)
        return None

    # statements -------------------------------------------------------------------------------------------------------
    def declare(self, name: str, type_text: str | None, constant: bool, line: int) -> None:
        if self.body.cls and any(m.kind == "property" for m in self.model.members(self.body.cls).get(name, [])):
            self.report("shadow", f"'{name}' shadows a property of {self.body.cls}", line)
        self.scopes[-1][name] = type_text
        if constant:
            self.constants[-1].add(name)

    def declaration(self) -> bool:
        """`[const] Type Name [= expr | (args)] {, Name ...}`; False when the statement is not one."""
        k = self.k
        constant = self.tokens[k] == "const"
        if self.tokens[k] != "const" and self.tokens[k] not in self.model.type_names:
            return False
        type_text, after = read_type(self.tokens, k)
        if type_text is None or after >= self.end or not re.match(r"[A-Za-z_]", self.tokens[after]) \
                or base_type(type_text) not in self.model.type_names:
            return False
        self.k = after
        while True:
            line = self.line()
            name = self.take()
            if name in self.scopes[-1]:
                self.report("redeclared", f"'{name}' is declared twice in this scope", line)
            declared = clean(type_text)
            if self.peek() == "=":
                self.take()
                self.untyped = None
                value = self.expression()
                if value is not None and declared and base_type(type_text) != "auto" and not declared.startswith("T") and self.rejects(value, declared):
                    self.report("initializer", f"'{name}' is declared {declared} and the value is {value}, which does not convert", line)
                if value is None and self.model.typing and self.untyped and self.untyped[0] == self.k and declared \
                        and not self.is_object(base_type(declared)):
                    self.model.typed.setdefault(self.untyped[1], set()).add(declared)
                if base_type(type_text) == "auto":
                    declared = None if value == NULL else value
            elif self.peek() == "(":
                self.arguments()
            self.declare(name, declared, constant, line)
            if self.peek() != ",":
                return True
            self.take(",")

    def simple(self) -> None:
        if not self.declaration():
            self.expression()

    def condition(self, what: str) -> None:
        self.take("(")
        line = self.line()
        self.require_bool(self.expression(), what, line)
        self.take(")")

    def statement(self) -> None:
        token = self.peek()
        if token == "{":
            self.take()
            self.enter()
            while self.peek() != "}":
                if self.k >= self.end:
                    raise Unparsed("unterminated block")
                self.guarded()
            self.take("}")
            self.leave()
        elif token == ";":
            self.take()
        elif token == "if":
            self.take()
            self.condition("if condition")
            self.guarded()
            if self.peek() == "else":
                self.take()
                self.guarded()
        elif token == "while":
            self.take()
            self.condition("while condition")
            self.guarded()
        elif token == "do":
            self.take()
            self.guarded()
            self.take("while")
            self.condition("while condition")
            self.take(";")
        elif token == "for":
            self.loop()
        elif token == "switch":
            self.take()
            self.take("(")
            self.expression()
            self.take(")")
            self.statement()
        elif token in ("case", "default") and self.peek(1) != "::":
            self.take()
            if token == "case":
                self.ternary()
            self.take(":")
        elif token in ("break", "continue"):
            self.take()
            self.take(";")
        elif token == "return":
            self.take()
            if self.peek() != ";":
                self.expression()
            self.take(";")
        else:
            self.simple()
            self.take(";")

    def loop(self) -> None:
        self.take("for")
        self.take("(")
        self.enter()
        constant = self.tokens[self.k] == "const"
        type_text, after = read_type(self.tokens, self.k)
        if type_text and after + 1 < self.end and self.tokens[after + 1] == ":" and re.match(r"[A-Za-z_]", self.tokens[after]):
            name, line, self.k = self.tokens[after], self.line(), after + 2
            container = self.expression()
            args = type_args(container) if container else []
            element = clean(args[0]) if args and base_type(container) in ("TArray", "TSet") else None
            if base_type(type_text) != "auto":
                element = clean(type_text)
            self.declare(name, element, constant, line)
        else:
            if self.peek() != ";":
                self.simple()
            self.take(";")
            if self.peek() != ";":
                line = self.line()
                self.require_bool(self.expression(), "for condition", line)
            self.take(";")
            while self.peek() != ")":
                self.expression()
                if self.peek() != ")":
                    self.take(",")
        self.take(")")
        self.guarded()
        self.leave()

    def enter(self) -> None:
        self.scopes.append({})
        self.constants.append(set())

    def leave(self) -> None:
        self.scopes.pop()
        self.constants.pop()

    def guarded(self) -> None:
        """One statement; a construct the parser cannot read is skipped up to the next ';' or block."""
        start, depth = self.k, len(self.scopes)
        try:
            self.statement()
        except Unparsed:
            del self.scopes[depth:]
            del self.constants[depth:]
            self.k = max(self.k, start + 1)
            level = 0
            while self.k < self.end:
                token = self.tokens[self.k]
                if level == 0 and token in (";", "}"):
                    self.k += token == ";"
                    break
                level += (token in "([{") - (token in ")]}")
                self.k += 1

    def run(self) -> None:
        brace = self.body.start
        while brace < self.body.end and self.tokens[brace] != "{":
            brace += 1
        self.k, self.end = brace, self.body.end + 1
        self.guarded()


def check_module(model: Model, rel: str) -> list[Finding]:
    unit = model.units[rel]
    found: list[Finding] = []
    for body in unit.bodies:
        Checker(model, unit, body, found).run()
    return found
