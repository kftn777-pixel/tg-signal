import json, re, pathlib

CYR = re.compile(r"[А-Яа-яЁё]")
ROOT = pathlib.Path("/app")
SKIP_PY = {"signal_parser.py", "session_parser.py", "voice.py", "prices.py"}
frags: set = set()


def add(s: str, brace: str):
    for part in re.split(brace, s):
        part = part.replace("\\n", "\n")
        for line in part.split("\n"):
            line = line.strip()
            if not CYR.search(line) or len(line) > 400:
                continue
            if re.search(r'[`"{}]|\\\\|\$\)', line):
                for m in re.finditer(r'"([^"]*)"|`([^`]*)`', line):
                    add(next(g for g in m.groups() if g is not None), brace)
                continue
            frags.add(line)


for f in (ROOT / "frontend/src").rglob("*.js*"):
    if "/ui/" in str(f):
        continue
    src = f.read_text()
    for m in re.finditer(r'"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\'|`((?:[^`\\]|\\.)*)`', src):
        add(next(g for g in m.groups() if g is not None), r"\$\{[^}]*\}")
    for m in re.finditer(r">([^<>]+)<", src.replace("=>", "  ").replace(">=", "  ")):
        add(m.group(1), r"\{[^}]*\}")

for f in (ROOT / "backend").glob("*.py"):
    if f.name in SKIP_PY:
        continue
    src = f.read_text()
    for m in re.finditer(r'"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\'', src):
        add(next(g for g in m.groups() if g is not None), r"\{[^{}]*\}")

out = sorted(frags)
json.dump(out, open("/tmp/frags.json", "w"), ensure_ascii=False, indent=0)
print(len(out))
