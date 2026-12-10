from pathlib import Path
import re
import sys

parser_path = Path("app/trials/eligibility_parser.py")
if not parser_path.is_file():
    raise SystemExit("ERROR: app/trials/eligibility_parser.py not found. Run from repository root.")

source = parser_path.read_text(encoding="utf-8")

if '"8.1.7"' in source:
    raise SystemExit("Parser already reports version 8.1.7; no changes applied.")

def replace_once(old: str, new: str, description: str) -> None:
    global source
    count = source.count(old)
    if count != 1:
        raise SystemExit(
            f"ERROR: expected exactly one match for {description}, found {count}. "
            "No file has been written."
        )
    source = source.replace(old, new, 1)

replace_once(
    'def _atom_id(section: str, index: int) -> str:\n'
    '    return f"{section[:3].upper()}-{index:03d}"\n',
    'def _atom_id(section: str, index: int) -> str:\n'
    '    return f"{section[:3].upper()}-{index:03d}"\n\n'
    '_EMPTY_CRITERIA_MARKER = re.compile(\n'
    '    r"^(?:none|n/?a|not applicable|not specified|not provided|nil|"\n'
    '    r"no (?:additional )?(?:inclusion |exclusion )?criteria"\n'
    '    r"(?: are specified)?)\\.?$",\n'
    '    re.I,\n'
    ')\n\n\n'
    'def _is_empty_criteria_marker(value: str) -> bool:\n'
    '    """Identify explicit section placeholders that do not describe a criterion."""\n'
    '    return bool(_EMPTY_CRITERIA_MARKER.fullmatch(value.strip()))\n',
    "empty-section marker helper",
)

replace_once(
    'r"|\\b(\\d{1,3})\\s+years?\\s+of age or older\\b",',
    'r"|\\b(\\d{1,3})\\s+years?\\s+of age or older\\b"\n'
    '                r"|\\b(?:adults?|participants?)\\s+aged\\s+(\\d{1,3})\\s+years?\\s+or\\s+older\\b",',
    "adult age natural-language pattern",
)

replace_once(
    '        target = inclusion if active_section == "inclusion" else exclusion\n',
    '        target = inclusion if active_section == "inclusion" else exclusion\n\n'
    '        # Explicit empty-section labels are metadata, not eligibility criteria.\n'
    '        if _is_empty_criteria_marker(line):\n'
    '            continue\n',
    "empty-section marker handling",
)

replace_once(
    '    if not inclusion and not exclusion:\n',
    '    if not inclusion and not exclusion and active_section is None:\n',
    "empty recognized sections fallback",
)

version_count = source.count('"8.1.6"')
if version_count < 2:
    raise SystemExit(
        f"ERROR: expected at least two parser version declarations for 8.1.6, found {version_count}. "
        "No file has been written."
    )
source = source.replace('"8.1.6"', '"8.1.7"')

compile(source, str(parser_path), "exec")
parser_path.write_text(source, encoding="utf-8")

# Update old regression assertions that pin the previous parser version.
tests_dir = Path("tests")
updated = []
if tests_dir.exists():
    for test_file in tests_dir.rglob("*.py"):
        content = test_file.read_text(encoding="utf-8")
        if '"8.1.6"' in content or "'8.1.6'" in content:
            content = content.replace('"8.1.6"', '"8.1.7"').replace("'8.1.6'", "'8.1.7'")
            test_file.write_text(content, encoding="utf-8")
            updated.append(str(test_file))

print("Phase 8.1.7 parser changes applied.")
print(f"Updated legacy parser-version assertions in {len(updated)} test file(s).")
print("Next: run pytest, then compileall. Do not rebuild Docker until all tests pass.")
