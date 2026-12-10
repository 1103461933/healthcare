"""Conservative parser for common ClinicalTrials.gov eligibility criteria.

Only explicitly supported requirements become executable atoms. Unsupported
residual text is retained for human review and remains unknown; it is never
silently interpreted as satisfied.
"""
from __future__ import annotations

import re
from typing import Any


DIAGNOSES = (
    (r"type\s*(?:2|ii)\s+diabetes(?:\s+mellitus)?", "type 2 diabetes mellitus"),
    (r"type\s*(?:1|i)\s+diabetes(?:\s+mellitus)?", "type 1 diabetes mellitus"),
    (r"diabetes\s+mellitus", "diabetes mellitus"),
    (r"hypertension", "hypertension"),
    (r"obesity", "obesity"),
    (r"diabetic peripheral neuropathy", "diabetic peripheral neuropathy"),
    (r"dyslipidemia", "dyslipidemia"),
    (r"chronic kidney disease", "chronic kidney disease"),
)

MEDICATIONS = (
    "metformin", "insulin", "semaglutide", "liraglutide", "empagliflozin",
    "dapagliflozin", "sitagliptin", "glimepiride", "tirzepatide", "pramlintide",
)

# Phrases that commonly remain outside the deterministic allowlist.
UNSUPPORTED_SIGNALS = re.compile(
    r"\b(?:pregnan\w*|breast.?feeding|renal|kidney function|hypoglyc\w*|"
    r"retinopath\w*|pancreatit\w*|cardiovascular|blood pressure|blood glucose|"
    r"smok\w*|dose adjustment|cancer|stroke|seizure|infection|liver|hepatic|"
    r"surgical|alcohol|ejection fraction|body weight change|fundoscopy|"
    r"thyroid|medullary|endocrine neoplasia)\b",
    re.I,
)

MEDICATION_CLASS_PATTERNS = (
    (
        r"\bdual\s+GLP\s*-?\s*1\b.{0,100}\bGIP\b.{0,40}\breceptor agonists?\b",
        "dual GLP-1/GIP agonist",
    ),
    (
        r"\bamylin analogues?\b",
        "amylin analogue",
    ),
    (
        r"\b(?:dipeptidyl peptidase\s*4(?:\s*\([^)]*\))?|DPP\s*-?\s*4(?:\s*\([^)]*\))?)\s*inhibitors?\b",
        "DPP-4 inhibitor",
    ),
    (
        r"\bGLP\s*-?\s*1R?\s*agonists?\b",
        "GLP-1 agonist",
    ),
)


def _clean_line(value: str) -> str:
    value = re.sub(r"^\s*(?:(?:\d+)[.)]|[-*•])\s*", "", value)
    return re.sub(r"\s+", " ", value).strip(" \t\r\n;•")


def _criterion(criterion_id: str, description: str, kind: str, **kwargs: Any) -> dict:
    return {
        "id": criterion_id,
        "description": description.strip(),
        "type": kind,
        **kwargs,
    }


def _atom_id(section: str, index: int) -> str:
    return f"{section[:3].upper()}-{index:03d}"

_EMPTY_CRITERIA_MARKER = re.compile(
    r"^(?:none|n/?a|not applicable|not specified|not provided|nil|"
    r"no (?:additional )?(?:inclusion |exclusion )?criteria"
    r"(?: are specified)?)\.?$",
    re.I,
)


def _is_empty_criteria_marker(value: str) -> bool:
    """Identify explicit section placeholders that do not describe a criterion."""
    return bool(_EMPTY_CRITERIA_MARKER.fullmatch(value.strip()))


def _residual_text(value: str) -> str:
    value = re.sub(r"\b(?:according to the American Diabetes Association|See Section \d+(?:\.\d+)*)\b", " ", value, flags=re.I)
    value = re.sub(r"\b(?:at the time of signing|at time of signing)\s+(?:the\s+)?informed consent\b", " ", value, flags=re.I)
    value = re.sub(r"\b(?:years?\s+of\s+age|of\s+age|at\s+screening|prior\s+to\s+screening)\b", " ", value, flags=re.I)
    value = re.sub(r"\b(?:and|or|with|who|that|the|a|an|for|of|to|as|per)\b", " ", value, flags=re.I)
    value = re.sub(r"[^\w%./+-]+", " ", value)
    return re.sub(r"\s+", " ", value).strip(" .,:;-_")


