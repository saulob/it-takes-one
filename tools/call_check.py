#!/usr/bin/env python3
"""Overload resolution for every call: by scope, then argument count, types, references and const; not a compiler.

A call is `proven` when a visible signature takes its arguments, or when a shipping-compiled original makes the same call
with the same types (engine binds that Binds.Cache does not list); `incompatible` when the signatures that could apply are
known and none takes them; `unresolved` otherwise. Only `proven` counts as validated.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import api_model
import type_check
from api_model import Body, Member, Model, base_type, type_args

PROVEN, INCOMPATIBLE, UNRESOLVED = "proven", "incompatible", "unresolved"
YES, NO, UNKNOWN = "yes", "no", "unknown"
NOT_CALLS = {"if", "for", "while", "switch", "return", "case", "else", "do", "and", "or", "not", "is", "Cast"} | api_model.MACROS
NUMBERS, VECTORS, NULL = type_check.NUMBERS, type_check.VECTORS, type_check.NULL
STRINGS = {"FString", "FName", "FText"}
TEMPLATES = {"T", "Element", "ValueType", "KeyType"}
CONTAINERS = {"TArray", "TMap", "TSet", "TPerPlayer"}
COMPONENT = "<component>"
ALIASES = {"int32": "int", "uint32": "uint", "float32": "float"}


@dataclass
class Call:
    module: str
    line: int
    form: str
    receiver: str | None
    name: str
    args: list[str | None]
    spans: list[list[str]]
    cls: str | None
    namespace: str | None
    writable: list[str]
    keys: list[tuple | None]
    verdict: str = ""
    detail: str = ""

    def text(self) -> str:
        head = {"static": f"{self.receiver}::", "member": f"{self.receiver or '?'}."}.get(self.form, "")
        return f"{head}{self.name}({', '.join(a or '?' for a in self.args)})"


class Recorder(type_check.Checker):
    """Walks a body with the type checker and keeps each call with the argument types in its scope."""

    def __init__(self, model: Model, unit, body: Body, calls: list[Call], reached: set[int], signature: bool = True):
        super().__init__(model, unit, body, [], signature)
        self.calls, self.reached = calls, reached

    def site(self, form, receiver, name, args, at) -> None:
        if at in self.reached:
            return
        self.reached.add(at)
        spans = list(self.spans)
        labelled = [self.named.get(i, a) for i, a in enumerate(args)]
        self.calls.append(Call(self.unit.module, self.unit.lines[at], form, receiver, name, labelled, spans, self.body.cls,
                               self.body.namespace, [self.writable(span) for span in spans], list(self.keys)))

    def writable(self, span: list[str]) -> str:
        """Whether the argument is something a `&` parameter may write to."""
        if not span:
            return UNKNOWN
        head = span[0]
        if head[:1].isdigit() or head in ('""', "true", "false", "nullptr") or head in ("n", "f") and span[1:2] == ['""']:
            return NO
        if self.constant(span):
            return NO
        if span[-1] == ")" or "::" in span:
            return UNKNOWN
        return YES if re.match(r"[A-Za-z_]", head) else UNKNOWN


def body_calls(model: Model, rel: str) -> list[Call]:
    """Every call of a module; a call the parser did not read is returned as unresolved."""
    unit = model.units[rel]
    tokens = unit.tokens
    calls: list[Call] = []
    reached: set[int] = set()
    ranges: list[tuple[int, int, str | None, str | None]] = []
    for body in unit.bodies:
        brace = body.start
        while brace < body.end and tokens[brace] != "{":
            brace += 1
        ranges.append((brace, body.end, body.cls, body.namespace))
        Recorder(model, unit, body, calls, reached).run()
    for start, end, cls, namespace in unit.statements:
        piece = tokens[start:end]
        first = next((i for i, t in enumerate(piece) if t in ("default", "=")), None)
        if first is None or piece[0] in ("delegate", "event", "import"):
            continue
        begin = start + first + 1
        checker = Recorder(model, unit, Body(begin, end, cls, namespace, {}), calls, reached, signature=False)
        checker.k = begin
        try:
            checker.expression()
        except type_check.Unparsed:
            pass
        ranges.append((begin - 1, end, cls, namespace))
    for start, end, cls, namespace in ranges:
        for k in range(start + 1, end):
            token = tokens[k]
            if k in reached or tokens[k + 1] != "(" or not re.match(r"[A-Za-z_]", token) or token in NOT_CALLS:
                continue
            if tokens[k - 1] == ">" or token in ("n", "f") or re.match(r"[A-Za-z_]", tokens[k - 1]) and tokens[k - 1] not in NOT_CALLS:
                continue
            calls.append(Call(rel, unit.lines[k], "unread", None, token, [], [], cls, namespace, [], [], UNRESOLVED,
                              "the parser did not read this call"))
    return calls


class Resolver:
    def __init__(self, model: Model):
        self.model = model
        self.evidence: dict[tuple, list[tuple[str, tuple, str | None]]] = {}
        self.helper = type_check.Checker.__new__(type_check.Checker)
        self.helper.model = model

    # conversions ------------------------------------------------------------------------------------------------------
    def convert(self, source: str | None, target: str | None, script: bool) -> str:
        """Whether a value of `source` is passed to a parameter of `target`."""
        source, target = type_check.clean(source), type_check.clean(target)
        if source is None or target is None or "?" in source + target or base_type(target) in TEMPLATES:
            return UNKNOWN
        source, target = ALIASES.get(source, source), ALIASES.get(target, target)
        if source == target:
            return YES
        a, b = base_type(source), base_type(target)
        if source == NULL:
            if b in NUMBERS or b == "bool" or b in STRINGS or b in VECTORS or b in CONTAINERS:
                return NO
            return YES if self.helper.is_object(b) else UNKNOWN
        if a in NUMBERS and b in NUMBERS:
            return YES
        if self.helper.is_enum(a):
            return YES if b in NUMBERS else NO
        if self.helper.is_enum(b) or "bool" in (a, b):
            return NO
        if a == b:
            left, right = type_args(source), type_args(target)
            if not left or not right:
                return UNKNOWN
            if a == "TSubclassOf":
                return self.convert(left[0], right[0], script) if self.helper.is_object(base_type(left[0])) else UNKNOWN
            same = len(left) == len(right) and all(type_check.clean(x) == type_check.clean(y) for x, y in zip(left, right))
            return YES if same else NO
        if a == "UClass" and b == "TSubclassOf":
            return NO if script else UNKNOWN
        if a == "TSubclassOf" and b in ("UClass", "UObject"):
            return YES
        if a.startswith(("TSoft", "TWeak")) or b.startswith(("TSoft", "TWeak", "TInstigated", "TOptional", "TPerPlayer")):
            return UNKNOWN
        if self.helper.is_object(a) and self.helper.is_object(b):
            chain, complete = self.model.chain(a)
            return YES if b in chain or b == "UObject" else NO if complete else UNKNOWN
        if a in NUMBERS or b in NUMBERS or a in STRINGS | VECTORS | CONTAINERS or b in STRINGS | VECTORS | CONTAINERS:
            return NO
        return UNKNOWN

    def parameter(self, source: str | None, target: str, mutable: bool, writable: str, script: bool) -> tuple[str, str]:
        verdict = self.convert(source, target, script)
        if not mutable:
            return verdict, f"{source} does not convert to {target}"
        if writable == NO:
            return NO, f"a const value or literal is passed to the writable reference {target}&"
        given, taken = (ALIASES.get(t, t) for t in (type_check.clean(source), type_check.clean(target)))
        if verdict == YES and given != taken and not self.helper.is_object(base_type(target)):
            return NO, f"the writable reference {target}& takes exactly {target}, not {source}"
        if writable == UNKNOWN and verdict == YES:
            return UNKNOWN, f"not provably writable for {target}&"
        return verdict, f"{source} does not convert to {target}"

    def fit(self, member: Member, call: Call) -> tuple[str, str]:
        if not member.low <= len(call.args) <= member.high:
            return NO, f"takes {member.low} to {member.high} argument(s), called with {len(call.args)}"
        if len(member.params) < len(call.args):
            return UNKNOWN, "parameter types are not listed"
        result, why = YES, ""
        for index, (source, target) in enumerate(zip(call.args, member.params)):
            if not call.spans[index]:
                return UNKNOWN, f"argument {index + 1} is named"
            mutable = index < len(member.mutable_refs) and member.mutable_refs[index]
            verdict, detail = self.parameter(source, target, mutable, call.writable[index], member.script)
            if verdict == NO:
                return NO, f"argument {index + 1}: {detail}"
            if verdict == UNKNOWN and result == YES:
                result = UNKNOWN
                why = f"argument {index + 1} is {source or 'of an unknown type'}" + (f" for {target}" if source else "")
        return result, why

    # candidates -------------------------------------------------------------------------------------------------------
    @staticmethod
    def methods(found: list[Member]) -> list[Member]:
        return [m for m in found if m.kind == "method"]

    def candidates(self, call: Call) -> list[Member]:
        """The signatures the call's scope reaches, as the compiler looks them up."""
        model = self.model
        if call.form == "member":
            return self.methods(model.lookup(base_type(call.receiver), call.name, "call")) if call.receiver else []
        if call.form == "static":
            return self.methods(model.namespaces.get(call.receiver, {}).get(call.name, [])
                                + model.native.namespaces.get(call.receiver, {}).get(call.name, []))
        if call.form != "plain":
            return []
        if call.cls:
            # A global function taking the class first is listed as its method, but unqualified it is called as the global.
            found = [m for m in self.methods(model.lookup(call.cls, call.name, "call")) if not (m.script and m.owner.endswith(".as"))]
            if found:
                return found
        for namespace in dict.fromkeys((call.namespace or "", "")):
            found = self.methods(model.namespaces.get(namespace, {}).get(call.name, []))
            if found:
                return found
        return []

    def elsewhere(self, name: str) -> list[str]:
        """Where a name is declared that an unqualified call does not reach."""
        model = self.model
        spaces = {f"{space}::{name}" for table in (model.native.namespaces, model.namespaces) for space, members in table.items()
                  if space and name in members}
        methods = {f"{owner}.{name}" for owner in model.owners(name, "call")}
        return (sorted(spaces, key=lambda entry: (not entry.startswith("System::"), entry)) + sorted(methods))[:5]

    # evidence from the originals --------------------------------------------------------------------------------------
    def key(self, call: Call) -> tuple:
        count = len(call.args)
        if call.form == "static":
            generated = call.name in api_model.COMPONENT_GETTERS | {"Create"} and self.model.is_component(call.receiver)
            return "static", COMPONENT if generated else call.receiver, call.name, count
        if call.form == "member":
            return "member", base_type(call.receiver or "?"), call.name, count
        return call.form, None, call.name, count

    @staticmethod
    def general(args, receiver: str | None) -> tuple:
        """Container element and key types become placeholders, so evidence applies to every element type."""
        inner = [type_check.clean(a) for a in type_args(receiver)] if receiver and base_type(receiver) in CONTAINERS else []
        return tuple(f"${inner.index(type_check.clean(a))}" if type_check.clean(a) in inner else type_check.clean(a) for a in args)

    def observe(self, call: Call) -> None:
        if any(a is None for a in call.args) or call.form == "unread" or any(m.script for m in self.candidates(call)):
            return
        self.evidence.setdefault(self.key(call), []).append((call.module, self.general(call.args, call.receiver), call.cls))

    def type_from_parameters(self, call: Call) -> None:
        """An untyped argument of a known signature has the parameter's type, when that is a value type."""
        if not any(call.keys):
            return
        fits = [m for m in self.candidates(call) if m.low <= len(call.args) <= m.high and len(m.params) >= len(call.args)]
        for index, key in enumerate(call.keys):
            types = {type_check.clean(m.params[index]) for m in fits}
            if key and len(types) == 1:
                target = types.pop()
                if target and base_type(target) not in TEMPLATES | CONTAINERS and not self.helper.is_object(base_type(target)):
                    self.model.typed.setdefault(key, set()).add(target)

    def native_ancestor(self, name: str | None) -> str | None:
        return next((link for link in self.model.chain(name)[0] if link not in self.model.types), None) if name else None

    def shown(self, call: Call, script: bool) -> str | None:
        """An original that makes this call with arguments of these types, when its scope reaches this one."""
        inner = [type_check.clean(a) for a in type_args(call.receiver)] if call.receiver and base_type(call.receiver) in CONTAINERS else []
        keys = [self.key(call)]
        if call.form == "member" and call.receiver:
            keys += [("member", link, call.name, len(call.args)) for link in self.model.chain(base_type(call.receiver))[0][1:]]
        for key in keys:
            seen = self.evidence.get(key, [])
            joins = [self.join({args[i] for _, args, _ in seen}) for i in range(len(call.args))]
            for module, args, cls in seen:
                if module == call.module:
                    continue
                if call.form == "plain" and cls:
                    theirs, mine = self.native_ancestor(cls), self.native_ancestor(call.cls)
                    if mine is None or theirs not in self.model.chain(call.cls)[0] and mine not in self.model.chain(cls)[0]:
                        continue
                wanted = []
                for arg in args:
                    index = int(arg[1:]) if arg.startswith("$") else None
                    wanted.append(arg if index is None else inner[index] if index < len(inner) else None)
                if all(self.convert(a, w, script) == YES or join and self.accepts(a, join, script)
                       for a, w, join in zip(call.args, wanted, joins)):
                    return module
        return None

    def accepts(self, source: str | None, join: str, script: bool) -> bool:
        """An array of a derived element is taken where originals show the function is generic over the element."""
        if base_type(join) != "TArray":
            return self.convert(source, join, script) == YES
        return bool(source) and base_type(source) == "TArray" and \
            self.convert(type_args(source)[0], type_args(join)[0], script) == YES

    def join(self, types: set[str]) -> str | None:
        """The closest common base of the object types originals pass in one position: the parameter takes at least that."""
        if len(types) < 2:
            return None
        if all(base_type(t) == "TArray" and len(type_args(t)) == 1 for t in types):
            element = self.join({type_check.clean(type_args(t)[0]) for t in types})
            return f"TArray<{element}>" if element else None
        if not all(self.helper.is_object(base_type(t)) and not type_args(t) for t in types):
            return None
        chains = [self.model.chain(base_type(t)) for t in types]
        if not all(complete for _, complete in chains):
            return None
        return next((link for link in chains[0][0] if all(link in chain for chain, _ in chains[1:])), None)

    # verdicts ---------------------------------------------------------------------------------------------------------
    def judge(self, call: Call) -> Call:
        call.verdict, call.detail = self.resolve(call)
        return call

    def resolve(self, call: Call) -> tuple[str, str]:
        if call.form == "unread":
            return UNRESOLVED, call.detail
        if call.form == "member" and not call.receiver:
            return UNRESOLVED, "the receiver type is not known"
        found = self.candidates(call)
        if found:
            usable = [m for m in found if m.shipping]
            fits = [(m, *self.fit(m, call)) for m in usable or found]
            if any(verdict == YES for _, verdict, _ in fits):
                return (PROVEN, "a declared signature takes these types") if usable else (INCOMPATIBLE, "only bound in development builds")
            script = all(m.script for m in found)
            unsure = [why for _, verdict, why in fits if verdict == UNKNOWN]
            if not unsure and script:
                return INCOMPATIBLE, "no overload matches: " + fits[0][2]
            source = None if script else self.shown(call, False)
            if source:
                return PROVEN, f"same argument types in {source}"
            if unsure:
                return UNRESOLVED, unsure[0]
            return UNRESOLVED, "no listed signature takes these types (the cache may omit overloads): " + fits[0][2]
        if call.form == "construct":
            if call.name in type_check.CASTS and len(call.args) == 1 and call.args[0] and \
                    (base_type(call.args[0]) in NUMBERS or self.helper.is_enum(base_type(call.args[0]))):
                return PROVEN, "primitive conversion"
            script = self.model.types.get(call.name)
            if script is not None and script.kind == "struct" and not call.args:
                return PROVEN, "default constructor"
        if call.form == "static" and call.name == "StaticClass" and not call.args:
            return PROVEN, "generated for every class"
        source = self.shown(call, False)
        if source:
            return PROVEN, f"same argument types in {source}"
        if call.form == "plain" and self.key(call) not in self.evidence:
            declared = self.elsewhere(call.name)
            if declared:
                return INCOMPATIBLE, (f"no visible function takes ({', '.join(a or '?' for a in call.args)}): {call.name} is declared "
                                      f"only as {', '.join(declared)}, and no original calls it unqualified")
        return UNRESOLVED, "no declaration or original shows a signature that takes these types"


def resolver(model: Model, originals: dict[str, set[int]]) -> Resolver:
    """A resolver that has read the calls of the originals; `originals` maps each module to the lines to leave out."""
    result = Resolver(model)
    model.typing = True
    for rel, skipped in originals.items():
        for call in body_calls(model, rel):
            if call.line not in skipped:
                result.type_from_parameters(call)
    model.typing = False
    for rel, skipped in originals.items():
        for call in body_calls(model, rel):
            if call.line not in skipped:
                result.observe(call)
    return result
