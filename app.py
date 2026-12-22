"""
Phase 5: Flask API + Web Server

Serves the analysis results through a REST API and provides
a web interface for browsing resources, dependencies, and usage.
"""

import os
import sys
import time
import argparse
from dataclasses import asdict

from flask import Flask, Response, jsonify, request, render_template

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from models.resource import ProjectIndex, ResourceEntry, UsageStatus
from collector import collect_project, export_index_json
from reference_resolver import build_dependency_graph
from class_analyzer import analyze_classes
from usage_marker import mark_usage
from deletion_generator import generate_deletion_plan, generate_shell_script, generate_deletion_report
from utils.helpers import is_test_path, module_of, use_utf8_output

app = Flask(__name__, static_folder=None)

# Global state — populated on startup
_index: ProjectIndex = None
_analysis_result: dict = None
_deletion_plan = None
_project_root: str = ""


# ─── Category grouping for the UI tabs ───────────────────────────────────────

TAB_CONFIG = [
    {"id": "dashboard",      "label": "Dashboard",           "icon": "📊", "categories": []},
    {"id": "strings",        "label": "Strings",             "icon": "🔤", "categories": ["strings"]},
    {"id": "drawables",      "label": "Drawables",           "icon": "🎨", "categories": ["drawables"]},
    {"id": "layouts",        "label": "Layouts",             "icon": "📐", "categories": ["layouts"]},
    {"id": "styles",         "label": "Styles & Themes",     "icon": "🎭", "categories": ["styles"]},
    {"id": "dimensions",     "label": "Dimensions",          "icon": "📏", "categories": ["dimensions"]},
    {"id": "colors",         "label": "Colors",              "icon": "🌈", "categories": ["colors"]},
    {"id": "fonts",          "label": "Fonts",               "icon": "✏️",  "categories": ["fonts"]},
    {"id": "assets",         "label": "Assets",              "icon": "📦", "categories": ["assets"]},
    {"id": "menus_nav",      "label": "Menus & Nav",         "icon": "🧭", "categories": ["menus", "navigation"]},
    {"id": "animations",     "label": "Animations",          "icon": "✨", "categories": ["animations", "animators"]},
    {"id": "other_res",      "label": "Other Resources",     "icon": "📁", "categories": ["raw", "xml", "mipmaps", "arrays", "attrs", "integers", "bools", "plurals", "ids"]},
    {"id": "classes",        "label": "Classes",             "icon": "🏗️",  "categories": ["kotlin_classes", "java_classes"]},
    {"id": "gradle",         "label": "Gradle",              "icon": "🔧", "categories": ["gradle_resources"]},
]


def _entry_to_dict(entry: ResourceEntry) -> dict:
    """Convert a ResourceEntry to a JSON-serializable dict."""
    cascade_chains = entry.metadata.get("cascade_chains", [])
    fp = entry.file_path or (entry.location.file_path if entry.location else None) or ""
    return {
        "canonical_ref": entry.canonical_ref,
        "name": entry.name,
        "category": entry.category.value,
        "resource_type": entry.resource_type,
        "status": entry.status.value,
        "file_path": entry.file_path,
        "location": {
            "file": entry.location.file_path if entry.location else None,
            "line_start": entry.location.line_start if entry.location else None,
            "line_end": entry.location.line_end if entry.location else None,
        },
        "value": entry.value,
        "qualifiers": entry.qualifiers,
        "parent_style": entry.parent_style,
        "qualified_name": entry.qualified_name,
        "class_kind": entry.class_kind,
        "depends_on": entry.depends_on,
        "used_by": entry.used_by,
        "cascade_chains": cascade_chains,
        "metadata": {
            k: v for k, v in entry.metadata.items()
            if k != "cascade_chains" and isinstance(v, (str, int, float, bool, list, type(None)))
        },
        "deletion_instructions": entry.deletion_instructions,
        "definitions": [asdict(d) for d in entry.definitions],
        "module": module_of(fp),
        "is_test": is_test_path(fp),
    }


