"""Generate native constants from the shared UI catalog. Use --check in CI."""
import argparse
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "nebula_app/core/ui_catalog.json"


# IDs correspond to native renderer branches. Extend these when adding a renderer.
DETAIL_RENDERERS = frozenset({
    "hero", "compatibility", "about", "enhancements", "dlc", "achievements",
    "stats", "reviews", "cloud", "installation", "builds", "tags", "personal", "downloads",
})
PREFERENCE_RENDERERS = {
    "accounts": {"linux", "macos", "windows"},
    "appearance": {"linux", "macos", "windows"},
    "folders": {"linux"},
    "downloads": {"linux", "macos", "windows"},
    "galaxy": {"linux", "macos", "windows"},
    "compatibility": {"linux", "macos"},
    "dosbox": {"linux", "macos", "windows"},
    "backup": {"linux", "macos", "windows"},
    "updates": {"macos", "windows"},
    "reset": {"linux", "macos", "windows"},
}
METRIC_NAMES = frozenset({"contentWidth", "pagePadding", "sectionSpacing",
                          "heroHeight", "mediaWidth", "mediaHeight"})


def validate_renderer_ids(catalog):
    """Reject catalog entries that would produce empty or missing native controls."""
    sections = catalog["gameDetail"]["sections"]
    if len(sections) != len(set(sections)) or set(sections) != DETAIL_RENDERERS:
        raise ValueError("Game detail sections must match supported native renderers")
    preferences = catalog["preferenceSections"]
    ids = [item["id"] for item in preferences]
    if len(ids) != len(set(ids)) or set(ids) != set(PREFERENCE_RENDERERS):
        raise ValueError("Preference sections must match supported native renderers")
    for item in preferences:
        if set(item["platforms"]) != PREFERENCE_RENDERERS[item["id"]]:
            raise ValueError(f"Unsupported platforms for preference section: {item['id']}")
    if set(catalog["gameDetail"]["metrics"]) != METRIC_NAMES:
        raise ValueError("Game detail metrics must match supported native metrics")


