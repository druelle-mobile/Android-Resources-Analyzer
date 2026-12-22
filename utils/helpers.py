"""
Shared utilities for exploring Android projects.
"""

import os
import sys
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path
from typing import Optional


# Android resource directory names (the resource type has the same name)
RES_DIR_TYPES = frozenset({
    "drawable", "mipmap", "layout", "menu", "anim", "animator", "color", "font",
    "raw", "xml", "navigation", "transition", "interpolator",
})

# Never searched for modules. buildSrc and build-logic hold Gradle code, not app code.
SKIPPED_DIRS = frozenset({
    "build", "out", "gradle", "buildSrc", "build-logic", "node_modules", "__pycache__",
})

TEST_SOURCE_SET_PREFIXES = ("test", "androidTest", "androidInstrumentedTest",
                            "androidUnitTest", "commonTest", "sharedTest")


def use_utf8_output():
    """Windows consoles often default to cp1252, which cannot print our symbols."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def parse_res_dir_name(dir_name: str) -> tuple[Optional[str], list[str]]:
    """
    Parse a resource directory name like 'drawable-hdpi-v21' into
    (type, [qualifiers]). Returns (None, []) if it is not a resource directory.
    """
    base, *qualifiers = dir_name.split("-")
    if base not in RES_DIR_TYPES and base != "values":
        return None, []
    return base, qualifiers


def resource_name_from_file(file_path: str) -> str:
    """Resource name of a file: everything before the first dot (bg.9.png -> bg)."""
    return os.path.basename(file_path).split(".", 1)[0]


def safe_parse_xml(file_path: str) -> Optional[ET.Element]:
    """Parse an XML file safely, returning None on error."""
    try:
        return ET.parse(file_path).getroot()
    except (ET.ParseError, OSError, UnicodeDecodeError, ValueError, LookupError):
        return None


def find_all_files(root_dir: str, extensions: Optional[set[str]] = None) -> list[str]:
    """Recursively list files under root_dir, optionally filtered by extension."""
    results = []
    for dirpath, dirnames, filenames in os.walk(root_dir):
        dirnames.sort()
        for f in sorted(filenames):
            if extensions is None or Path(f).suffix.lower() in extensions:
                results.append(os.path.join(dirpath, f))
    return results


def _subdirs(path: str) -> list[str]:
    try:
        return sorted(e.name for e in os.scandir(path) if e.is_dir())
    except OSError:
        return []


def _is_module(path: str) -> bool:
    src = os.path.join(path, "src")
    for source_set in _subdirs(src):
        full = os.path.join(src, source_set)
        if os.path.isfile(os.path.join(full, "AndroidManifest.xml")):
            return True
        if {"java", "kotlin", "res", "assets"} & set(_subdirs(full)):
            return True
    return False


def _walk_project(project_root: str):
    """Walk project folders, without entering src/, build outputs or hidden folders."""
    for dirpath, dirnames, filenames in os.walk(project_root):
        dirnames[:] = sorted(d for d in dirnames
                             if d not in SKIPPED_DIRS and d != "src" and not d.startswith("."))
        yield dirpath, filenames


def find_android_modules(project_root: str) -> list[str]:
    """
    Find every module (a folder with src/<source set>/...), at any depth, so
    that nested modules such as feature/home are analysed too.
    """
    return _find_modules_cached(os.path.abspath(project_root)).copy()


@lru_cache(maxsize=4)
def _find_modules_cached(project_root: str) -> list[str]:
    return [d for d, _ in _walk_project(project_root) if _is_module(d)]


def clear_caches():
    _find_modules_cached.cache_clear()


def find_source_sets(project_root: str) -> list[str]:
    """All src/<source set> directories (main, debug, flavors, tests...)."""
    return [os.path.join(module, "src", name)
            for module in find_android_modules(project_root)
            for name in _subdirs(os.path.join(module, "src"))]


def find_res_dirs(project_root: str) -> list[str]:
    """
    Resource roots: folders holding values/, layout/, drawable-hdpi/...
    They are recognised by content, which also covers custom srcDirs such as
    src/main/res-flags. Compose Multiplatform resources use another API
    (Res.string.x) and are left out.
    """
    res_dirs = []
    for source_set in find_source_sets(project_root):
        for dirpath, dirnames, _ in os.walk(source_set):
            if dirpath == source_set:
                dirnames[:] = [d for d in dirnames
                               if d not in ("java", "kotlin", "assets", "composeResources")]
            dirnames.sort()
            types = [d for d in dirnames if parse_res_dir_name(d)[0]]
            if types:
                res_dirs.append(dirpath)
                dirnames[:] = [d for d in dirnames if d not in types]
    return res_dirs


def find_asset_dirs(project_root: str) -> list[str]:
    """Find all assets/ directories across source sets."""
    dirs = (os.path.join(ss, "assets") for ss in find_source_sets(project_root))
    return [d for d in dirs if os.path.isdir(d)]


def find_source_dirs(project_root: str) -> list[str]:
    """Find all java/ and kotlin/ source directories."""
    dirs = (os.path.join(ss, sub) for ss in find_source_sets(project_root)
            for sub in ("java", "kotlin"))
    return [d for d in dirs if os.path.isdir(d)]


def find_gradle_files(project_root: str) -> list[str]:
    """Every *.gradle and *.gradle.kts file of the project."""
    return [os.path.join(dirpath, f) for dirpath, files in _walk_project(project_root)
            for f in sorted(files) if f.endswith((".gradle", ".gradle.kts"))]


def find_manifest_files(project_root: str) -> list[str]:
    """Find AndroidManifest.xml files across source sets."""
    files = (os.path.join(ss, "AndroidManifest.xml") for ss in find_source_sets(project_root))
    return [f for f in files if os.path.isfile(f)]


def relative_path(file_path: str, project_root: str) -> str:
    """Path relative to the project root, always with forward slashes."""
    try:
        return os.path.relpath(file_path, project_root).replace(os.sep, "/")
    except ValueError:
        return file_path.replace(os.sep, "/")


def module_of(rel_path: str) -> str:
    """Module folder of a project-relative path ('' for a single-module project)."""
    parts = (rel_path or "").split("/")
    return "/".join(parts[:parts.index("src")]) if "src" in parts else ""


def is_test_path(rel_path: str) -> bool:
    """True for files of test source sets (src/test, src/androidTest, src/testDebug...)."""
    parts = (rel_path or "").split("/")
    if "src" not in parts[:-1]:
        return False
    return parts[parts.index("src") + 1].startswith(TEST_SOURCE_SET_PREFIXES)
