"""Export signed Dataset Passport declarations as interoperable JSON-LD."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

PROV = "http://www.w3.org/ns/prov#"
ODRL = "http://www.w3.org/ns/odrl/2/"
DUO = "http://purl.obolibrary.org/obo/"
DUO_RELEASE = "2021-02-23"
DCTERMS = "http://purl.org/dc/terms/"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
SCHEMA = "https://schema.org/"

DUO_LABELS = {
    "DUO:0000004": "no restriction",
    "DUO:0000006": "health or medical or biomedical research",
    "DUO:0000007": "disease specific research",
    "DUO:0000011": "population origins or ancestry research only",
    "DUO:0000012": "research specific restrictions",
    "DUO:0000015": "no general methods research",
    "DUO:0000016": "genetic studies only",
    "DUO:0000018": "not for profit, non commercial use only",
    "DUO:0000019": "publication required",
    "DUO:0000020": "collaboration required",
    "DUO:0000021": "ethics approval required",
    "DUO:0000022": "geographical restriction",
    "DUO:0000024": "publication moratorium",
    "DUO:0000025": "time limit on use",
    "DUO:0000026": "user specific restriction",
    "DUO:0000027": "project specific restriction",
    "DUO:0000028": "institution specific restriction",
    "DUO:0000029": "return to database or resource",
    "DUO:0000042": "general research use",
    "DUO:0000043": "clinical care use",
    "DUO:0000044": "population origins or ancestry research prohibited",
    "DUO:0000045": "not for profit organisation use only",
    "DUO:0000046": "non-commercial use only",
}


def _payload(passport: dict[str, Any]) -> dict[str, Any]:
    payload = passport.get("payload")
    if not isinstance(payload, dict):
        raise TypeError("Passport must contain a payload object")
    if not isinstance(payload.get("passport_id"), str):
        raise TypeError("Passport payload passport_id must be a string")
    return payload


def _dataset_iri(payload: dict[str, Any]) -> str:
    return f"urn:uuid:{payload['passport_id']}"


def _agent_iri(role: str, label: str) -> str:
    import hashlib

    digest = hashlib.sha256(label.encode("utf-8")).hexdigest()[:24]
    return f"urn:lethe:agent:{role}:{digest}"


def export_prov_o(passport: dict[str, Any]) -> dict[str, Any]:
    """Map passport provenance declarations and evidence to PROV-O JSON-LD."""
    payload = _payload(passport)
    provenance = payload.get("provenance") or {}
    inspection = payload.get("inspection") or {}
    dataset_id = _dataset_iri(payload)
    graph: list[dict[str, Any]] = [
        {
            "@id": dataset_id,
            "@type": "prov:Entity",
            "dcterms:identifier": payload["passport_id"],
            "dcterms:format": (payload.get("dataset") or {}).get("format", "unknown"),
            "schema:identifier": payload.get("inventory_sha256"),
            "schema:description": "Dataset revision identified by the signed Lethe inventory.",
        }
    ]

    provider = provenance.get("provider")
    provider_id = None
    if provider:
        provider_id = _agent_iri("provider", provider)
        graph.append({
            "@id": provider_id,
            "@type": "prov:Agent",
            "rdfs:label": provider,
            "rdfs:comment": "Provider identity is a declaration recorded in the signed passport.",
        })
        graph[0]["prov:wasAttributedTo"] = {"@id": provider_id}

    source_ref = provenance.get("source_reference")
    acquisition_method = provenance.get("acquisition_method")
    if source_ref or acquisition_method:
        activity_id = f"{dataset_id}:activity:acquisition"
        activity: dict[str, Any] = {
            "@id": activity_id,
            "@type": "prov:Activity",
            "prov:generated": {"@id": dataset_id},
            "rdfs:comment": "Acquisition details are provider declarations; they are not independently authenticated by this export.",
        }
        if acquisition_method:
            activity["rdfs:label"] = acquisition_method
        if provider_id:
            activity["prov:wasAssociatedWith"] = {"@id": provider_id}
        if source_ref:
            source_id = f"{dataset_id}:entity:source-reference"
            graph.append({
                "@id": source_id,
                "@type": "prov:Entity",
                "dcterms:identifier": source_ref,
                "rdfs:comment": "Source reference copied from the signed provider declaration.",
            })
            activity["prov:used"] = {"@id": source_id}
        graph.append(activity)
        graph[0]["prov:wasGeneratedBy"] = {"@id": activity_id}

    lethe_agent = f"urn:lethe:software:{payload.get('lethe_version', 'unknown')}"
    graph.append({
        "@id": lethe_agent,
        "@type": "prov:SoftwareAgent",
        "rdfs:label": "Lethe",
        "schema:softwareVersion": payload.get("lethe_version"),
    })

    report_hash = inspection.get("report_sha256")
    if report_hash:
        report_id = f"urn:sha256:{report_hash}"
        activity_id = f"{dataset_id}:activity:inspection"
        graph.extend([
            {
                "@id": report_id,
                "@type": "prov:Entity",
                "dcterms:format": "application/json",
                "rdfs:label": "Lethe Scan Report",
            },
            {
                "@id": activity_id,
                "@type": "prov:Activity",
                "prov:used": {"@id": dataset_id},
                "prov:wasAssociatedWith": {"@id": lethe_agent},
                "prov:generated": {"@id": report_id},
                "rdfs:label": f"Dataset inspection ({inspection.get('status', 'unknown')})",
            },
        ])

    remediation = payload.get("remediation")
    if remediation:
        evidence_id = f"urn:sha256:{remediation['manifest_sha256']}"
        activity_id = f"{dataset_id}:activity:remediation"
        graph.extend([
            {
                "@id": evidence_id,
                "@type": "prov:Entity",
                "rdfs:label": "Lethe remediation manifest",
            },
            {
                "@id": activity_id,
                "@type": "prov:Activity",
                "prov:used": {"@id": dataset_id},
                "prov:wasAssociatedWith": {"@id": lethe_agent},
                "prov:generated": {"@id": evidence_id},
                "rdfs:label": remediation.get("method", "remediation"),
            },
        ])

    return {
        "lethe:sourcePassport": passport,
        "@context": {
            "lethe": "https://github.com/letherobotic/lethe#",
            "lethe:sourcePassport": {
                "@id": "https://github.com/letherobotic/lethe#sourcePassport",
                "@type": "@json",
            },
            "prov": PROV,
            "dcterms": DCTERMS,
            "rdfs": RDFS,
            "schema": SCHEMA,
        },
        "@graph": graph,
        "note": (
            "PROV-O relations are mapped from signed passport declarations and recorded "
            "evidence. A valid passport signature does not independently prove provider claims."
        ),
    }


def _require_absolute_iri(value: str, field: str) -> str:
    if not isinstance(value, str) or not urlparse(value).scheme:
        raise ValueError(f"{field} must be an absolute IRI/URI")
    return value


def export_odrl(passport: dict[str, Any]) -> dict[str, Any]:
    """Export an explicitly supplied usage policy as ODRL JSON-LD."""
    payload = _payload(passport)
    policy = payload.get("usage_policy")
    if not isinstance(policy, dict):
        raise TypeError("Passport usage_policy must be a structured object")
    if not any(policy.get(key) for key in ("permissions", "prohibitions", "obligations")):
        raise ValueError(
            "ODRL export requires at least one permission, prohibition, or obligation"
        )

    dataset_id = _dataset_iri(payload)
    policy_id = policy.get("policy_id") or f"{dataset_id}:policy:odrl"
    _require_absolute_iri(policy_id, "ODRL policy_id")

    result: dict[str, Any] = {
        "@context": [
            "http://www.w3.org/ns/odrl.jsonld",
            {
                "dcterms": DCTERMS,
                "lethe": "https://github.com/letherobotic/lethe#",
                "lethe:sourcePassport": {
                    "@id": "https://github.com/letherobotic/lethe#sourcePassport",
                    "@type": "@json",
                },
            },
        ],
        "@type": policy.get("policy_type", "Set"),
        "uid": policy_id,
        "dcterms:source": dataset_id,
    }

    for field in ("assigner", "assignee"):
        if policy.get(field):
            _require_absolute_iri(policy[field], f"ODRL {field}")
            result[field] = policy[field]

    for field in ("permissions", "prohibitions", "obligations"):
        rules = []
        for item in policy.get(field, []):
            target = item.get("target") or dataset_id
            _require_absolute_iri(target, "ODRL rule target")
            rule: dict[str, Any] = {
                "target": target,
                "action": item["action"],
            }
            for party in ("assigner", "assignee"):
                value = item.get(party) or policy.get(party)
                if value:
                    _require_absolute_iri(value, f"ODRL {party}")
                    rule[party] = value
            rules.append(rule)
        if rules:
            result[field[:-1] if field != "obligations" else "obligation"] = rules

    result["dcterms:description"] = (
        "ODRL policy exported from provider-supplied declarations in a signed Lethe Passport. "
        "This export represents declared usage terms; it does not establish legal authority "
        "or enforce the policy."
    )
    result["lethe:sourcePassport"] = passport
    return result


def export_duo(passport: dict[str, Any]) -> dict[str, Any]:
    """Export explicitly declared DUO ontology terms as dataset annotations."""
    payload = _payload(passport)
    terms = payload.get("duo_terms") or []
    if not terms:
        raise ValueError("Passport has no explicit duo_terms declaration")
    unknown = sorted(set(terms) - set(DUO_LABELS))
    if unknown:
        raise ValueError(f"Unsupported DUO identifiers: {', '.join(unknown)}")

    dataset_id = _dataset_iri(payload)
    return {
        "lethe:sourcePassport": passport,
        "@context": {
            "lethe": "https://github.com/letherobotic/lethe#",
            "lethe:sourcePassport": {
                "@id": "https://github.com/letherobotic/lethe#sourcePassport",
                "@type": "@json",
            },
            "prov": PROV,
            "dcterms": DCTERMS,
            "obo": DUO,
        },
        "@id": dataset_id,
        "@type": "prov:Entity",
        "dcterms:identifier": payload["passport_id"],
        "dcterms:conformsTo": f"http://purl.obolibrary.org/obo/duo/releases/{DUO_RELEASE}/duo.owl",
        "dcterms:subject": [{"@id": f"obo:{term.replace(':', '_')}"} for term in terms],
        "dcterms:description": (
            "DUO terms explicitly declared by the provider. DUO was developed primarily "
            "for data-use conditions in human biomedical/genomics research; suitability "
            "for a non-biomedical robotics dataset must be assessed by the data steward."
        ),
    }


def export_all(passport: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Export every standards representation supported by the passport claims."""
    outputs = {"prov-o": export_prov_o(passport)}
    if (passport.get("payload") or {}).get("usage_policy"):
        outputs["odrl"] = export_odrl(passport)
    if (passport.get("payload") or {}).get("duo_terms"):
        outputs["duo"] = export_duo(passport)
    return outputs