def render():
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    fixture = json.loads((ROOT / "parity/fixtures/game-detail.json").read_text(encoding="utf-8"))
    if fixture["schema_version"] != 1 or not all(key in fixture for key in ("game", "details", "dlcs")):
        raise ValueError("Invalid game detail preview fixture")
    fixture_literal = json.dumps(json.dumps(fixture, ensure_ascii=True, separators=(",", ":")))
    if catalog["schemaVersion"] != 1:
        raise ValueError("Unsupported UI catalog version")
    validate_renderer_ids(catalog)
    hero_actions = catalog["heroActions"]
    expected_hero = {"play": ("installed", True), "folder": ("installedFolder", False), "install": ("installable", True)}
    if len(hero_actions) != len(expected_hero) or {a["id"]: (a["when"], a["primary"]) for a in hero_actions} != expected_hero:
        raise ValueError("Invalid hero actions")
    if not all(re.fullmatch(r"[A-Za-z ]+", a["label"]) for a in hero_actions):
        raise ValueError("Invalid hero action labels")
    cloud_actions = catalog["cloudActions"]
    if len(cloud_actions) != 3 or {a["id"] for a in cloud_actions} != {"sync", "download", "upload"}:
        raise ValueError("Invalid cloud action IDs")
    if not all(re.fullmatch(r"[A-Za-z ]+", a["label"]) and type(a["primary"]) is bool for a in cloud_actions):
        raise ValueError("Invalid cloud action metadata")
    if [a["id"] for a in cloud_actions if a["primary"]] != ["sync"]:
        raise ValueError("Invalid primary cloud action")
    preferences = catalog["preferenceSections"]
    preference_ids = [item["id"] for item in preferences]
    if len(preference_ids) != len(set(preference_ids)) or not preference_ids or not all(re.fullmatch(r"[a-z]+", v) for v in preference_ids):
        raise ValueError("Invalid preference section IDs")
    if not all(re.fullmatch(r"[A-Za-z &-]+", item["label"]) for item in preferences):
        raise ValueError("Invalid preference section labels")
    for item in preferences:
        platforms = item.get("platforms", [])
        if not platforms or len(set(platforms)) != len(platforms) or not set(platforms) <= {"linux", "macos", "windows"}:
            raise ValueError("Invalid preference platforms")
    themes = catalog["themeOptions"]
    theme_ids = [item["id"] for item in themes]
    if set(theme_ids) != {"system", "light", "dark"} or len(theme_ids) != 3:
        raise ValueError("Invalid theme IDs")
    if not all(re.fullmatch(r"[A-Za-z ]+", item["label"]) for item in themes):
        raise ValueError("Invalid theme labels")
    views = catalog["libraryViews"]
    navigation = catalog["libraryNavigation"]
    nav_ids = [item["id"] for item in navigation]
    if not nav_ids or len(nav_ids) != len(set(nav_ids)) or not all(re.fullmatch(r"[a-z]+", v) for v in nav_ids):
        raise ValueError("Invalid library navigation IDs")
    if not all(re.fullmatch(r"[A-Za-z0-9 ]+", item["label"]) for item in navigation):
        raise ValueError("Invalid library navigation labels")
    ids = [v["id"] for v in views]
    if not ids or len(ids) != len(set(ids)) or not all(re.fullmatch(r"[a-z]+", v) for v in ids):
        raise ValueError("Invalid library view IDs")
    if not all(re.fullmatch(r"[A-Za-z ]+", v["label"]) for v in views):
        raise ValueError("Invalid library view labels")
    detail = catalog["gameDetail"]
    sections, metrics = detail["sections"], detail["metrics"]
    inline = detail["inlineSections"]
    if len(inline) != len(set(inline)) or not set(inline).issubset(sections):
        raise ValueError("Invalid inline section IDs")
    if len(sections) != len(set(sections)) or not all(re.fullmatch(r"[a-z]+", s) for s in sections):
        raise ValueError("Invalid or duplicate section IDs")
    if not all(re.fullmatch(r"[a-zA-Z]+", k) and type(v) is int and v > 0 for k, v in metrics.items()):
        raise ValueError("Invalid UI metrics")
    names = ", ".join(json.dumps(s) for s in sections)
    cs = "// Generated by scripts/generate_ui_catalog.py. Do not edit.\nnamespace Nebula;\n\ninternal static class UiCatalog\n{\n"
    cs += f"    internal const string DetailPreviewJson = {fixture_literal};\n"
    cs += f"    internal static readonly string[] GameDetailSections = [{names}];\n"
    view_pairs = ", ".join(f'({json.dumps(v["id"])}, {json.dumps(v["label"])})' for v in views)
    cs += f"    internal static readonly (string Id, string Label)[] LibraryViews = [{view_pairs}];\n"
    nav_pairs = ", ".join(f'({json.dumps(v["id"])}, {json.dumps(v["label"])})' for v in navigation)
    cs += f"    internal static readonly (string Id, string Label)[] LibraryNavigation = [{nav_pairs}];\n"
    preference_pairs = ", ".join(f'({json.dumps(v["id"])}, {json.dumps(v["label"])})' for v in preferences if "windows" in v["platforms"])
    cs += f"    internal static readonly (string Id, string Label)[] PreferenceSections = [{preference_pairs}];\n"
    hero_pairs = ", ".join(f'({json.dumps(a["id"])}, {json.dumps(a["label"])}, {json.dumps(a["when"])}, {str(a["primary"]).lower()})' for a in hero_actions)
    cs += f"    internal static readonly (string Id, string Label, string When, bool Primary)[] HeroActions = [{hero_pairs}];\n"
    cs += """    internal static bool HeroActionVisible(string when, bool installed, bool hasFolder, bool canInstall) => when switch
    {
        "installed" => installed,
        "installedFolder" => installed && hasFolder,
        "installable" => !installed && canInstall,
        _ => false,
    };
"""
    cloud_pairs = ", ".join(f'({json.dumps(a["id"])}, {json.dumps(a["label"])}, {str(a["primary"]).lower()})' for a in cloud_actions)
    cs += f"    internal static readonly (string Id, string Label, bool Primary)[] CloudActions = [{cloud_pairs}];\n"
    theme_pairs = ", ".join(f'({json.dumps(v["id"])}, {json.dumps(v["label"])})' for v in themes)
    cs += f"    internal static readonly (string Id, string Label)[] ThemeOptions = [{theme_pairs}];\n"
    cs += "".join(f"    internal const int {k[0].upper() + k[1:]} = {v};\n" for k, v in metrics.items()) + "}\n"
    swift = "// Generated by scripts/generate_ui_catalog.py. Do not edit.\nenum UiCatalog {\n"
    swift += f"    static let detailPreviewJSON = {fixture_literal}\n"
    swift += f"    static let gameDetailSections = [{names}]\n"
    swift_nav = ", ".join(f'NavigationItem(id: {json.dumps(v["id"])}, label: {json.dumps(v["label"])})' for v in navigation)
    swift += "    struct NavigationItem: Hashable { let id: String; let label: String }\n"
    swift += f"    static let libraryNavigation = [{swift_nav}]\n"
    swift_preferences = ", ".join(f'NavigationItem(id: {json.dumps(v["id"])}, label: {json.dumps(v["label"])})' for v in preferences if "macos" in v["platforms"])
    swift += f"    static let preferenceSections = [{swift_preferences}]\n"
    swift += "    static func preferenceTitle(_ id: String) -> String { preferenceSections.first { $0.id == id }?.label ?? id }\n"
    swift_hero = ", ".join(f'HeroAction(id: {json.dumps(a["id"])}, label: {json.dumps(a["label"])}, when: {json.dumps(a["when"])}, primary: {str(a["primary"]).lower()})' for a in hero_actions)
    swift += """    struct HeroAction: Hashable {
        let id: String; let label: String; let when: String; let primary: Bool
        func visible(installed: Bool, hasFolder: Bool, canInstall: Bool) -> Bool {
            switch when {
            case "installed": return installed
            case "installedFolder": return installed && hasFolder
            case "installable": return !installed && canInstall
            default: return false
            }
        }
    }
"""
    swift += f"    static let heroActions = [{swift_hero}]\n"
    swift_cloud = ", ".join(f'CloudAction(id: {json.dumps(a["id"])}, label: {json.dumps(a["label"])}, primary: {str(a["primary"]).lower()})' for a in cloud_actions)
    swift += "    struct CloudAction: Hashable { let id: String; let label: String; let primary: Bool }\n"
    swift += f"    static let cloudActions = [{swift_cloud}]\n"
    swift_themes = ", ".join(f'NavigationItem(id: {json.dumps(v["id"])}, label: {json.dumps(v["label"])})' for v in themes)
    swift += f"    static let themeOptions = [{swift_themes}]\n"
    swift += "".join(f"    static let {k} = {v}\n" for k, v in metrics.items()) + "}\n"
    swift += "\nenum ViewMode: String, CaseIterable {\n"
    swift += "".join(f'    case {v["id"]} = {json.dumps(v["label"])}\n' for v in views) + "}\n"
    return {ROOT / "platforms/windows/UiCatalog.g.cs": cs,
            ROOT / "platforms/macos/Sources/UiCatalog.generated.swift": swift}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for path, content in render().items():
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                raise SystemExit(f"Generated UI catalog is stale: {path}")
        else:
            path.write_text(content, encoding="utf-8", newline="\n")
