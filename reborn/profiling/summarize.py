"""Summarize Linux non-PIE backtraces by innermost project function."""
import collections
import re
import subprocess
import sys

binary, sample_path = sys.argv[1:]
sections = subprocess.check_output(["objdump", "-h", binary], text=True)
match = re.search(r"^\s*\d+\s+\.text\s+([0-9a-f]+)\s+([0-9a-f]+)", sections, re.M)
if not match:
    raise SystemExit("Cannot locate .text")
size, start = (int(x, 16) for x in match.groups())
stacks = []
with open(sample_path) as samples:
    for line in samples:
        addresses = [int(x, 16) for x in re.findall(r"0x[0-9a-f]+", line)]
        frames = [a for a in addresses[2:] if start <= a < start + size]
        if frames:
            stacks.append(frames)
if not stacks:
    raise SystemExit("No executable frames captured")
addresses = sorted({a for stack in stacks for a in stack})
result = subprocess.run(
    ["addr2line", "-a", "-f", "-C", "-i", "-e", binary],
    input="\n".join(hex(a) for a in addresses),
    text=True, capture_output=True, check=True,
)
blocks = re.split(r"(?m)^(0x[0-9a-f]+)\n", result.stdout)
names = {}
for i in range(1, len(blocks) - 1, 2):
    lines = blocks[i + 1].splitlines()
    frames = list(zip(lines[::2], lines[1::2]))
    names[int(blocks[i], 16)] = next(
        (f for f, loc in frames if "twotone_reborn" in f and "src/" in loc),
        frames[0][0] if frames else "?",
    )
counts = collections.Counter(names[stack[0]] for stack in stacks)
print(f"Executable stacks: {len(stacks)}")
for name, count in counts.most_common(20):
    print(f"{100 * count / len(stacks):5.1f}% {count:5d} {name}")
