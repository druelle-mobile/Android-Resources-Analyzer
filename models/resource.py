"""
Data models representing all types of Android resources, assets, classes, and Gradle-defined values.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class ResourceCategory(Enum):
    """Top-level categories for the web UI tabs."""
    STRING = "strings"
    DRAWABLE = "drawables"
    LAYOUT = "layouts"
    STYLE = "styles"
    DIMEN = "dimensions"
    COLOR = "colors"
    FONT = "fonts"
    ASSET = "assets"
    MENU = "menus"
    NAVIGATION = "navigation"
    ANIM = "animations"
    MIPMAP = "mipmaps"
    RAW = "raw"
    XML = "xml"
    ATTR = "attrs"
    ARRAY = "arrays"
    PLURAL = "plurals"
    INTEGER = "integers"
    BOOL = "bools"
    ID = "ids"
    KOTLIN_CLASS = "kotlin_classes"
    JAVA_CLASS = "java_classes"
    GRADLE_RES = "gradle_resources"
    ANIMATOR = "animators"


class UsageStatus(Enum):
    USED = "used"
    UNUSED = "unused"
    UNUSED_CASCADE = "unused_cascade"
    UNKNOWN = "unknown"  # e.g. referenced via reflection


@dataclass
class ResourceLocation:
    """Where a resource is defined."""
    file_path: str
    line_start: Optional[int] = None
    line_end: Optional[int] = None


@dataclass
class ResourceDefinition:
    """
    One place that defines a resource. A resource often has several: layout/
    and layout-land/, values/ and values-fr/, or one per build variant.
    """
    file_path: str
    kind: str  # "file" (delete the file) or "element" (remove lines)
    qualifiers: list[str] = field(default_factory=list)
    line_start: int = 0
    line_end: int = 0
    # False when the element shares a line with something else
    exclusive: bool = False


@dataclass
class ResourceEntry:
    """
    A single resource or class entry in the project.
    This is the fundamental node in the dependency graph.
    """
    # Identity
    name: str
    category: ResourceCategory
    resource_type: str  # e.g. "string", "drawable", "layout", "class", etc.

    # Location
    location: ResourceLocation = field(default_factory=lambda: ResourceLocation(""))

    # For file-based resources (drawables, fonts, raw, assets...)
    file_path: Optional[str] = None
    file_extension: Optional[str] = None

    # For value-based resources (strings, dimens, colors...)
    value: Optional[str] = None

    # For styles: parent reference
    parent_style: Optional[str] = None

    # For classes: fully qualified name
    qualified_name: Optional[str] = None
    class_kind: Optional[str] = None  # class, interface, object, enum, annotation, sealed, data

    # Qualifiers (hdpi, night, land, v21, etc.)
    qualifiers: list[str] = field(default_factory=list)

    # The canonical R reference: R.type.name or file path for assets
    canonical_ref: str = ""

    # Every file or element that defines this entry
    definitions: list[ResourceDefinition] = field(default_factory=list)

    # Usage tracking (populated in Phase 4)
    status: UsageStatus = UsageStatus.UNKNOWN
    used_by: list[str] = field(default_factory=list)       # canonical_refs that use this
    depends_on: list[str] = field(default_factory=list)     # canonical_refs this uses

    # Deletion instructions (populated in Phase 6)
    deletion_instructions: Optional[str] = None

    # Extra metadata
    metadata: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.canonical_ref:
            if self.category == ResourceCategory.ASSET:
                self.canonical_ref = f"asset:{self.name}"
            elif self.category in (ResourceCategory.KOTLIN_CLASS, ResourceCategory.JAVA_CLASS):
                self.canonical_ref = f"class:{self.qualified_name or self.name}"
            elif self.category == ResourceCategory.GRADLE_RES:
                self.canonical_ref = f"gradle:{self.resource_type}.{self.name}"
            else:
                self.canonical_ref = f"R.{self.resource_type}.{self.name}"

    def __hash__(self):
        return hash(self.canonical_ref)

    def __eq__(self, other):
        if not isinstance(other, ResourceEntry):
            return False
        return self.canonical_ref == other.canonical_ref


@dataclass
class ProjectIndex:
    """
    Complete index of all resources and classes in a project.
    Maps canonical_ref -> ResourceEntry for fast lookup.
    """
    resources: dict[str, ResourceEntry] = field(default_factory=dict)
    # Separate lookup by category for the UI
    by_category: dict[ResourceCategory, list[ResourceEntry]] = field(default_factory=dict)
    # Project root path
    project_root: str = ""
    # Errors encountered during parsing
    parse_errors: list[str] = field(default_factory=list)

    # --- Facts collected in Phase 1 and consumed by the next phases ---
    # Parsed source files, by relative path (see parsers/source_parser.py)
    source_files: dict = field(default_factory=dict)
    # Parsed manifests (see parsers/manifest_parser.py)
    manifests: list[dict] = field(default_factory=list)
    # Per module: {"namespace", "view_binding", "data_binding"}
    modules: dict[str, dict] = field(default_factory=dict)
    # Binding facts per layout ref (see parsers/layout_parser.py)
    layouts: dict[str, dict] = field(default_factory=dict)
    # (owner ref, class name, module) for names written in XML
    xml_class_names: list[tuple[str, str, str]] = field(default_factory=list)
    # (owner ref, text) for plain strings written in XML
    xml_literals: list[tuple[str, str]] = field(default_factory=list)
    # (reason, ref) used by something outside the graph: Gradle, tools:keep...
    # The ref may contain "*" wildcards.
    external_refs: list[tuple[str, str]] = field(default_factory=list)
    # getIdentifier() calls whose name is computed: {"type", "file", "line"}
    dynamic_lookups: list[dict] = field(default_factory=list)

    # Lazily built lookup tables
    _normalized: Optional[dict[str, str]] = field(default=None, repr=False)
    _classes_by_name: Optional[dict[str, list[str]]] = field(default=None, repr=False)

    def add(self, entry: ResourceEntry):
        """Add an entry, merging it with the other definitions of the same resource."""
        self._normalized = self._classes_by_name = None
        existing = self.resources.get(entry.canonical_ref)
        category = self.by_category.setdefault(entry.category, [])
        if existing is None:
            self.resources[entry.canonical_ref] = entry
            category.append(entry)
            return

        # The default (unqualified) definition is the one shown to the user
        main, other = existing, entry
        if existing.qualifiers and not entry.qualifiers:
            main, other = entry, existing
            self.resources[entry.canonical_ref] = entry
            old_list = self.by_category[existing.category]
            old_list[:] = [e for e in old_list if e is not existing]
            category.append(entry)
        main.depends_on.extend(d for d in other.depends_on if d not in main.depends_on)
        main.definitions.extend(other.definitions)
        for key, value in other.metadata.items():
            main.metadata.setdefault(key, value)

    def get(self, canonical_ref: str) -> Optional[ResourceEntry]:
        return self.resources.get(canonical_ref)

    def get_by_category(self, category: ResourceCategory) -> list[ResourceEntry]:
        return self.by_category.get(category, [])

    def total_count(self) -> int:
        return len(self.resources)

    def summary(self) -> dict[str, int]:
        return {cat.value: len(entries) for cat, entries in self.by_category.items()}

    # --- Lookups -----------------------------------------------------------

    def add_edge(self, from_ref: str, to_ref: str) -> bool:
        """Record that from_ref uses to_ref, in both directions."""
        source, target = self.resources.get(from_ref), self.resources.get(to_ref)
        if source is None or target is None or source is target:
            return False
        if to_ref not in source.depends_on:
            source.depends_on.append(to_ref)
        if from_ref not in target.used_by:
            target.used_by.append(from_ref)
        return True

    def resolve_resource(self, ref: str) -> Optional[str]:
        """
        Canonical ref of a resource reference. Code writes R.style.Theme_App for
        the style "Theme.App", and an expression may append calls to a name
        (@string/title.length()), so both forms are tried.
        """
        if ref in self.resources:
            return ref
        if self._normalized is None:
            self._normalized = {}
            for key, entry in self.resources.items():
                if key.startswith("R."):
                    name = entry.name.replace(".", "_")
                    self._normalized.setdefault(f"R.{entry.resource_type}.{name}", key)
        parts = ref.split(".", 2)
        if len(parts) != 3 or parts[0] != "R":
            return None
        _, res_type, name = parts
        while True:
            found = self._normalized.get(f"R.{res_type}.{name.replace('.', '_')}")
            if found or "." not in name:
                return found
            name = name.rsplit(".", 1)[0]

    def resolve_styleable(self, name: str) -> list[str]:
        """R.styleable.MyView_barColor uses both the styleable and the attribute."""
        full = self.resolve_resource(f"R.styleable.{name}")
        if full:
            return [full]
        cut = len(name)
        while (cut := name.rfind("_", 0, cut)) > 0:
            styleable = self.resolve_resource(f"R.styleable.{name[:cut]}")
            if styleable:
                attr = self.resolve_resource(f"R.attr.{name[cut + 1:]}")
                return [styleable] + ([attr] if attr else [])
        return []

    def classes_named(self, simple_name: str) -> list[str]:
        """Refs of all project classes with this simple name."""
        if self._classes_by_name is None:
            self._classes_by_name = {}
            for ref, entry in self.resources.items():
                if ref.startswith("class:"):
                    self._classes_by_name.setdefault(entry.name, []).append(ref)
        return self._classes_by_name.get(simple_name, [])

    def resolve_class_name(self, name: str, namespace: str = "",
                           allow_members: bool = False) -> list[str]:
        """
        Resolve a class name written outside of code: "com.app.Foo",
        "com.app.Outer$Inner", ".ui.Foo" or "Foo".
        With allow_members, "com.app.Foo.BAR" also resolves to Foo.
        """
        name = name.replace("$", ".")
        relative = name.startswith(".")
        if relative or "." not in name:
            suffix = "." + name.lstrip(".")
            if namespace and f"class:{namespace}{suffix}" in self.resources:
                return [f"class:{namespace}{suffix}"]
            # Unknown namespace: accept every class that could be meant
            return [ref for ref in self.classes_named(suffix.rsplit(".", 1)[1])
                    if ("." + ref[len("class:"):]).endswith(suffix)]
        while "." in name:
            if f"class:{name}" in self.resources:
                return [f"class:{name}"]
            if not allow_members:
                break
            name = name.rsplit(".", 1)[0]
        return []