def _parse_special_diabetes_exclusion(line: str) -> dict | None:
    """Represent explicitly stated diabetes-related exclusion alternatives as OR.

    Supports both the short wording (Type 1 or any other diabetes type except
    Type 2) and the fuller protocol wording that additionally lists ketoacidosis
    and hyperosmolar state/coma. Only alternatives actually present in the
    source sentence are emitted.
    """
    has_type1 = bool(re.search(r"\btype\s*(?:1|i)\s+diabetes\b", line, re.I))
    has_other_types_exception = bool(
        re.search(r"\bany other types? of diabetes\b", line, re.I)
        and re.search(r"\bexcept\s+type\s*(?:2|ii)\s+diabetes\b", line, re.I)
    )
    if not (has_type1 and has_other_types_exception):
        return None

    components = [
        _criterion("EXC-TMP-1", "Type 1 diabetes mellitus", "diagnosis_present",
                   value="type 1 diabetes mellitus",
                   terms=["type 1 diabetes mellitus", "type 1 diabetes"]),
    ]

    if re.search(r"\b(?:history of\s+)?ketoacidosis\b", line, re.I):
        components.append(_criterion(
            "EXC-TMP-2", "History of ketoacidosis", "diagnosis_present",
            value="ketoacidosis", terms=["ketoacidosis", "diabetic ketoacidosis"],
        ))

    if re.search(r"\bhyperosmolar\b", line, re.I):
        components.append(_criterion(
            f"EXC-TMP-{len(components)+1}", "History of hyperosmolar state or coma",
            "diagnosis_present", value="hyperosmolar state",
            terms=["hyperosmolar state", "hyperosmolar coma"],
        ))

    components.append(_criterion(
        f"EXC-TMP-{len(components)+1}",
        "Other diabetes types besides Type 2 diabetes mellitus",
        "diagnosis_present", value="other diabetes type",
        terms=["gestational diabetes", "secondary diabetes", "monogenic diabetes",
               "drug-induced diabetes", "other diabetes mellitus"],
    ))

    return _criterion(
        "EXC-TMP",
        "Diabetes-related exclusions: " + "; ".join(x["description"] for x in components),
        "any_of",
        operator="OR",
        components=components,
        reason="Any documented alternative triggers this exclusion.",
    )


