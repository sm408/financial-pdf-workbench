"""Build the graphify code graph of the project (AST only, no LLM, no API key).  python tools/build_graph.py
Covers workbench/, tests/, tools/ and scripts/ so that "which tests touch this module" is answerable (see tools/impact.py).
Output: graphify-out/ (git-ignored).  Query it:  graphify query "how are tables built from a pdf page"
"""
import json
import sys
from pathlib import Path


ROOTS = ("workbench", "tests", "tools", "scripts")


def main(*roots):
    roots = roots or ROOTS
    from graphify.analyze import god_nodes, suggest_questions, surprising_connections
    from graphify.build import build_from_json
    from graphify.cluster import cluster, score_all
    from graphify.detect import detect
    from graphify.export import to_json
    from graphify.extract import collect_files, extract
    from graphify.report import generate

    code, det = [], {"files": {"code": []}}
    for r in roots:
        d = detect(Path(r))
        det = d if not code else det
        for f in d["files"].get("code", []):
            code.extend(collect_files(Path(f)) if Path(f).is_dir() else [Path(f)])
    root = "."
    ex = extract(code, cache_root=Path(root))
    G = build_from_json(ex, root=root, directed=False)
    if G.number_of_nodes() == 0:
        raise SystemExit("empty graph: extraction produced no nodes")
    com = cluster(G)
    labels = {c: f"Community {c}" for c in com}
    out = Path("graphify-out")
    out.mkdir(exist_ok=True)
    if not to_json(G, com, str(out / "graph.json")):
        raise SystemExit("refused to shrink graph.json")
    (out / "GRAPH_REPORT.md").write_text(generate(G, com, score_all(G, com), labels, god_nodes(G), surprising_connections(G, com), det,
                                                  {"input": 0, "output": 0}, root, suggested_questions=suggest_questions(G, com, labels)), encoding="utf-8")
    print(f"graph: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges, {len(com)} communities")


if __name__ == "__main__":
    main(*sys.argv[1:])