# ─── API Routes ──────────────────────────────────────────────────────────────

@app.route("/")
def index_page():
    return render_template("index.html")


@app.route("/api/summary")
def api_summary():
    """Global summary statistics."""
    stats = _analysis_result.get("stats", {})
    entry_points = _analysis_result.get("entry_points", [])

    # Compute module list from all entries
    modules = set()
    for entry in _index.resources.values():
        fp = entry.file_path or (entry.location.file_path if entry.location else None) or ""
        mod = module_of(fp)
        if mod:
            modules.add(mod)

    return jsonify({
        "project_root": _project_root,
        "stats": stats,
        "entry_point_count": len(entry_points),
        "tabs": TAB_CONFIG,
        "parse_errors": _index.parse_errors[:50],
        "modules": sorted(modules),
        "binding_features": {name or ".": {k: info[k] for k in ("view_binding", "data_binding")
                                           if k in info}
                             for name, info in _index.modules.items()},
    })


@app.route("/api/entries")
def api_entries():
    """
    List entries with filtering.
    Query params:
      - category: comma-separated category values
      - status: used|unused|unused_cascade (comma-separated)
      - search: text search in name, file_path, qualified_name, value
      - sort: name|status|category|file_path|module|class_kind|qualified_name (default: name)
      - order: asc|desc (default: asc)
      - module: filter by module name (comma-separated)
      - exclude_tests: "true" to exclude test classes
      - kind: filter by class_kind (comma-separated: class, interface, data_class, etc.)
    """
    # Parse filters
    categories = request.args.get("category", "").split(",") if request.args.get("category") else []
    statuses = request.args.get("status", "").split(",") if request.args.get("status") else []
    search = request.args.get("search", "").lower()
    sort_by = request.args.get("sort", "name")
    order = request.args.get("order", "asc")
    modules = request.args.get("module", "").split(",") if request.args.get("module") else []
    exclude_tests = request.args.get("exclude_tests", "").lower() == "true"
    kinds = request.args.get("kind", "").split(",") if request.args.get("kind") else []

    results = []
    for entry in _index.resources.values():

        # Category filter
        if categories and entry.category.value not in categories:
            continue

        # Status filter
        if statuses and entry.status.value not in statuses:
            continue

        fp = entry.file_path or (entry.location.file_path if entry.location else None) or ""

        # Test filter
        if exclude_tests and is_test_path(fp):
            continue

        # Module filter
        if modules:
            entry_module = module_of(fp)
            if entry_module not in modules:
                continue

        # Kind filter
        if kinds and (entry.class_kind or "") not in kinds:
            continue

        # Search filter
        if search:
            searchable = " ".join(filter(None, [
                entry.name,
                entry.file_path or "",
                entry.qualified_name or "",
                entry.value or "",
                entry.canonical_ref,
            ])).lower()
            if search not in searchable:
                continue

        results.append(_entry_to_dict(entry))

    # Sort — support all sortable fields with smart ordering
    status_order = {"unused": 0, "unused_cascade": 1, "used": 2}

    def sort_key(x):
        val = x.get(sort_by)
        if sort_by == "status":
            return status_order.get(val, 3)
        if val is None:
            return ""
        if isinstance(val, str):
            return val.lower()
        return str(val)

    results.sort(key=sort_key, reverse=(order == "desc"))

    return jsonify({
        "count": len(results),
        "entries": results,
    })


