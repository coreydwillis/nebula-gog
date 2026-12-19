"""Check declared user-facing features across native platform implementations."""
import argparse
import json
import os
from pathlib import Path
import sys

PLATFORMS = ("linux", "macos", "windows")


def check(root, manifest):
    errors = []
    results = []
    cache = {}
    features = manifest.get("features", {})
    if not features:
        return ["No features declared"], []
    for feature, spec in features.items():
        if not isinstance(spec, dict):
            errors.append(f"{feature}: invalid feature definition")
            continue
        for platform in PLATFORMS:
            evidence = spec.get(platform)
            if not evidence:
                errors.append(f"{feature}: missing {platform} evidence")
                continue
            for entry in evidence:
                if (not isinstance(entry, list) or len(entry) != 2
                        or not all(isinstance(v, str) and v.strip() for v in entry)):
                    errors.append(f"{feature} ({platform}): invalid evidence {entry!r}")
                    continue
                filename, token = entry
                path = root / filename
                if not path.resolve().is_relative_to(root.resolve()):
                    errors.append(f"{feature} ({platform}): path outside repository")
                    continue
                if filename not in cache:
                    try:
                        cache[filename] = path.read_text(encoding="utf-8")
                    except (OSError, UnicodeError):
                        cache[filename] = ""
                source = cache[filename]
                pos = source.casefold().find(token.casefold())
                if pos < 0:
                    errors.append(f"{feature} ({platform}): {filename} missing {token!r}")
                else:
                    line = source.count("\n", 0, pos) + 1
                    results.append((feature, platform, f"{filename}:{line}"))
    return errors, results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", default="parity/features.json")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    manifest = json.loads((root / args.manifest).read_text(encoding="utf-8"))
    errors, results = check(root, manifest)
    for error in errors:
        print("FAIL", error)
    print(f"{len(results)} evidence checks passed; {len(errors)} failed")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as out:
            out.write("## Platform feature coverage\n\n")
            out.write("| Feature | Platform | Source |\n|---|---|---|\n")
            for feature, platform, location in results:
                out.write(f"| {feature} | {platform} | `{location}` |\n")
            if errors:
                out.write("\n" + "\n".join(f"- {e}" for e in errors) + "\n")
    return bool(errors)


if __name__ == "__main__":
    sys.exit(main())
