"""Runs the rung text of this project and writes the Studio 5000 files.

Covers only the instructions these two projects use. It is a logic check,
not a replacement for testing in Studio 5000 / Logix Emulate.
"""
import re
from pathlib import Path
from xml.sax.saxutils import escape


def split_top(text):
    """Split on commas that are not inside () or []."""
    parts, depth, cur = [], 0, ""
    for ch in text:
        depth += ch in "([" 
        depth -= ch in ")]"
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    return parts + [cur]


def parse(text):
    """Rung text -> list of (name, args) and ('OR', [series, ...])."""
    out, i = [], 0
    while i < len(text):
        if text[i] == "[":
            depth, j = 1, i + 1
            while depth:
                depth += (text[j] == "[") - (text[j] == "]")
                j += 1
            out.append(("OR", [parse(p) for p in split_top(text[i + 1:j - 1])]))
        else:
            m = re.compile(r"(\w+)\(").match(text, i)
            if not m:
                raise ValueError(f"bad rung text at: {text[i:]}")
            depth, j = 1, m.end()
            while depth:
                depth += (text[j] == "(") - (text[j] == ")")
                j += 1
            out.append((m.group(1), split_top(text[m.end():j - 1])))
        i = j
    return out


class PLC:
    def __init__(self, tags, routines, scan_ms=10):
        self.scan_ms = scan_ms
        self.v = {}
        for name, kind, _ in tags:
            if kind in ("TIMER", "COUNTER", "CONTROL"):
                for f in ("PRE", "ACC", "DN", "TT", "EN", "CU", "LEN", "POS", "EU"):
                    self.v[f"{name}.{f}"] = 0
            elif "[" in kind:
                for n in range(int(kind[kind.index("[") + 1:-1])):
                    self.v[f"{name}[{n}]"] = 0
            else:
                self.v[name] = 0
        self.v["S:FS"] = 1
        self.routines = {n: [parse(r[1].rstrip(";")) for r in rungs]
                         for n, rungs in routines}

    def get(self, a):
        return int(a) if re.fullmatch(r"-?\d+", a) else self.v[a]

    def put(self, a, x):
        if a not in self.v:
            raise KeyError(f"undeclared tag {a}")
        self.v[a] = x

    def scan(self):
        self.run("MainRoutine")
        self.v["S:FS"] = 0

    def run(self, routine):
        for rung in self.routines[routine]:
            self.series(rung, True)

    def run_for(self, ms):
        for _ in range(ms // self.scan_ms):
            self.scan()

    def series(self, items, power):
        for name, args in items:
            if name == "OR":
                results = [self.series(branch, power) for branch in args]
                power = any(results)
            else:
                power = self.step(name, args, power)
        return power

    def step(self, op, a, p):
        g, put = self.get, self.put
        if op == "XIC":
            return p and bool(g(a[0]))
        if op == "XIO":
            return p and not g(a[0])
        if op in ("EQU", "NEQ", "GRT", "GEQ", "LES", "LEQ"):
            x, y = g(a[0]), g(a[1])
            return p and {"EQU": x == y, "NEQ": x != y, "GRT": x > y,
                          "GEQ": x >= y, "LES": x < y, "LEQ": x <= y}[op]
        if op == "ONS":
            old = g(a[0])
            put(a[0], int(p))
            return p and not old
        if op == "OTE":
            put(a[0], int(p))
        elif op == "OTL" and p:
            put(a[0], 1)
        elif op == "OTU" and p:
            put(a[0], 0)
        elif op == "MOV" and p:
            put(a[1], g(a[0]))
        elif op == "ADD" and p:
            put(a[2], g(a[0]) + g(a[1]))
        elif op == "MUL" and p:
            put(a[2], g(a[0]) * g(a[1]))
        elif op == "JSR" and p:
            self.run(a[0])
        elif op == "TON":
            t = a[0]
            if p:
                acc = min(g(t + ".ACC") + self.scan_ms, g(t + ".PRE"))
                put(t + ".ACC", acc)
                put(t + ".DN", int(acc >= g(t + ".PRE")))
                put(t + ".TT", int(not g(t + ".DN")))
            else:
                put(t + ".ACC", 0)
                put(t + ".DN", 0)
                put(t + ".TT", 0)
            put(t + ".EN", int(p))
        elif op == "CTU":
            c = a[0]
            if p and not g(c + ".CU"):
                put(c + ".ACC", g(c + ".ACC") + 1)
            put(c + ".CU", int(p))
            put(c + ".DN", int(g(c + ".ACC") >= g(c + ".PRE")))
        elif op == "RES" and p:
            for f in ("ACC", "POS", "DN", "TT"):
                put(f"{a[0]}.{f}", 0)
        elif op == "FFL":
            src, fifo, ctl = a[0], a[1].split("[")[0], a[2]
            if p and not g(ctl + ".EN") and g(ctl + ".POS") < g(ctl + ".LEN"):
                put(f"{fifo}[{g(ctl + '.POS')}]", g(src))
                put(ctl + ".POS", g(ctl + ".POS") + 1)
            put(ctl + ".EN", int(p))
        elif op == "FFU":
            fifo, dest, ctl = a[0].split("[")[0], a[1], a[2]
            if p and not g(ctl + ".EU") and g(ctl + ".POS") > 0:
                put(dest, g(f"{fifo}[0]"))
                n = g(ctl + ".POS")
                for k in range(n - 1):
                    put(f"{fifo}[{k}]", g(f"{fifo}[{k + 1}]"))
                put(f"{fifo}[{n - 1}]", 0)
                put(ctl + ".POS", n - 1)
            put(ctl + ".EU", int(p))
        elif op not in ("OTL", "OTU", "MOV", "ADD", "MUL", "JSR", "RES"):
            raise ValueError(f"instruction not supported: {op}")
        return p


def export(folder, program, tags, routines):
    """Write <program>.L5X (Studio 5000 program import) and LADDER.txt."""
    x = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
         f'<RSLogix5000Content SchemaRevision="1.0" SoftwareRevision="33.00" TargetName="{program}" '
         'TargetType="Program" ContainsContext="true" ExportOptions="References NoRawData DecoratedData Context">',
         '<Controller Use="Context" Name="PLC">', '<Programs Use="Context">',
         f'<Program Use="Target" Name="{program}" TestEdits="false" MainRoutineName="MainRoutine" Disabled="false">',
         "<Tags>"]
    for name, kind, desc in tags:
        base, dim = (kind[:-1].split("[") + [None])[:2] if "[" in kind else (kind, None)
        dim = f' Dimensions="{dim}"' if dim else ""
        x.append(f'<Tag Name="{name}" TagType="Base" DataType="{base}"{dim} ExternalAccess="Read/Write">'
                 f"<Description><![CDATA[{desc}]]></Description></Tag>")
    x += ["</Tags>", "<Routines>"]
    text = []
    for rname, rungs in routines:
        x += [f'<Routine Name="{rname}" Type="RLL">', "<RLLContent>"]
        text.append(f"\n===== {rname} =====")
        for n, (comment, logic) in enumerate(rungs):
            x.append(f'<Rung Number="{n}" Type="N"><Comment><![CDATA[{comment}]]></Comment>'
                     f"<Text><![CDATA[{logic}]]></Text></Rung>")
            text.append(f"\nRung {n}: {comment}\n    {logic}")
        x += ["</RLLContent>", "</Routine>"]
    x += ["</Routines>", "</Program>", "</Programs>", "</Controller>", "</RSLogix5000Content>"]
    folder = Path(folder)
    (folder / f"{program}.L5X").write_text("\n".join(x) + "\n", encoding="utf-8")
    listing = "\n".join(text) + "\n\n===== Tags =====\n" + "\n".join(
        f"{n:<24}{k:<10}{d}" for n, k, d in tags) + "\n"
    (folder / "LADDER.txt").write_text(listing.lstrip(), encoding="utf-8")
