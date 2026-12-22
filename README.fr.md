# Android Resource Analyzer

> 🇬🇧 [English version](README.md)

Trouve les ressources, classes et assets inutilisés d'un projet Android, explique pourquoi chacun est inutilisé, et génère un script de nettoyage.

C'est une analyse statique écrite en Python : elle lit vos sources sans lancer Gradle ni compiler le projet. Elle couvre Kotlin, Java, les layouts XML, **ViewBinding** et **DataBinding**.

![Tableau de bord de l'interface web, avec l'analyse de google/iosched](docs/screenshot.png)

*Analyse de [google/iosched](https://github.com/google/iosched), l'application open source de Google I/O.*

## Démarrage rapide

Python 3.10 ou plus récent est requis. Flask est la seule dépendance.

```bash
git clone https://github.com/druelle-mobile/Android-Resources-Analyzer.git
cd Android-Resources-Analyzer
python3 -m venv venv
source venv/bin/activate            # Windows : .\venv\Scripts\Activate.ps1
pip install -r requirements.txt

python app.py /chemin/vers/votre/projet-android
```

Ouvrez ensuite <http://localhost:5000>. Indiquez la **racine** du projet : avec un seul module, l'outil ne voit pas comment les autres l'utilisent.

| Option | Effet |
|---|---|
| `--port 8080` | Utiliser un autre port |
| `--host 0.0.0.0` | Ouvrir l'interface au réseau. Il n'y a pas d'authentification : toute personne qui y accède lit les noms et chemins de votre projet |
| `--export resultat.json` | Écrire les résultats en JSON puis quitter |
| `--script nettoyage.sh` | Écrire le script de nettoyage (simulation) puis quitter |
| `--script nettoyage.sh --execute` | Écrire le script qui supprime réellement, puis quitter |

Pour comprendre un résultat, `python diagnose.py /chemin/vers/projet MaClasse` liste ce qui utilise un élément et tous les endroits où son nom apparaît.

## Lire les résultats

- **Used** (utilisé) : accessible depuis le manifeste, le code, un script Gradle, etc.
- **Unused** (inutilisé) : rien n'y fait référence.
- **Cascade** : utilisé seulement par d'autres éléments inutilisés. Par exemple, une chaîne qui n'apparaît que dans un layout inutilisé.

L'interface, en anglais, propose des filtres par statut et par module, une recherche et, pour chaque élément, ce qu'il utilise et ce qui l'utilise.

## Nettoyer

1. Commitez votre travail.
2. Lisez le plan de suppression et lancez le script de simulation : il affiche seulement ce qui serait fait.
3. Lancez le vrai script avec bash (Git Bash sous Windows).
4. Compilez le projet et lancez ses tests.
5. Relancez l'analyse : supprimer des classes libère souvent d'autres ressources.

Le script est prudent :

- Il laisse les cas incertains à une vérification manuelle : une classe dont le fichier contient aussi du code utilisé, plusieurs éléments XML sur une ligne, des ressources chargées par un nom calculé, des ressources qui remplacent peut-être celles d'une bibliothèque.
- Il ignore un fichier de valeurs modifié depuis l'analyse, car les numéros de ligne ne correspondraient plus. Le lancer deux fois est sans danger.
- Il supprime toutes les variantes d'une ressource : `layout-land`, `drawable-hdpi`, traductions...
- Les chemins sont protégés : un nom de fichier inhabituel ne peut pas être exécuté comme une commande.

## Ce qui est détecté

**Éléments** : strings, plurals, colors, dimens, styles, attrs, styleables, arrays, bools, integers, ids, layouts, drawables, mipmaps, menus, graphes de navigation, animations, polices, fichiers raw et xml, assets, classes Kotlin et Java. Les `resValue` et `buildConfigField` de Gradle sont listés mais toujours considérés comme utilisés.

**ViewBinding**
- Toute mention de la classe générée : `inflate`, `bind`, `::inflate`, types, arguments génériques, imports et alias d'import, délégués comme `by viewBinding(...)`
- `<include>`, `<merge>`, variantes de layouts, `tools:viewBindingIgnore`
- Les ids déclarés dans `ids.xml` et lus comme propriétés du binding

**DataBinding**
- Les fichiers `<layout>`, les noms personnalisés avec `<data class="...">`, les appels à `DataBindingUtil`
- `<variable>` et `<import>`, avec alias, génériques et classes imbriquées
- Les expressions `@{...}` et `@={...}` : `@string`, `@plurals`, `@dimen`, `@stringArray`, `@colorStateList`..., appels statiques, références de méthodes
- `@BindingAdapter`, `@InverseBindingAdapter` et `@BindingMethods`, utilisés quand un layout emploie leur attribut ; `@BindingConversion`, toujours conservé

**Autres références**
- `R.type.nom`, avec les imports statiques ou les alias de `R` ; `@type/nom` et `?attr/nom` dans tous les fichiers XML
- Les classes nommées dans le XML : vues personnalisées, fragments, behaviors, préférences
- Les composants du manifeste, avec le namespace lu dans Gradle
- `getIdentifier()` avec un nom complet ou partiel, les adresses `android.resource://`, les chemins d'assets
- Les règles `tools:keep` et `tools:ignore="UnusedResources"`
- Les classes trouvées par des processeurs d'annotations (modules Hilt et Dagger, `@AutoService`, `@Keep`...) et les source sets de test

## Limites

L'outil préfère garder trop que supprimer trop, mais il ne compile rien. **Compilez et testez toujours après un nettoyage.**

Il peut déclarer inutilisé un élément qui est utilisé :
- par une bibliothèque, une page distante ou du code natif. L'analyseur ne lit pas les dépendances : une ressource qui remplace celle d'une bibliothèque n'est reconnue que par des préfixes connus (`abc_`, `mtrl_`, `exo_`...)
- par un autre projet, si vous analysez une bibliothèque
- par réflexion, ou par un processeur d'annotations qu'il ne connaît pas
- dans des règles ProGuard/R8, qui ne sont pas lues

Il peut manquer du code mort :
- Tout ce que nomme le code d'une classe est considéré comme utilisé, même si cette classe est elle-même inutilisée. Relancez l'analyse après chaque nettoyage.
- Les classes sont reconnues par leur nom : deux classes du même nom peuvent se maintenir en vie l'une l'autre.
- Il raisonne par classe et par fichier, pas par fonction.

Non pris en charge : les ressources de Compose Multiplatform (`Res.string.x`), et les dossiers de sources hors de `src/<source set>/java` ou `kotlin`.

## Testé sur de vrais projets

| Projet | Éléments | Inutilisés | Durée |
|---|---|---|---|
| [google/iosched](https://github.com/google/iosched) (`738e1e0`) : DataBinding, ViewBinding, Hilt, multi-module | 1 521 | 62 | environ 1 s |
| [wikimedia/apps-android-wikipedia](https://github.com/wikimedia/apps-android-wikipedia) (`98140ea`) : ViewBinding, Compose | 6 131 | 726 | environ 16 s |

Pour les deux, chaque élément inutilisé a été comparé à une simple recherche de son nom dans le projet. Le script de nettoyage a ensuite été lancé sur une copie : les fichiers XML étaient toujours valides, et plus aucun code ni XML ne faisait référence à une ressource ou à un layout supprimé. Les projets nettoyés n'ont **pas** été compilés.

## Fonctionnement

| Phase | Fichier | Rôle |
|---|---|---|
| 1 | `collector.py`, `parsers/` | Indexer les ressources, classes, fichiers Gradle et manifestes |
| 2 | `reference_resolver.py` | Relier le code, le XML, les bindings et les chaînes aux ressources |
| 3 | `class_analyzer.py` | Relier entre elles les classes et les fonctions de premier niveau |
| 4 | `usage_marker.py` | Suivre les liens depuis les points d'entrée |
| 5 | `app.py`, `templates/` | Interface web et API |
| 6 | `deletion_generator.py` | Plan de suppression et script bash |

Les phases sont utilisables depuis Python :

```python
from collector import collect_project
from reference_resolver import build_dependency_graph
from class_analyzer import analyze_classes
from usage_marker import mark_usage

index = collect_project("/chemin/vers/projet")
build_dependency_graph(index)
analyze_classes(index)
print(mark_usage(index)["stats"])
```

<details>
<summary>API REST</summary>

| Endpoint | Description |
|---|---|
| `GET /api/summary` | Statistiques, modules, fonctions de binding de chaque module |
| `GET /api/entries?category=&status=&search=&module=&kind=&exclude_tests=&sort=&order=` | Liste filtrée |
| `GET /api/entry/<ref>` | Un élément et ses liens, par exemple `R.string.app_name` |
| `GET /api/dependency-tree/<ref>?depth=3` | Ce qu'un élément utilise (profondeur 6 au maximum) |
| `GET /api/usage-tree/<ref>?depth=3` | Ce qui utilise un élément (profondeur 6 au maximum) |
| `GET /api/unused` | Éléments inutilisés par catégorie |
| `GET /api/cascade-chains` | Pourquoi les éléments « cascade » sont inutilisés |
| `GET /api/deletion-plan` | Plan de suppression |
| `GET /api/deletion-script?mode=dry_run` | Script bash (`dry_run` ou `execute`) |

</details>

## Tests

```bash
python run_tests.py               # tout (273 tests)
python run_tests.py databinding   # un module
```

Modules : `phase1` à `phase6`, `edge`, `viewbinding`, `databinding`, `false_unused`, `script`. Les tests `script` exécutent le script généré sur des projets temporaires et ont besoin de bash.

## Licence

[MIT](LICENSE)