@app.route("/api/entry/<path:canonical_ref>")
def api_entry_detail(canonical_ref):
    """Detailed view of a single entry with full dependency chain."""
    entry = _index.get(canonical_ref)
    if not entry:
        return jsonify({"error": "Entry not found"}), 404

    detail = _entry_to_dict(entry)

    # Resolve depends_on entries
    detail["depends_on_details"] = []
    for dep_ref in entry.depends_on:
        dep = _index.get(dep_ref)
        if dep:
            detail["depends_on_details"].append({
                "canonical_ref": dep.canonical_ref,
                "name": dep.name,
                "category": dep.category.value,
                "status": dep.status.value,
            })
        else:
            detail["depends_on_details"].append({
                "canonical_ref": dep_ref,
                "name": dep_ref.split(".")[-1] if "." in dep_ref else dep_ref,
                "category": "unknown",
                "status": "external",
            })

    # Resolve used_by entries
    detail["used_by_details"] = []
    for user_ref in entry.used_by:
        if user_ref == "manifest":
            detail["used_by_details"].append({
                "canonical_ref": "manifest",
                "name": "AndroidManifest.xml",
                "category": "manifest",
                "status": "used",
            })
            continue
        user = _index.get(user_ref)
        if user:
            detail["used_by_details"].append({
                "canonical_ref": user.canonical_ref,
                "name": user.name,
                "category": user.category.value,
                "status": user.status.value,
            })

    return jsonify(detail)


def _requested_depth() -> int:
    """Trees grow quickly with depth: keep it between 0 and 6."""
    return max(0, min(request.args.get("depth", 3, type=int), 6))


@app.route("/api/dependency-tree/<path:canonical_ref>")
def api_dependency_tree(canonical_ref):
    """
    Build a dependency tree (downward) from a given entry.
    Limited depth to avoid cycles.
    """
    max_depth = _requested_depth()

    def _build_tree(ref, depth, visited):
        if depth > max_depth or ref in visited:
            return None
        visited.add(ref)
        entry = _index.get(ref)
        if not entry:
            return {"ref": ref, "name": ref, "status": "external", "children": []}

        children = []
        for dep_ref in entry.depends_on:
            child = _build_tree(dep_ref, depth + 1, visited.copy())
            if child:
                children.append(child)

        return {
            "ref": entry.canonical_ref,
            "name": entry.name,
            "category": entry.category.value,
            "status": entry.status.value,
            "children": children,
        }

    tree = _build_tree(canonical_ref, 0, set())
    if tree is None:
        return jsonify({"error": "Entry not found"}), 404
    return jsonify(tree)


@app.route("/api/usage-tree/<path:canonical_ref>")
def api_usage_tree(canonical_ref):
    """
    Build a usage tree (upward) from a given entry — who uses this?
    """
    max_depth = _requested_depth()

    def _build_tree(ref, depth, visited):
        if depth > max_depth or ref in visited:
            return None
        visited.add(ref)
        entry = _index.get(ref)
        if not entry:
            return {"ref": ref, "name": ref, "status": "external", "parents": []}

        parents = []
        for user_ref in entry.used_by:
            if user_ref == "manifest":
                parents.append({"ref": "manifest", "name": "AndroidManifest.xml",
                                "category": "manifest", "status": "used", "parents": []})
                continue
            parent = _build_tree(user_ref, depth + 1, visited.copy())
            if parent:
                parents.append(parent)

        return {
            "ref": entry.canonical_ref,
            "name": entry.name,
            "category": entry.category.value,
            "status": entry.status.value,
            "parents": parents,
        }

    tree = _build_tree(canonical_ref, 0, set())
    if tree is None:
        return jsonify({"error": "Entry not found"}), 404
    return jsonify(tree)


@app.route("/api/unused")
def api_unused():
    """List all unused entries grouped by category."""
    unused = {}
    for entry in _index.resources.values():
        if entry.status in (UsageStatus.UNUSED, UsageStatus.UNUSED_CASCADE):
            cat = entry.category.value
            if cat not in unused:
                unused[cat] = []
            unused[cat].append(_entry_to_dict(entry))

    # Sort within each category
    for cat in unused:
        unused[cat].sort(key=lambda x: x["name"])

    total = sum(len(v) for v in unused.values())
    return jsonify({"total_unused": total, "by_category": unused})


