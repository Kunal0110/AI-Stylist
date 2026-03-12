import sys

with open("worker/recommender.py", "r") as f:
    code = f.read()

find_similar_start = code.find("    def find_similar(")
find_similar_end = code.find("    def _get_wardrobe_item(")
rerank_start = code.find("    def _rerank(")
rerank_end = code.find("    def _dimension_payload(")

if find_similar_start == -1 or find_similar_end == -1 or rerank_start == -1 or rerank_end == -1:
    print("Could not find bounds")
    sys.exit(1)

with open("patch_graph.py", "r") as f:
    patch_code = f.read()
    
# Extract the GRAPH_NODES string from patch_graph.py
start_idx = patch_code.find('GRAPH_NODES = """') + len('GRAPH_NODES = """')
end_idx = patch_code.find('"""\n\n# Now replace')
GRAPH_NODES = patch_code[start_idx:end_idx]

new_code = code[:find_similar_start] + GRAPH_NODES + "\n" + code[find_similar_end:]

final_rerank_start = new_code.find("    def _rerank(")
final_rerank_end = new_code.find("    def _dimension_payload(")

new_code = new_code[:final_rerank_start] + new_code[final_rerank_end:]

with open("worker/recommender.py", "w") as f:
    f.write(new_code)
print("patch successful")
