# Android Resource Analyzer

> 🇫🇷 [Version française](README.fr.md)

Finds the unused resources, classes and assets of an Android project, explains why each one is unused, and generates a cleanup script.

It is a static analysis written in Python: it reads your sources without running Gradle or building the project. It covers Kotlin, Java, XML layouts, **ViewBinding** and **DataBinding**.

![Dashboard of the web interface, showing the analysis of google/iosched](docs/screenshot.png)

*Analysis of [google/iosched](https://github.com/google/iosched), the open source Google I/O app.*

## Quick start

Requires Python 3.11 or later. Flask is the only dependency.

```bash
git clone https://github.com/druelle-mobile/Android-Resources-Analyzer.git
cd Android-Resources-Analyzer
python3 -m venv venv
source venv/bin/activate            # Windows: .\venv\Scripts\Activate.ps1
pip install -r requirements.txt

python app.py /path/to/your/android-project
```

Then open <http://localhost:5000>. Point the tool at the **root** of the project: if you only give it one module, it cannot see how the others use it.

| Option | Effect |
|---|---|
| `--port 8080` | Use another port |
| `--host 0.0.0.0` | Open the interface to the network. There is no authentication: anyone who can reach it reads the names and paths of your project |
| `--export result.json` | Write the results as JSON and exit |
| `--script cleanup.sh` | Write the cleanup script (dry run) and exit |
| `--script cleanup.sh --execute` | Write the script that really deletes, and exit |

To understand a result, `python diagnose.py /path/to/project MyClass` lists what uses an entry and everywhere its name appears.

## Reading the results

- **Used**: reachable from the manifest, from code, from a Gradle script, etc.
- **Unused**: nothing refers to it.
- **Cascade**: only used by other unused entries. For example, a string that only appears in an unused layout.

The interface has filters by status and module, a search, and for each entry what it uses and what uses it.

## Cleaning up

1. Commit your work.
2. Read the deletion plan and run the dry-run script: it only prints what would be done.
3. Run the real script with bash (Git Bash on Windows).
4. Build the project and run its tests.
5. Analyze again: removing classes often frees more resources.

The script is careful:

- It leaves uncertain cases to a manual review: a class sharing its file with used code, several XML elements on one line, resources loaded by a computed name, resources that may override those of a library.
- It skips a values file that changed since the analysis, because line numbers would no longer match. Running it twice is harmless.
- It removes every variant of a resource: `layout-land`, `drawable-hdpi`, translations...
- Paths are quoted, so an unusual file name cannot be run as a command.

## What is detected

**Entries**: strings, plurals, colors, dimens, styles, attrs, styleables, arrays, bools, integers, ids, layouts, drawables, mipmaps, menus, navigation graphs, animations, fonts, raw and xml files, assets, Kotlin and Java classes. Gradle `resValue` and `buildConfigField` are listed but always considered used.

**ViewBinding**
- Any mention of the generated class: `inflate`, `bind`, `::inflate`, types, generic arguments, imports and import aliases, delegates such as `by viewBinding(...)`
- `<include>`, `<merge>`, layout variants, `tools:viewBindingIgnore`
- Ids declared in `ids.xml` and read as binding properties

**DataBinding**
- `<layout>` files, custom names with `<data class="...">`, `DataBindingUtil` calls
- `<variable>` and `<import>`, with aliases, generics and nested classes
- `@{...}` and `@={...}` expressions: `@string`, `@plurals`, `@dimen`, `@stringArray`, `@colorStateList`..., static calls, method references
- `@BindingAdapter`, `@InverseBindingAdapter` and `@BindingMethods`, used when a layout uses their attribute; `@BindingConversion`, always kept

**Other references**
- `R.type.name`, with aliased or static imports of `R`; `@type/name` and `?attr/name` in every XML file
- Classes named in XML: custom views, fragments, behaviors, preferences
- Manifest components, with the namespace read from Gradle
- `getIdentifier()` with a full or partial name, `android.resource://` addresses, asset paths
- `tools:keep` rules and `tools:ignore="UnusedResources"`
- Classes found by annotation processors (Hilt and Dagger modules, `@AutoService`, `@Keep`...) and test source sets

## Limitations

The tool prefers keeping too much over deleting too much, but it does not compile anything. **Always build and test after a cleanup.**

It may report as unused something that is used:
- by a library, a remote page or native code. The analyzer does not read dependencies, so a resource overriding a library's is only recognised by well-known prefixes (`abc_`, `mtrl_`, `exo_`...)
- by another project, if you analyze a library
- through reflection or an annotation processor that it does not know
- in ProGuard/R8 rules, which are not read

It may miss dead code:
- Anything named in the code of a class is considered used, even if that class is itself unused. Run the analysis again after each cleanup.
- Classes are matched by name: two classes with the same name can keep each other alive.
- It works on whole classes and files, not on functions.

Not supported: Compose Multiplatform resources (`Res.string.x`), and source folders outside `src/<source set>/java` or `kotlin`.

## Tested on real projects

| Project | Entries | Unused | Time |
|---|---|---|---|
| [google/iosched](https://github.com/google/iosched) (`738e1e0`): DataBinding, ViewBinding, Hilt, multi-module | 1,521 | 62 | about 1 s |
| [wikimedia/apps-android-wikipedia](https://github.com/wikimedia/apps-android-wikipedia) (`98140ea`): ViewBinding, Compose | 6,131 | 726 | about 16 s |

For both, each unused entry was compared with a plain text search of its name in the project. The cleanup script was then run on a copy: XML files were still valid, and no remaining code or XML referred to a deleted resource or layout. The cleaned projects were **not** compiled.

## How it works

| Phase | File | Role |
|---|---|---|
| 1 | `collector.py`, `parsers/` | Index resources, classes, Gradle files and manifests |
| 2 | `reference_resolver.py` | Link code, XML, bindings and strings to resources |
| 3 | `class_analyzer.py` | Link classes and top-level functions to each other |
| 4 | `usage_marker.py` | Follow the links from the entry points |
| 5 | `app.py`, `templates/` | Web interface and API |
| 6 | `deletion_generator.py` | Deletion plan and bash script |

The phases can be used from Python:

```python
from collector import collect_project
from reference_resolver import build_dependency_graph
from class_analyzer import analyze_classes
from usage_marker import mark_usage

index = collect_project("/path/to/project")
build_dependency_graph(index)
analyze_classes(index)
print(mark_usage(index)["stats"])
```

<details>
<summary>REST API</summary>

| Endpoint | Description |
|---|---|
| `GET /api/summary` | Statistics, modules, binding features of each module |
| `GET /api/entries?category=&status=&search=&module=&kind=&exclude_tests=&sort=&order=` | Filtered list |
| `GET /api/entry/<ref>` | One entry and its links, for example `R.string.app_name` |
| `GET /api/dependency-tree/<ref>?depth=3` | What an entry uses (depth up to 6) |
| `GET /api/usage-tree/<ref>?depth=3` | What uses an entry (depth up to 6) |
| `GET /api/unused` | Unused entries by category |
| `GET /api/cascade-chains` | Why cascade entries are unused |
| `GET /api/deletion-plan` | Deletion plan |
| `GET /api/deletion-script?mode=dry_run` | Bash script (`dry_run` or `execute`) |

</details>

## Tests

```bash
python run_tests.py               # everything (273 tests)
python run_tests.py databinding   # one module
```

Modules: `phase1` to `phase6`, `edge`, `viewbinding`, `databinding`, `false_unused`, `script`. The `script` tests run the generated script on temporary projects and need bash.

## License

[MIT](LICENSE)
