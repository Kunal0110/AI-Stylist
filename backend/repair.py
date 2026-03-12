import sys

with open("worker/recommender.py", "r") as f:
    lines = f.readlines()

import run_patch
with open("run_patch.py", "r") as f:
    patch_code = f.read()

start_idx = patch_code.find('GRAPH_NODES = """') + len('GRAPH_NODES = """')
end_idx = patch_code.find('"""\n\n# Now replace')
GRAPH_NODES = patch_code[start_idx:end_idx]

# Remove from line 162 to 185
fixed_lines = lines[:161] + [GRAPH_NODES + "\n"] + lines[185:]

with open("worker/recommender.py", "w") as f:
    f.writelines(fixed_lines)
print("repaired")