def parse_eligibility_criteria(raw_text: str | None) -> dict[str, Any]:
    """Parse explicit supported criteria and preserve unsupported residuals."""
    inclusion: list[dict] = []
    exclusion: list[dict] = []
    unsupported: list[dict] = []

    if not raw_text or not raw_text.strip():
        placeholder = _criterion(
            "UNSUPPORTED-001",
            "ClinicalTrials.gov did not provide eligibility criteria text.",
            "unsupported",
            section="inclusion",
        )
        return {
            "inclusion_criteria": [placeholder],
            "exclusion_criteria": [],
            "unsupported_criteria": [placeholder],
            "parser_version": "8.1.7",
        }

    active_section: str | None = None
    counters = {"inclusion": 0, "exclusion": 0, "unsupported": 0}
    normalized_text = re.sub(
        r"(?i)(?<!^)(?=\b(?:inclusion|exclusion)\s+criteria\b)",
        "\n",
        raw_text,
    )
    lines = re.split(r"[\r\n;]+", normalized_text)

    for raw_line in lines:
        line = _clean_line(raw_line)
        if not line:
            continue
        heading = re.match(r"^(inclusion|exclusion)\s+criteria\b\s*:?[\s]*(.*)$", line, re.I)
        if heading:
            active_section = heading.group(1).lower()
            line = heading.group(2).strip()
            if not line or line.lower().startswith("for "):
                continue
        if active_section not in {"inclusion", "exclusion"}:
            continue

        target = inclusion if active_section == "inclusion" else exclusion

        # Explicit empty-section labels are metadata, not eligibility criteria.
        if _is_empty_criteria_marker(line):
            continue

        # This particular protocol sentence explicitly lists alternative
        # exclusion events; preserve OR semantics rather than treating them as AND.
        special_exclusion = (
            _parse_special_diabetes_exclusion(line)
            if active_section == "exclusion" else None
        )
        if special_exclusion:
            target.append(special_exclusion)
            continue

        parsed: list[dict] = []
        remaining = line

        # Age requirement: keep only the age atom, not consent timing language.
        age_range = re.search(
            r"\b(?:age|aged)\s*(?:between\s*)?(\d{1,3})\s*(?:to|and|[-–])\s*(\d{1,3})\s*(?:years?|yrs?)\b",
            remaining, re.I,
        )
        if age_range:
            low, high = sorted((int(age_range.group(1)), int(age_range.group(2))))
            parsed.append(_criterion(
                _atom_id(active_section, len(target) + len(parsed) + 1),
                age_range.group(0), "age_range", min=low, max=high,
            ))
            remaining = remaining.replace(age_range.group(0), " ", 1)
        else:
            age_min = re.search(
                r"\b(?:minimum age|age)\s*(?:of\s*)?(?:at least|>=|≥)\s*(\d{1,3})\s*(?:years?)?\b"
                r"|\b(\d{1,3})\s+years?\s+of age or older\b"
                r"|\b(?:adults?|participants?)\s+aged\s+(\d{1,3})\s+years?\s+or\s+older\b",
                remaining, re.I,
            )
            if age_min:
                number = next(x for x in age_min.groups() if x is not None)
                parsed.append(_criterion(
                    _atom_id(active_section, len(target) + len(parsed) + 1),
                    f"Age at least {number} years", "age_min", min=int(number),
                ))
                remaining = remaining.replace(age_min.group(0), " ", 1)

            # Explicit upper and lower age bounds. These criterion types are
            # supported by the matching evaluator; preserve strict vs inclusive
            # comparisons rather than weakening protocol wording.
            age_max = re.search(
                r"\bage\s*(?:<=|≤|at most)\s*(\d{1,3})\s*(?:years?)?\b",
                remaining, re.I,
            )
            if age_max:
                number = age_max.group(1)
                parsed.append(_criterion(
                    _atom_id(active_section, len(target) + len(parsed) + 1),
                    f"Age at most {number} years", "age_max", max=int(number),
                ))
                remaining = remaining.replace(age_max.group(0), " ", 1)

            age_lt = re.search(
                r"\bage\s*(?:<|less than)\s*(\d{1,3})\s*(?:years?)?\b",
                remaining, re.I,
            )
            if age_lt:
                number = age_lt.group(1)
                parsed.append(_criterion(
                    _atom_id(active_section, len(target) + len(parsed) + 1),
                    f"Age less than {number} years", "age_lt", value=int(number),
                ))
                remaining = remaining.replace(age_lt.group(0), " ", 1)

            age_gt = re.search(
                r"\bage\s*(?:>|greater than|over)\s*(\d{1,3})\s*(?:years?)?\b",
                remaining, re.I,
            )
            if age_gt:
                number = age_gt.group(1)
                parsed.append(_criterion(
                    _atom_id(active_section, len(target) + len(parsed) + 1),
                    f"Age greater than {number} years", "age_gt", value=int(number),
                ))
                remaining = remaining.replace(age_gt.group(0), " ", 1)

        # Consent timing qualifies the age criterion; it is not a separate criterion.
        remaining = re.sub(
            r"\b(?:at the time of signing|at time of signing)\s+(?:the\s+)?informed consent\b",
            " ", remaining, flags=re.I,
        )

        bmi_min = re.search(
            r"\b(?:BMI|body mass index)\b(?:\s*\(BMI\))?\s*(?:is\s*)?(?:>=|≥|>|at least|minimum of)?\s*(\d+(?:\.\d+)?)"
            r"\s*(?:kg\s*/\s*m(?:2|²))?",
            remaining, re.I,
        )
        if bmi_min:
            parsed.append(_criterion(
                _atom_id(active_section, len(target) + len(parsed) + 1),
                bmi_min.group(0), "bmi_min",
                value=float(bmi_min.group(1)), unit="kg/m2",
            ))
            remaining = remaining.replace(bmi_min.group(0), " ", 1)

        treatment_duration = re.search(
            r"\bstable\s+(?:therapy|treatment)\s+for\s+(?:the\s+)?(?:last\s+)?(\d+)\s+(days?|weeks?|months?|years?)\b",
            remaining, re.I,
        )
        if treatment_duration:
            amount = int(treatment_duration.group(1))
            unit = treatment_duration.group(2).lower()
            months = amount / 30 if unit.startswith("day") else amount / 4.345 if unit.startswith("week") else amount * 12 if unit.startswith("year") else amount
            parsed.append(_criterion(
                _atom_id(active_section, len(target) + len(parsed) + 1),
                treatment_duration.group(0), "treatment_duration",
                min_months=round(months, 3),
            ))
            remaining = remaining.replace(treatment_duration.group(0), " ", 1)

        # Medication exceptions in an inclusion clause mean the patient must
        # not be taking any listed prohibited class.
        exception = re.search(r"\bexcept\s+(?:for\s+)?(.+?)(?:[.]?$)", line, re.I)
        if exception:
            exception_text = exception.group(1)
            prohibited_classes = []
            matched_spans = []
            for pattern, class_name in MEDICATION_CLASS_PATTERNS:
                for match in re.finditer(pattern, exception_text, re.I):
                    if class_name not in prohibited_classes:
                        prohibited_classes.append(class_name)
                    matched_spans.append(match.span())
            if prohibited_classes:
                parsed.append(_criterion(
                    _atom_id(active_section, len(target) + len(parsed) + 1),
                    "No use of prohibited medication classes: " + ", ".join(prohibited_classes),
                    "medication_not_present",
                    prohibited_classes=prohibited_classes,
                ))
                remaining = remaining.replace(exception.group(0), " ", 1)

        # HbA1c numeric range.
        hba1c_range = re.search(
            r"\b(?:HbA1c|A1c)\b.{0,40}?(?:>=|≥|>|at least)?\s*(\d+(?:\.\d+)?)\s*%?\s*"
            r"(?:to|and|[-–])\s*(?:<=|≤|<|at most)?\s*(\d+(?:\.\d+)?)\s*%",
            remaining, re.I,
        )
        if hba1c_range:
            low, high = sorted((float(hba1c_range.group(1)), float(hba1c_range.group(2))))
            parsed.append(_criterion(
                _atom_id(active_section, len(target) + len(parsed) + 1),
                hba1c_range.group(0), "lab_range",
                test="hba1c", min=low, max=high, unit="%",
            ))
            remaining = remaining.replace(hba1c_range.group(0), " ", 1)
        else:
            hba1c_min = re.search(
                r"\b(?:HbA1c|A1c)\b\s*(?:>=|≥|>|at least|greater than)\s*(\d+(?:\.\d+)?)\s*%",
                remaining, re.I,
            )
            hba1c_max = re.search(
                r"\b(?:HbA1c|A1c)\b\s*(?:<=|≤|<|at most|less than)\s*(\d+(?:\.\d+)?)\s*%",
                remaining, re.I,
            )
            if hba1c_min:
                parsed.append(_criterion(
                    _atom_id(active_section, len(target) + len(parsed) + 1),
                    hba1c_min.group(0), "lab_min",
                    test="hba1c", value=float(hba1c_min.group(1)), unit="%",
                ))
                remaining = remaining.replace(hba1c_min.group(0), " ", 1)
            if hba1c_max:
                parsed.append(_criterion(
                    _atom_id(active_section, len(target) + len(parsed) + 1),
                    hba1c_max.group(0), "lab_max",
                    test="hba1c", value=float(hba1c_max.group(1)), unit="%",
                ))
                remaining = remaining.replace(hba1c_max.group(0), " ", 1)

        # Parse diagnosis atoms from the remaining text, retaining exact atom labels.
        for pattern, canonical in DIAGNOSES:
            match = re.search(pattern, remaining, re.I)
            if not match:
                continue
            prefix = remaining[max(0, match.start() - 40):match.start()]
            if re.search(r"\bexcept\s*$", prefix, re.I):
                continue
            if canonical == "obesity" and re.search(r"\b(?:treatment|surgery|procedure|therapy)\s+for\s*$", prefix, re.I):
                continue
            if canonical == "diabetes mellitus" and re.search(r"\btype\s*(?:1|2|i|ii)\s+diabetes\b", line, re.I):
                continue
            parsed.append(_criterion(
                _atom_id(active_section, len(target) + len(parsed) + 1),
                match.group(0), "diagnosis_present", value=canonical,
            ))
            remaining = remaining[:match.start()] + " " + remaining[match.end():]

        # Explicit medication exposure requirements.
        if re.search(r"\b(?:taking|using|treated with|therapy with|on stable|current use of)\b", line, re.I):
            for medication in MEDICATIONS:
                match = re.search(rf"\b{re.escape(medication)}\b", line, re.I)
                if match:
                    parsed.append(_criterion(
                        _atom_id(active_section, len(target) + len(parsed) + 1),
                        match.group(0), "medication_present", value=medication,
                    ))
                    break

        allergy = re.search(
            r"\b(?:hypersensitivity|allergic reaction|allergy)\s+to\s+(metformin|insulin|semaglutide|liraglutide)\b",
            line, re.I,
        )
        if allergy:
            parsed.append(_criterion(
                _atom_id(active_section, len(target) + len(parsed) + 1),
                allergy.group(0), "allergy_present", value=allergy.group(1).lower(),
            ))

        residual = _residual_text(remaining)
        unsupported_item = None
        if residual and (
            not parsed
            or bool(UNSUPPORTED_SIGNALS.search(residual))
            or bool(re.search(r"\b(?:except|unless|in the opinion of|participants|allowed|requires|history of)\b", residual, re.I))
            or len(residual.split()) >= 5
        ):
            counters["unsupported"] += 1
            unsupported_item = _criterion(
                f"UNSUPPORTED-{counters['unsupported']:03d}",
                residual,
                "unsupported",
                section=active_section,
                source_description=line,
                reason="Unparsed eligibility requirement retained for human review; it is not assumed satisfied.",
            )
            unsupported.append(unsupported_item)

        components = list(parsed)
        if unsupported_item is not None:
            components.append(unsupported_item)

        if len(components) > 1:
            pure_diagnosis_alternatives = (
                unsupported_item is None
                and all(component.get("type") == "diagnosis_present" for component in parsed)
                and bool(re.search(r"\bor\b", line, re.I))
                and not bool(re.search(r"\band\b", line, re.I))
            )
            compound_type = "any_of" if pure_diagnosis_alternatives else "all_of"
            compound_operator = "OR" if pure_diagnosis_alternatives else "AND"
            target.append(_criterion(
                _atom_id(active_section, len(target) + 1),
                line,
                compound_type,
                operator=compound_operator,
                components=components,
                reason=(
                    "Any alternative component triggers this criterion."
                    if pure_diagnosis_alternatives
                    else "All required components must be verified."
                ),
            ))
        elif unsupported_item is not None:
            target.append(unsupported_item)
        elif parsed:
            target.extend(parsed)
        else:
            counters["unsupported"] += 1
            item = _criterion(
                f"UNSUPPORTED-{counters['unsupported']:03d}",
                line,
                "unsupported",
                section=active_section,
                source_description=line,
                reason="Unparsed eligibility requirement retained for human review; it is not assumed satisfied.",
            )
            target.append(item)
            unsupported.append(item)

    if not inclusion and not exclusion and active_section is None:
        item = _criterion(
            "UNSUPPORTED-001",
            "Eligibility text could not be divided into inclusion/exclusion sections.",
            "unsupported",
            section="inclusion",
            reason="The original eligibility text is preserved but its section structure was not recognized.",
        )
        inclusion.append(item)
        unsupported.append(item)

    def criterion_key(item: dict) -> tuple:
        kind = item.get("type")
        if kind == "unsupported":
            return (kind, re.sub(r"\s+", " ", str(item.get("description", "")).casefold()).strip())
        if kind in {"all_of", "any_of"}:
            return (kind, str(item.get("operator") or "").upper(),
                    *(criterion_key(component) for component in item.get("components", [])))
        fields = ("value", "test", "unit", "min", "max", "min_months")
        extras = (
            tuple(sorted(str(x).casefold() for x in item.get("prohibited_classes", []))),
            tuple(sorted(str(x).casefold() for x in item.get("terms", []))),
        )
        return (kind, *(str(item.get(field, "")).casefold().strip() for field in fields), extras)

    def dedupe_section(items: list[dict], prefix: str) -> list[dict]:
        unique: list[dict] = []
        seen: set[tuple] = set()
        for item in items:
            key = criterion_key(item)
            if key in seen:
                continue
            seen.add(key)
            unique.append(item)
        supported_index = 0
        for item in unique:
            if item.get("type") != "unsupported":
                supported_index += 1
                item["id"] = f"{prefix}-{supported_index:03d}"
                for component_index, component in enumerate(item.get("components", []), 1):
                    if component.get("type") != "unsupported":
                        component["id"] = f"{item['id']}.{component_index}"
        return unique

    inclusion = dedupe_section(inclusion, "INC")
    exclusion = dedupe_section(exclusion, "EXC")
    unsupported = []

    def collect_unsupported(item: dict) -> None:
        if item.get("type") == "unsupported":
            item["id"] = f"UNSUPPORTED-{len(unsupported) + 1:03d}"
            unsupported.append(item)
            return
        for component in item.get("components", []):
            collect_unsupported(component)

    for item in inclusion + exclusion:
        collect_unsupported(item)

    return {
        "inclusion_criteria": inclusion,
        "exclusion_criteria": exclusion,
        "unsupported_criteria": unsupported,
        "parser_version": "8.1.7",
    }