@app.route("/api/cascade-chains")
def api_cascade_chains():
    """List all cascade chains for visualization."""
    chains = _analysis_result.get("cascade_chains", {})
    result = []
    for ref, chain_list in chains.items():
        entry = _index.get(ref)
        if entry:
            result.append({
                "entry": _entry_to_dict(entry),
                "chains": chain_list,
            })
    return jsonify({"count": len(result), "chains": result})


@app.route("/api/deletion-plan")
def api_deletion_plan():
    """
    Structured deletion report from the real deletion generator.
    """
    if _deletion_plan is None:
        return jsonify({"error": "No deletion plan available"}), 500

    report = generate_deletion_report(_deletion_plan, _index)
    return jsonify(report)


@app.route("/api/deletion-script")
def api_deletion_script():
    """
    Generate and return the cleanup shell script.
    Query param: mode=dry_run (default) or mode=execute
    """
    if _deletion_plan is None:
        return jsonify({"error": "No deletion plan available"}), 500

    mode = request.args.get("mode", "dry_run")
    dry_run = mode != "execute"

    content = generate_shell_script(_deletion_plan, _index, dry_run=dry_run)

    return Response(
        content,
        mimetype="text/x-shellscript",
        headers={
            "Content-Disposition": f'attachment; filename="cleanup_{"dry" if dry_run else "exec"}.sh"'
        },
    )


# ─── Analysis Runner ─────────────────────────────────────────────────────────

def run_analysis(project_root: str, verbose: bool = True):
    """Run the full analysis pipeline and build the deletion plan."""
    global _index, _analysis_result, _deletion_plan, _project_root
    _project_root = os.path.abspath(project_root)

    print(f"\n{'='*60}")
    print(f"Android Resource Analyzer")
    print(f"Project: {project_root}")
    print(f"{'='*60}\n")

    total_start = time.time()

    print("Phase 1: Indexing...")
    _index = collect_project(project_root, verbose=verbose)

    print("\nPhase 2: Reference Resolution...")
    build_dependency_graph(_index, verbose=verbose)

    print("\nPhase 3: Class Analysis...")
    analyze_classes(_index, verbose=verbose)

    print("\nPhase 4: Usage Marking...")
    _analysis_result = mark_usage(_index, verbose=verbose)

    print("\nPhase 6: Deletion Generator...")
    _deletion_plan = generate_deletion_plan(_index, verbose=verbose)

    total = time.time() - total_start
    print(f"\n{'='*60}")
    print(f"Total analysis time: {total:.2f}s")
    print(f"{'='*60}\n")


# ─── Main ────────────────────────────────────────────────────────────────────

LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def main():
    use_utf8_output()
    parser = argparse.ArgumentParser(description="Android Resource Analyzer")
    parser.add_argument("project", help="Path to the Android project (or to one of its modules)")
    parser.add_argument("--port", type=int, default=5000, help="Port (default 5000)")
    parser.add_argument("--host", default="127.0.0.1",
                        help="Host (default 127.0.0.1). There is no authentication: any other "
                             "value lets the network read the names and paths of your project")
    parser.add_argument("--export", metavar="FILE", help="Write the results as JSON and exit")
    parser.add_argument("--script", metavar="FILE",
                        help="Write the cleanup script and exit (dry run unless --execute)")
    parser.add_argument("--execute", action="store_true",
                        help="With --script: write the script that really deletes")
    args = parser.parse_args()
    if not os.path.isdir(args.project):
        parser.error(f"not a directory: {args.project}")
    if args.execute and not args.script:
        parser.error("--execute only makes sense with --script")

    run_analysis(args.project)

    if args.export:
        export_index_json(_index, args.export)
    if args.script:
        generate_shell_script(_deletion_plan, _index, args.script, dry_run=not args.execute)
        print(f"Script written to {args.script}")
    if args.export or args.script:
        return

    if args.host in LOCAL_HOSTS:
        # Refuse requests a web page would send through a rebound domain name
        app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost", "[::1]"]
    print(f"Starting web server at http://{args.host}:{args.port}")
    app.run(host=args.host, port=args.port, debug=False)


if __name__ == "__main__":
    main()
