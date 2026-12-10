import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from app.services.clinical_retrieval import ClinicalDataRetriever


CATALOG_PATH = Path(__file__).resolve().parents[2] / "data" / "synthetic_clinical_trials.json"


def load_trial_catalog() -> list[dict[str, Any]]:
    with CATALOG_PATH.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _normalize(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").casefold()).strip()


def _normalize_unit(value: Any) -> str:
    unit = _normalize(value).replace(" ", "")
    if unit in {"percent", "percentage", "pct"}:
        return "%"
    if unit in {"mg/dl", "mgdl"}:
        return "mg/dL"
    if unit in {"mmol/l", "mmoll"}:
        return "mmol/L"
    return unit


def _resource_text(resource: dict) -> str:
    parts: list[str] = []
    for field in ("code", "medicationCodeableConcept", "medicationReference"):
        value = resource.get(field)
        if isinstance(value, dict):
            if value.get("text"):
                parts.append(str(value["text"]))
            for coding in value.get("coding", []):
                parts.extend(str(coding.get(k, "")) for k in ("display", "code"))
    for field in ("valueString",):
        if resource.get(field):
            parts.append(str(resource[field]))
    return _normalize(" ".join(parts))


def _unique_strings(values: list[str]) -> list[str]:
    unique: dict[str, str] = {}
    for value in values:
        normalized = _normalize(value)
        if normalized:
            unique.setdefault(normalized, value)
    return list(unique.values())


def _extract_rag_labs(rag_context: list[dict]) -> list[dict]:
    """Extract simple, explicit lab name/value/unit statements from retrieved notes.

    This intentionally supports a small allowlist of common lab labels for the POC.
    It does not infer units or transform values between measurement systems.
    """
    patterns = (
        ("hba1c", re.compile(r"\b(?:hba1c|a1c)\b.{0,100}?(?:result\s*[:=]?\s*)?(\d+(?:\.\d+)?)\s*(%|percent|percentage)\b", re.I)),
        ("ldl", re.compile(r"\b(?:ldl(?:\s+cholesterol)?)\b.{0,100}?(?:result\s*[:=]?\s*)?(\d+(?:\.\d+)?)\s*(mg\s*/\s*dL|mmol\s*/\s*L)\b", re.I)),
        ("bmi", re.compile(r"\b(?:BMI|body mass index)\b\s*(?:is|:|=)?\s*(\d+(?:\.\d+)?)\s*(kg\s*/\s*m(?:2|²))?", re.I)),
    )
    extracted: list[dict] = []
    seen: set[tuple[str, float, str, str]] = set()
    for document in rag_context:
        text = str(document.get("text") or "")
        for name, pattern in patterns:
            for match in pattern.finditer(text):
                value = float(match.group(1))
                unit = _normalize_unit(match.group(2) or "")
                document_id = str(document.get("document_id") or "")
                key = (name, value, unit, document_id or _normalize(text))
                if key in seen:
                    continue
                seen.add(key)
                extracted.append({
                    "name": name,
                    "value": value,
                    "unit": unit,
                    "source": "clinical_document_rag",
                    "document_id": document_id or None,
                    "title": document.get("title"),
                    "source_documents": document.get("source_documents") or ([{
                        "document_id": document_id or None,
                        "title": document.get("title"),
                        "source": document.get("source"),
                    }]),
                    "evidence_text": match.group(0).strip(),
                })
    return extracted


def _dedupe_labs(labs: list[dict]) -> list[dict]:
    unique: dict[tuple[str, float, str], dict] = {}
    for item in labs:
        key = (_normalize(item.get("name")), float(item.get("value")), _normalize_unit(item.get("unit")))
        if key not in unique or item.get("source") == "fhir":
            unique[key] = item
    return list(unique.values())


def _age_from_birth_date(birth_date: str | None) -> int | None:
    if not birth_date:
        return None
    try:
        born = date.fromisoformat(birth_date[:10])
        today = date.today()
        return today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    except (TypeError, ValueError):
        return None


def _collect_clinical_facts(records: list[dict], rag_context: list[dict] | None = None) -> dict:
    diagnoses: list[str] = []
    medications: list[str] = []
    allergies: list[str] = []
    labs: list[dict] = []
    for resource in records:
        kind = resource.get("resourceType")
        text = _resource_text(resource)
        if kind == "Condition" and text:
            diagnoses.append(text)
        elif kind == "MedicationStatement" and text:
            medications.append(text)
        elif kind == "AllergyIntolerance" and text:
            allergies.append(text)
        elif kind == "Observation":
            code = resource.get("code") or {}
            names = [code.get("text", "")]
            names.extend(x.get("display", "") for x in code.get("coding", []))
            quantity = resource.get("valueQuantity") or {}
            if any(names) and quantity.get("value") is not None:
                labs.append({
                    "name": _normalize(" ".join(names)),
                    "value": float(quantity["value"]),
                    "unit": _normalize_unit(quantity.get("unit") or quantity.get("code")),
                    "source": "fhir",
                    "resource_id": resource.get("id"),
                })

    context = rag_context or []
    labs.extend(_extract_rag_labs(context))
    return {
        "diagnoses": _unique_strings(diagnoses),
        "medications": _unique_strings(medications),
        "allergies": _unique_strings(allergies),
        "labs": _dedupe_labs(labs),
    }


def _explicit_negative_evidence(term: str, rag_context: list[dict], category: str) -> list[dict]:
    """Return only explicit negative statements; absence of a record is not negative evidence."""
    escaped = re.escape(term.strip())
    if not escaped:
        return []
    if category == "allergy":
        patterns = [
            re.compile(rf"\bno known (?:allergy|allergies|adverse reaction) to\s+{escaped}\b", re.I),
            re.compile(rf"\b(?:denies|no history of) (?:an? )?(?:allergy|allergic reaction|adverse reaction) to\s+{escaped}\b", re.I),
        ]
    else:
        patterns = [
            re.compile(rf"\bno (?:documented )?(?:history of )?{escaped}\b", re.I),
            re.compile(rf"\bdenies (?:a history of )?{escaped}\b", re.I),
            re.compile(rf"\bwithout (?:a )?(?:history of )?{escaped}\b", re.I),
        ]
        if category == "diagnosis" and term.casefold() == "type 1 diabetes mellitus":
            patterns.extend([
                re.compile(r"\bno (?:history of )?type\s*(?:1|i)\s+diabetes(?:\s+mellitus)?\b", re.I),
                re.compile(r"\bonly type\s*(?:2|ii)\s+diabetes(?:\s+mellitus)?\b", re.I),
            ])
        if category == "diagnosis" and term.casefold() == "other diabetes type":
            patterns.extend([
                re.compile(r"\bno other types? of diabetes\b", re.I),
                re.compile(r"\bonly type\s*(?:2|ii)\s+diabetes(?:\s+mellitus)?\b", re.I),
            ])
    evidence = []
    for document in rag_context:
        text = str(document.get("text") or "")
        for pattern in patterns:
            match = pattern.search(text)
            if match:
                evidence.append({
                    "document_id": document.get("document_id"),
                    "source": document.get("source"),
                    "text": match.group(0),
                })
                break
    return evidence


def _explicit_positive_evidence(term: str, rag_context: list[dict]) -> list[dict]:
    """Find an explicit positive mention in patient-scoped notes, excluding nearby negation."""
    escaped = re.escape(term.strip())
    if not escaped:
        return []
    evidence = []
    pattern = re.compile(rf"\b{escaped}\b", re.I)
    negation = re.compile(r"\b(?:no|denies|without|negative for|never had|not diagnosed with)\b", re.I)
    for document in rag_context:
        text = str(document.get("text") or "")
        for match in pattern.finditer(text):
            preceding = text[max(0, match.start() - 55):match.start()]
            if negation.search(preceding):
                continue
            evidence.append({
                "document_id": document.get("document_id"),
                "source": document.get("source"),
                "text": match.group(0),
            })
            break
    return evidence


def _evaluate_criterion(criterion: dict, facts: dict, age: int | None, rag_context: list[dict] | None = None) -> dict:
    kind = criterion.get("type")
    value = _normalize(criterion.get("value"))
    context = rag_context or []
    result = {"criterion_id": criterion.get("id"), "description": criterion.get("description", ""), "type": kind}

    if kind in {"all_of", "any_of"}:
        components = [
            _evaluate_criterion(component, facts, age, context)
            for component in criterion.get("components", [])
        ]
        statuses = [component.get("status", "unknown") for component in components]
        operator = str(criterion.get("operator") or ("OR" if kind == "any_of" else "AND")).upper()
        if operator == "OR":
            if any(status == "met" for status in statuses):
                status = "met"
            elif statuses and all(status == "not_met" for status in statuses):
                status = "not_met"
            else:
                status = "unknown"
        elif statuses and all(status == "met" for status in statuses):
            status = "met"
        elif any(status == "not_met" for status in statuses):
            status = "not_met"
        else:
            status = "unknown"
        unknown_components = [
            component.get("description", "")
            for component in components
            if component.get("status") == "unknown"
        ]
        result.update(
            status=status,
            components=components,
            evidence=[evidence for component in components for evidence in component.get("evidence", [])],
        )
        if operator == "OR" and status == "met":
            result["reason"] = "At least one alternative component was verified."
        elif operator == "OR" and status == "unknown":
            result["reason"] = "No alternative was confirmed; one or more components remain unknown."
        elif unknown_components:
            result["reason"] = "Unverified required components: " + "; ".join(unknown_components)
        elif status == "not_met":
            result["reason"] = "The compound criterion was not satisfied."
        else:
            result["reason"] = "All required components were verified."
    elif kind == "diagnosis_present":
        terms = [value] + [str(x).casefold() for x in criterion.get("terms", [])]
        evidence = [
            diagnosis for diagnosis in facts["diagnoses"]
            if any(term and term in diagnosis for term in terms)
        ]
        negative = []
        positive_context = []
        for term in terms:
            if term:
                negative.extend(_explicit_negative_evidence(term, context, "diagnosis"))
                positive_context.extend(_explicit_positive_evidence(term, context))
        if evidence:
            result.update(status="met", evidence=evidence)
        elif positive_context:
            result.update(status="met", evidence=positive_context)
        elif negative:
            result.update(status="not_met", evidence=negative)
        else:
            result.update(status="unknown", evidence=[], reason="No matching diagnosis or explicit positive/negative statement was found; absence from the record is not proof of absence.")
    elif kind == "diagnosis_absent":
        found = [x for x in facts["diagnoses"] if value in x]
        negative = _explicit_negative_evidence(value, context, "diagnosis")
        if found:
            result.update(status="not_met", evidence=found)
        elif negative:
            result.update(status="met", evidence=negative)
        else:
            result.update(status="unknown", evidence=[], reason="No explicit evidence confirming absence of this diagnosis was found.")
    elif kind == "medication_present":
        evidence = [x for x in facts["medications"] if value in x]
        result.update(status="met" if evidence else "unknown", evidence=evidence)
        if not evidence:
            result["reason"] = "No matching medication was found in the available record."
    elif kind == "allergy_present":
        evidence = [x for x in facts["allergies"] if value in x]
        negative = _explicit_negative_evidence(value, context, "allergy")
        if evidence:
            result.update(status="met", evidence=evidence)
        elif negative:
            result.update(status="not_met", evidence=negative)
        else:
            result.update(status="unknown", evidence=[], reason="No matching allergy or explicit negative allergy statement was found.")
    elif kind == "allergy_absent":
        found = [x for x in facts["allergies"] if value in x]
        negative = _explicit_negative_evidence(value, context, "allergy")
        if found:
            result.update(status="not_met", evidence=found)
        elif negative:
            result.update(status="met", evidence=negative)
        else:
            result.update(status="unknown", evidence=[], reason="No explicit negative allergy statement was found.")
    elif kind == "bmi_min":
        matching = [x for x in facts["labs"] if x["name"] == "bmi" or "body mass index" in x["name"]]
        compatible = [x for x in matching if _normalize_unit(x.get("unit")) in {"kg/m2", "kg/m²"}]
        if not compatible:
            result.update(status="unknown", evidence=[], reason="No explicit patient BMI evidence was found.")
        else:
            observed = compatible[0]
            met = float(observed["value"]) >= float(criterion["value"])
            result.update(status="met" if met else "not_met", evidence=[observed])
    elif kind == "treatment_duration":
        required = float(criterion.get("min_months") or 0)
        duration_pattern = re.compile(
            r"\b(?:stable\s+(?:therapy|treatment)|(?:therapy|treatment)\s+has\s+been\s+stable)\s+for\s+(?:the\s+)?(?:last\s+)?(\d+)\s+(days?|weeks?|months?|years?)\b",
            re.I,
        )
        evidence = []
        for document in context:
            text = str(document.get("text") or "")
            for match in duration_pattern.finditer(text):
                amount = int(match.group(1))
                unit = match.group(2).lower()
                months = amount / 30 if unit.startswith("day") else amount / 4.345 if unit.startswith("week") else amount * 12 if unit.startswith("year") else amount
                evidence.append({"document_id": document.get("document_id"), "duration_months": months, "text": match.group(0)})
        if not evidence:
            result.update(status="unknown", evidence=[], reason="No explicit stable-treatment duration was documented.")
        else:
            met = any(item["duration_months"] >= required for item in evidence)
            result.update(status="met" if met else "not_met", evidence=evidence)
    elif kind == "medication_not_present":
        prohibited = [str(x).casefold() for x in criterion.get("prohibited_classes", [])]
        medication_text = " ".join(facts["medications"]).casefold()
        class_drugs = {
            "dpp-4 inhibitor": (
                "sitagliptin", "saxagliptin", "linagliptin", "alogliptin",
            ),
            "glp-1 agonist": (
                "semaglutide", "liraglutide", "dulaglutide", "exenatide",
                "lixisenatide",
            ),
            "dual glp-1/gip agonist": ("tirzepatide",),
            "amylin analogue": ("pramlintide",),
        }
        found = [
            item for item in prohibited
            if item in medication_text
            or any(drug in medication_text for drug in class_drugs.get(item, ()))
        ]
        if found:
            result.update(
                status="not_met",
                evidence=found,
                reason="A medication from a prohibited class is documented.",
            )
        elif facts.get("medication_list_complete") is True:
            result.update(
                status="met",
                evidence=["Medication list explicitly marked complete; no prohibited class found."],
            )
        else:
            result.update(
                status="unknown",
                evidence=[],
                reason="No prohibited medication was found, but the medication list is not known to be complete.",
            )
    elif kind == "medication_exclusion":
        prohibited = [str(x).casefold() for x in criterion.get("prohibited_classes", [])]
        medication_text = " ".join(facts["medications"]).casefold()
        class_drugs = {
            "dpp-4 inhibitor": ("sitagliptin",),
            "glp-1 agonist": ("semaglutide", "liraglutide"),
            "dual glp-1/gip agonist": ("tirzepatide",),
            "amylin analogue": ("pramlintide",),
        }
        found = [
            item for item in prohibited
            if item in medication_text
            or any(drug in medication_text for drug in class_drugs.get(item, ()))
        ]
        if found:
            result.update(status="met", evidence=found)
        else:
            result.update(status="unknown", evidence=[], reason="No prohibited medication class was confirmed; absence is not assumed from an incomplete medication list.")
    elif kind in {"age_range", "age_min", "age_max", "age_lt", "age_gt"}:
        if age is None:
            result.update(status="unknown", evidence=[], reason="Patient birth date is unavailable or invalid.")
        else:
            if kind == "age_range":
                met = int(criterion["min"]) <= age <= int(criterion["max"])
            elif kind == "age_min":
                met = age >= int(criterion["min"])
            elif kind == "age_max":
                met = age <= int(criterion["max"])
            elif kind == "age_lt":
                met = age < int(criterion["value"])
            else:
                met = age > int(criterion["value"])
            result.update(status="met" if met else "not_met", evidence=[{"age": age}])
    elif kind in {"lab_range", "lab_min", "lab_max"}:
        matching = [x for x in facts["labs"] if _normalize(criterion.get("test")) in x["name"]]
        expected_unit = _normalize_unit(criterion.get("unit"))
        compatible = [item for item in matching if not expected_unit or _normalize_unit(item.get("unit")) == expected_unit]
        if not matching:
            result.update(status="unknown", evidence=[], reason="No matching laboratory observation was found in FHIR or retrieved clinical documents.")
        elif not compatible:
            result.update(status="unknown", evidence=matching, reason="Laboratory unit is missing or incompatible with the criterion.")
        else:
            observed = compatible[0]
            if kind == "lab_range":
                met = float(criterion["min"]) <= observed["value"] <= float(criterion["max"])
            elif kind == "lab_min":
                met = observed["value"] >= float(criterion["value"])
            else:
                met = observed["value"] <= float(criterion["value"])
            result.update(status="met" if met else "not_met", evidence=[observed])
    else:
        result.update(status="unknown", evidence=[], reason="Unsupported criterion type.")
    return result


def _criterion_fingerprint(criterion: dict) -> tuple:
    """Stable semantic key so repeated registry wording cannot inflate the score."""
    kind = str(criterion.get("type") or "").casefold()
    if kind == "unsupported":
        description = _normalize(criterion.get("description"))
        return (kind, description)
    if kind in {"all_of", "any_of"}:
        children = tuple(_criterion_fingerprint(item) for item in criterion.get("components", []))
        return (kind, str(criterion.get("operator") or "").upper(), *children)
    fields = ("value", "test", "unit", "min", "max", "min_months")
    extras = (
        tuple(sorted(str(x).casefold() for x in criterion.get("prohibited_classes", []))),
        tuple(sorted(str(x).casefold() for x in criterion.get("terms", []))),
    )
    return (kind, *(str(criterion.get(field, "")).casefold().strip() for field in fields), extras)


def _dedupe_criteria(criteria: list[dict]) -> list[dict]:
    unique: list[dict] = []
    seen: set[tuple] = set()
    for criterion in criteria:
        key = _criterion_fingerprint(criterion)
        if key in seen:
            continue
        seen.add(key)
        unique.append(criterion)
    return unique


class ClinicalTrialMatchingAgent:
    """Explainable, deterministic matching against synthetic or normalized trial records."""

    def __init__(self, *, fhir_client, rag_agent, catalog=None):
        self.fhir_client = fhir_client
        self.rag_agent = rag_agent
        self.catalog = catalog if catalog is not None else load_trial_catalog()

    async def match(
        self,
        patient_reference: str,
        *,
        top_k: int = 10,
        catalog: list[dict] | None = None,
        catalog_type: str = "synthetic_test_catalog",
    ) -> dict:
        patient_reference = patient_reference.strip()
        if not patient_reference:
            raise ValueError("patient_reference must not be empty.")
        patient = await self.fhir_client.find_patient(patient_reference)
        if not patient:
            raise LookupError("FHIR Patient was not found.")

        retriever = ClinicalDataRetriever(fhir_client=self.fhir_client, patient_reference=patient_reference)
        clinical_data = await retriever.get_fhir_clinical_records()
        try:
            rag_context = await self.rag_agent.search_documents(
                patient_reference=patient_reference,
                query="clinical diagnoses medications allergies and laboratory results relevant to clinical trial eligibility",
                top_k=5,
            )
            rag_results = _dedupe_rag_results(rag_context.get("results", []))
        except Exception:
            rag_results = []
            rag_context = {"retrieval_warning": "Clinical note retrieval was unavailable."}

        facts = _collect_clinical_facts(clinical_data["records"], rag_results)
        age = _age_from_birth_date(patient.get("birthDate"))

        matches = []
        selected_catalog = catalog if catalog is not None else self.catalog
        for trial in selected_catalog[:top_k]:
            unique_inclusion = _dedupe_criteria(trial.get("inclusion_criteria", []))
            unique_exclusion = _dedupe_criteria(trial.get("exclusion_criteria", []))
            inclusion = [_evaluate_criterion(c, facts, age, rag_results) for c in unique_inclusion]
            exclusion = [_evaluate_criterion(c, facts, age, rag_results) for c in unique_exclusion]
            inclusion_met = sum(x["status"] == "met" for x in inclusion)
            inclusion_not_met = sum(x["status"] == "not_met" for x in inclusion)
            inclusion_unknown = sum(x["status"] == "unknown" for x in inclusion)
            exclusion_triggered = sum(x["status"] == "met" for x in exclusion)
            exclusion_unknown = sum(x["status"] == "unknown" for x in exclusion)
            exclusion_cleared = sum(x["status"] == "not_met" for x in exclusion)
            denominator = len(inclusion) + len(exclusion)
            numerator = inclusion_met + exclusion_cleared
            score = round(100 * numerator / denominator) if denominator else 0
            if exclusion_triggered or inclusion_not_met:
                assessment = "not_potential_match"
            elif inclusion_unknown or exclusion_unknown:
                assessment = "requires_more_information"
            else:
                assessment = "potential_match"
            match_record = {
                "trial_id": trial["trial_id"],
                "title": trial["title"],
                "phase": trial.get("phase"),
                "status": trial.get("status"),
                "condition": trial.get("condition"),
                "summary": trial.get("summary"),
                "assessment": assessment,
                "matching_score": score,
                "score_explanation": (
                    f"Evidence coverage = {numerator}/{denominator} unique top-level protocol criteria "
                    f"({score}%). A compound criterion counts as satisfied only when every required "
                    "component is verified. Numerator counts satisfied inclusion criteria and explicitly "
                    "cleared exclusion criteria; unknown criteria are not counted as satisfied. "
                    "Component-level evidence remains visible for review. This is evidence coverage, "
                    "not a probability of eligibility."
                ),
                "criteria_summary": {
                    "inclusion_total": len(inclusion),
                    "exclusion_total": len(exclusion),
                    "criteria_total": denominator,
                    "evidence_coverage_numerator": numerator,
                    "evidence_coverage_denominator": denominator,
                    "inclusion_met": inclusion_met,
                    "inclusion_not_met": inclusion_not_met,
                    "inclusion_unknown": inclusion_unknown,
                    "exclusion_triggered": exclusion_triggered,
                    "exclusion_cleared": exclusion_cleared,
                    "exclusion_unknown": exclusion_unknown,
                },
                "inclusion_criteria": inclusion,
                "exclusion_criteria": exclusion,
            }
            if trial.get("source_url"):
                match_record["source_url"] = trial["source_url"]
            if trial.get("study_metadata"):
                match_record["study_metadata"] = trial["study_metadata"]
            matches.append(match_record)

        matches.sort(key=lambda x: (x["assessment"] == "potential_match", x["matching_score"]), reverse=True)
        return {
            "patient_reference": patient_reference,
            "patient_found": True,
            "patient_age": age,
            "clinical_facts": facts,
            "clinical_context": rag_results,
            "matches": matches,
            "catalog_type": catalog_type,
            "human_review_required": True,
            "disclaimer": "Research support only. This is not a clinical eligibility determination or medical advice. A qualified research team must verify all criteria and source records.",
            **({"retrieval_warning": rag_context["retrieval_warning"]} if rag_context.get("retrieval_warning") else {}),
        }


def _dedupe_rag_results(results: list[dict]) -> list[dict]:
    """Collapse identical retrieved text while retaining every source reference.

    Distinct source documents with identical content should not be counted as
    independent clinical evidence, but their provenance remains auditable.
    """
    unique: dict[str, dict] = {}
    for item in results:
        normalized_text = _normalize(item.get("text"))
        if not normalized_text:
            continue
        source = {
            "document_id": item.get("document_id"),
            "title": item.get("title"),
            "source": item.get("source"),
            "score": item.get("score"),
        }
        current = unique.get(normalized_text)
        if current is None:
            current = dict(item)
            current["source_documents"] = [source]
            unique[normalized_text] = current
            continue
        known = {
            (x.get("document_id"), x.get("title"), x.get("source"))
            for x in current.get("source_documents", [])
        }
        source_key = (source.get("document_id"), source.get("title"), source.get("source"))
        if source_key not in known:
            current.setdefault("source_documents", []).append(source)
        if float(item.get("score") or 0) > float(current.get("score") or 0):
            best_sources = current.get("source_documents", [])
            current.update(item)
            current["source_documents"] = best_sources
    return list(unique.values())
