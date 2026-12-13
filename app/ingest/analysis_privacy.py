"""Apply the existing privacy choices to canonical facts before publication.

Schemas are passed in by the orchestrator. This layer does not import catalog,
calculators, views or delivery code.
"""
from copy import deepcopy
import re

from .privacy import PrivacyPolicy, build_alias_map, _coarsen_iso

_DATE_TIME = re.compile(r"(\d{4}-\d{2}-\d{2})[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?")
_SHORT_TIME = re.compile(r"(?<!\d)(\d{2}-\d{2})[ ]\d{2}:\d{2}(?::\d{2})?")
_CLOCK = re.compile(r"(?<!\d)\d{2}:\d{2}(?::\d{2})?(?!\d)")


def _coarsen(value):
    if type(value) in (int, float):
        if value == 0:
            return value
        return ((int(value) + 28_800_000) // 86_400_000) * 86_400_000 - 28_800_000
    if isinstance(value, str):
        value = _DATE_TIME.sub(r"\1", value)
        value = _SHORT_TIME.sub(r"\1", value)
        return _CLOCK.sub("当天", value)
    return value


def _replace_known(value, replacements):
    """Replace in one pass so a nickname cannot rewrite a generated pseudonym."""
    if not replacements:
        return value
    pattern = re.compile("|".join(re.escape(key) for key in sorted(replacements, key=len, reverse=True)))
    return pattern.sub(lambda match: replacements[match.group()], value)


def apply_analysis_privacy(analysis, policy, schemas, *, reuse_unredacted=False):
    """Only the publisher may consume its own freshly computed, unredacted snapshot."""
    policy = PrivacyPolicy.custom(set(policy.hide) | set(analysis.get("privacy", {}).get("hide", [])), mode=policy.mode)
    privacy = {"mode": policy.mode, "hide": sorted(policy.hide)}
    if not policy.hide:
        result = analysis if reuse_unredacted else deepcopy(analysis)
        result["privacy"] = privacy
        return result
    # Rebuild each measurement below. Copying the full tree first doubles the
    # live rows and then immediately discards those copies during redaction.
    result = deepcopy({key: value for key, value in analysis.items() if key != "measures"})
    result["measures"] = {}
    result["privacy"] = privacy
    hide_identity = policy.hides("uin")
    anonymize = hide_identity or policy.hides("nickname")
    hide_names = policy.hides("nickname")
    hide_time = policy.hides("precise_time")
    hide_filename = policy.hides("filename")
    # Corpus references contain exact capture bounds and belong to local
    # operational state, never to a redacted shareable report.
    if result['provenance'].pop('dataset', None):
        result['provenance']['datasetRedacted'] = True
    if hide_identity or policy.hides("avatar"):
        for row in result["roster"]:
            row.pop("avatarUrl", None)
    if policy.hides("avatar"):
        for row in result["roster"]:
            row.pop("avatarRef", None)
        if isinstance(result.get("group"), dict):
            result["group"].pop("avatarRef", None)
    senders = [{"key": row["pid"], "uin": row.get("address", ""), "message_count": row.get("messages", 0)}
               for row in analysis["roster"]]
    already_anonymous = "uin" in analysis.get("privacy", {}).get("hide", [])
    aliases = ({row["pid"]: row["pid"] for row in analysis["roster"]} if already_anonymous else build_alias_map(senders)) if anonymize else {}
    names = {}
    if anonymize:
        for row in sorted(analysis["roster"], key=lambda r: (-r.get("messages", 0), r["pid"])):
            pseudo = aliases[row["pid"]]
            address = row.get("address")
            if address:
                aliases.setdefault(address, pseudo)
            for name in [row.get("name"), *row.get("aliases", [])]:
                if hide_names and isinstance(name, str) and name:
                    names.setdefault(name, pseudo)
        if hide_identity:
            result["addressing"] = "alias"
        for row in result["roster"]:
            pseudo = aliases[row["pid"]]
            if hide_identity:
                row["pid"] = pseudo
                row["address"] = pseudo
            if hide_names:
                row["name"] = pseudo
                row["aliases"] = []
            elif hide_identity:
                row["name"] = aliases.get(row["name"], row["name"])
                row["aliases"] = [aliases.get(name, name) for name in row.get("aliases", [])]
    for field, privacy_field in (("name", "group_name"), ("id", "group_id")):
        if policy.hides(privacy_field):
            result["group"][field] = ""
    if hide_time:
        result["createdAt"] = _coarsen_iso(result["createdAt"])

    def person(value, *, name=False):
        if not isinstance(value, str):
            return value
        if value in aliases:
            return aliases[value]
        if value in names:
            return names[value]
        if name:
            # These are declared name fields (for example a community's list
            # of names), not arbitrary message text or vocabulary.
            value = _replace_known(value, names)
        return value

    def scrub(node, schema, field="", identities=None):
        role = schema.role(field)
        identities = identities if identities is not None else {}
        if isinstance(node, str):
            if role == "excerpt":
                return _replace_known(node, {**names, **(aliases if hide_identity else {})})
            if role == "remote_media" and (hide_identity or hide_filename or hide_time):
                return ""
            if role == "content":
                # Vocabulary is a statistic; original-message excerpts may
                # mention identities directly and follow the selected controls.
                if field in ("sample", "samples", "examples", "excerpts") or field == "text" and not item_id.startswith(("word.", "meme.", "topic.")):
                    return _replace_known(node, {**names, **(aliases if hide_identity else {})})
                return node
            if hide_filename and role == "filename":
                return ""
            if hide_identity and role == "account":
                return ""
            if hide_identity and role == "person_ref" or hide_names and role == "person_name":
                rewritten = person(node, name=role == "person_name")
                if rewritten != node:
                    identities[node] = rewritten
                return rewritten
            if hide_time and role == "precise_time":
                return _coarsen(node)
            return node
        if isinstance(node, list):
            return [scrub(value, schema, field, identities) for value in node]
        if isinstance(node, dict):
            quote_fields = {"sample", "samples", "examples", "excerpts", "evidence"}
            lexical = item_id.startswith(("word.", "meme.", "topic."))
            transformed = {key: scrub(value, schema, key, identities) for key, value in node.items()
                           if not (policy.hides("excerpts") and (schema.role(key) == "excerpt" or key in quote_fields
                               or key == "messages" and isinstance(value, (str, list, dict))
                               or key == "text" and not lexical))}
            if hide_identity:
                for reference, label in (("partner", "partnerName"), ("target", "targetName"),
                                         ("a", "a_name"), ("b", "b_name"),
                                         ("from", "fromName"), ("to", "toName"),
                                         ("source", "source_name"), ("target", "target_name"),
                                         ("topSender", "topSenderName")):
                    value = node.get(reference)
                    is_reference = schema.role(reference) == "person_ref" or schema.graph_person_keys and reference in ("source", "target")
                    if hide_names and is_reference and isinstance(value, str) and value in aliases and isinstance(node.get(label), str):
                        alias = aliases[value]
                        transformed[label] = alias
                        if node[label]:
                            identities[node[label]] = alias
            return transformed
        if hide_time and role == "precise_time" and type(node) in (int, float):
            return _coarsen(node)
        if hide_time and role in ("time_minutes", "time_seconds") and type(node) in (int, float):
            scale = 60000 if role == "time_minutes" else 1000
            return _coarsen(node * scale) // scale
        return node

    def cell(raw, schema, owner=None):
        # x is the only nested cell field and scrub creates its own containers.
        transformed = dict(raw)
        identities = {}
        if "x" in raw:
            transformed["x"] = scrub(raw["x"], schema, identities=identities)
            if hide_names and owner in aliases:
                # Row identity resolves duplicate nicknames without guessing.
                for field in ("name", "label"):
                    if schema.role(field) == "person_name" and field in raw["x"]:
                        transformed["x"][field] = aliases[owner]
                        identities[raw["x"][field]] = aliases[owner]
                if schema.person_keys:
                    for field in ("names", "aliases"):
                        previous = raw["x"].get(field)
                        if schema.role(field) == "person_name" and isinstance(previous, list):
                            transformed["x"][field] = [aliases[owner] for _ in previous]
                            identities.update({name: aliases[owner] for name in previous if isinstance(name, str) and name})
        if (policy.hides("excerpts") and item_id.startswith(("rec.", "hist."))) or (
                item_id == "rec.topText" and anonymize):
            transformed.pop("d", None)
        if "d" in transformed:
            text = transformed["d"]
            text = _replace_known(text, identities)
            filename = raw.get("x", {}).get("filename")
            if hide_filename and filename and filename in text:
                transformed.pop("d", None)
            elif hide_identity and any(original in text for original, alias in aliases.items() if original != alias):
                # A formatted QQ number is not an anonymous account number.
                # Let the presenter display the remaining typed facts instead.
                transformed.pop("d", None)
            else:
                transformed["d"] = _coarsen(text) if hide_time else text
        return transformed

    for item_id, outputs in analysis["measures"].items():
        result["measures"][item_id] = {}
        for output_id, original in outputs.items():
            measure = dict(original)
            result["measures"][item_id][output_id] = measure
            schema = schemas[(item_id, output_id)]
            raw_rows = measure.get("rows", {})
            measure["rows"] = {(aliases.get(key, key) if hide_identity and (schema.person_keys or schema.graph_person_keys) else key): cell(value, schema, key if schema.person_keys or schema.graph_person_keys else None)
                               for key, value in raw_rows.items()}
            if item_id == "rec.topText" and output_id == "main" and (policy.hides("excerpts") or anonymize):
                # The original key is the *entire* message, even when its
                # visible label is shortened. Keep indistinguishable rows
                # separate without publishing text or a guessable text hash.
                measure["rows"] = {f"正文 {i:06d}": row for i, row in enumerate(measure["rows"].values(), 1)}
                if policy.hides("excerpts"):
                    for row in measure["rows"].values():
                        row["x"] = {"label": "原话已隐藏"}
            if "edges" in measure:
                measure["edges"] = scrub(measure["edges"], schema)
                if hide_identity and schema.graph_person_keys:
                    for edge in measure["edges"]:
                        for endpoint in ("source", "target"):
                            edge[endpoint] = aliases.get(edge[endpoint], edge[endpoint])
            if "facts" in measure:
                measure["facts"] = scrub(measure["facts"], schema)
                if isinstance(measure["facts"].get("note"), str):
                    note = measure["facts"]["note"]
                    if item_id == "rec.copyPaste" and policy.hides("excerpts"):
                        # Older snapshots embed a sample directly in the note.
                        note = note.partition("「")[0]
                    if anonymize:
                        note = _replace_known(note, {**names, **(aliases if hide_identity else {})})
                    measure["facts"]["note"] = _coarsen(note) if hide_time else note
            if "detail" in measure:
                measure["detail"] = [dict(detail) for detail in original["detail"]]
            for detail in measure.get("detail", []):
                detail["cell"] = cell(detail["cell"], schema)
                label = detail["cell"].get("x", {}).get("label")
                role = dict(schema.metadata_roles).get(label)
                if role and policy.hides(role):
                    extra = detail["cell"].get("x", {})
                    if role == "precise_time":
                        extra["value"] = _coarsen(extra.get("value"))
                        if "d" in detail["cell"]:
                            detail["cell"]["d"] = _coarsen(detail["cell"]["d"])
                    else:
                        extra["value"] = ""
                        detail["cell"].pop("d", None)
    provenance = result["provenance"]
    settings = provenance.get("inputSettings", {})
    filters = settings.get("filters", {})
    if hide_identity:
        for field in ("exclude_uins", "exclude_interaction_uins", "only_uins"):
            if filters.get(field):
                filters[field] = [aliases.get(value, "") for value in filters[field]]
                provenance["inputSettingsRedacted"] = True
    if hide_time:
        for field in ("startMs", "endMs"):
            if settings.get(field):
                settings[field] = _coarsen(settings[field])
                provenance["inputSettingsRedacted"] = True
    # Filesystem locations are operational configuration, never shareable facts.
    redacted = []
    for item_id, params in result.get("params", {}).items():
        for key in list(params):
            if key.endswith(("_paths", ".avatars_path")) and params[key]:
                params[key] = [] if isinstance(params[key], list) else ""
                redacted.append({"itemId": item_id, "key": key})
    if redacted:
        provenance["redactedParams"] = redacted
    return result
