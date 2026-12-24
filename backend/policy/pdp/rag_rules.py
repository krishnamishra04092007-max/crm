"""RAG document-type, schema-relation, restricted-topic, output, and ingestion PDP rules."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ...domain import RESTRICTED_INGESTION_SENSITIVITIES, get_domain_config, resolve_domain_config_path
from .roles import PolicyDecision, validate_role

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_MASKED_DOMAIN_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]*\*+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)[\s.-]?|\d{3}[\s.-])\d{3,4}[\s.-]?\d{4}(?!\d)"
    r"|(?<!\d)\+\d{10,14}(?!\d)"
)

CRM_OUTPUT_TABLE_RULES: dict[str, tuple[str, str, tuple[str, ...]]] = {}
OUTPUT_RESTRICTED_PATTERNS: dict[str, list[tuple[re.Pattern[str], str]]] = {}
RAG_DOC_TYPES_BY_ROLE: dict[str, tuple[str, ...]] = {}
SCHEMA_RELATIONS_BY_ROLE: dict[str, tuple[str, ...]] = {}
RESTRICTED_TOPIC_RULES: dict[str, list[tuple[re.Pattern[str], str]]] = {}
DOC_TYPE_SENSITIVITY: dict[str, str] = {}
_SYNCED_DOMAIN_PATH: Path | None = None


def _sync_rag_rules_from_config(*, force: bool = False) -> None:
    global _SYNCED_DOMAIN_PATH
    current_path = resolve_domain_config_path()
    if not force and _SYNCED_DOMAIN_PATH == current_path and RAG_DOC_TYPES_BY_ROLE:
        return
    cfg = get_domain_config()

    CRM_OUTPUT_TABLE_RULES.clear()
    CRM_OUTPUT_TABLE_RULES.update(cfg.crm_output_table_rules)

    OUTPUT_RESTRICTED_PATTERNS.clear()
    RAG_DOC_TYPES_BY_ROLE.clear()
    SCHEMA_RELATIONS_BY_ROLE.clear()
    RESTRICTED_TOPIC_RULES.clear()
    for role_name in cfg.roles:
        r_cfg = cfg.role_configs[role_name]
        RAG_DOC_TYPES_BY_ROLE[role_name] = r_cfg.allowed_doc_types
        SCHEMA_RELATIONS_BY_ROLE[role_name] = r_cfg.allowed_schema_relations
        RESTRICTED_TOPIC_RULES[role_name] = [
            (rule.compiled, rule.reason) for rule in cfg.restricted_topic_rules.get(role_name, ())
        ]
        OUTPUT_RESTRICTED_PATTERNS[role_name] = [
            (rule.compiled, rule.reason) for rule in cfg.output_restricted_rules.get(role_name, ())
        ]

    DOC_TYPE_SENSITIVITY.clear()
    for dt_name, dt_cfg in cfg.doc_types.items():
        DOC_TYPE_SENSITIVITY[dt_name] = dt_cfg.sensitivity

    _SYNCED_DOMAIN_PATH = current_path


_sync_rag_rules_from_config(force=True)


def evaluate_rag_access(role_input: str, query_text: str, requested_doc_type: str | None = None) -> PolicyDecision:
    _sync_rag_rules_from_config()
    role = validate_role(role_input)
    allowed_docs = list(RAG_DOC_TYPES_BY_ROLE[role])
    allowed_relations = list(SCHEMA_RELATIONS_BY_ROLE[role])

    if requested_doc_type and requested_doc_type not in allowed_docs:
        return PolicyDecision(
            allowed=False,
            role=role,
            action="rag_query",
            resource=f"rag_chunks:{requested_doc_type}",
            reason=f"Role '{role}' cannot query restricted RAG doc_type '{requested_doc_type}'.",
            allowed_doc_types=[],
            allowed_schema_relations=[],
            projected_columns=[],
        )

    for pattern, reason in RESTRICTED_TOPIC_RULES.get(role, []):
        if pattern.search(query_text):
            return PolicyDecision(
                allowed=False,
                role=role,
                action="rag_query",
                resource=f"rag_chunks:{requested_doc_type or 'all'}",
                reason=reason,
                allowed_doc_types=[],
                allowed_schema_relations=[],
                projected_columns=[],
            )

    return PolicyDecision(
        allowed=True,
        role=role,
        action="rag_query",
        resource=f"rag_chunks:{requested_doc_type or f'{role}_scope'}",
        reason=f"Role '{role}' permitted to search doc_types=[{', '.join(allowed_docs)}].",
        allowed_doc_types=allowed_docs,
        allowed_schema_relations=allowed_relations,
        projected_columns=[],
    )


def _check_text_against_output_policy(role: str, text: str, surface: str) -> str | None:
    if not text:
        return None
    cfg = get_domain_config()
    role_cfg = cfg.role_configs[role]
    if not role_cfg.allow_unmasked_pii:
        if _EMAIL_RE.search(text):
            return f"Role '{role}' output blocked: unmasked email address detected in {surface}."
        if _PHONE_RE.search(text):
            return f"Role '{role}' output blocked: unmasked phone number detected in {surface}."
    if not role_cfg.allow_domain_masked_email and _MASKED_DOMAIN_EMAIL_RE.search(text):
        return f"Role '{role}' output blocked: email domain detected in {surface}."
    for pattern, reason in OUTPUT_RESTRICTED_PATTERNS.get(role, []):
        if pattern.search(text):
            return f"{reason} (detected in {surface})."
    return None


def is_hit_visible_to_caller(
    role_input: str,
    hit: dict[str, Any],
    *,
    operator_id: str | None = None,
    current_tenant: str | None = None,
) -> bool:
    """Defence-in-depth tenant + ACL visibility check for retrieved RAG hits."""
    from ...vectorstore.sqlite_store import get_tenant_id

    meta = hit.get("metadata") if isinstance(hit.get("metadata"), dict) else {}
    hit_tenant = hit.get("tenant_id") if "tenant_id" in hit else meta.get("tenant_id")
    if hit_tenant is not None:
        expected_tenant = (current_tenant if current_tenant is not None else get_tenant_id()).strip() or "default"
        if str(hit_tenant).strip() != expected_tenant:
            return False

    raw_acl = hit.get("acl_roles") if "acl_roles" in hit else meta.get("acl_roles", "")
    if isinstance(raw_acl, (list, tuple, set)):
        acl_set = {str(r).strip().lower() for r in raw_acl if str(r).strip()}
    else:
        acl_set = {r.strip().lower() for r in str(raw_acl or "").split(",") if r.strip()}

    if not acl_set:
        return True

    norm_role = (role_input or "").strip().lower()
    if norm_role and norm_role in acl_set:
        return True

    owner = str(hit.get("owner_operator_id") if "owner_operator_id" in hit else meta.get("owner_operator_id", "") or "").strip()
    norm_op = (operator_id or "").strip()
    return bool(norm_op and owner and owner == norm_op)


def evaluate_rag_output(
    role_input: str,
    *,
    answer: str = "",
    table: dict[str, Any] | None = None,
    hits: list[dict[str, Any]] | None = None,
    operator_id: str | None = None,
) -> PolicyDecision:
    _sync_rag_rules_from_config()
    role = validate_role(role_input)
    allowed_docs = list(RAG_DOC_TYPES_BY_ROLE[role])
    allowed_relations = list(SCHEMA_RELATIONS_BY_ROLE[role])

    def _deny(resource: str, reason: str) -> PolicyDecision:
        return PolicyDecision(
            allowed=False,
            role=role,
            action="output_check",
            resource=resource,
            reason=reason,
            allowed_doc_types=[],
            allowed_schema_relations=[],
            projected_columns=[],
        )

    if answer:
        if not isinstance(answer, str):
            return _deny("output:answer", "Invalid answer payload type.")
        violation = _check_text_against_output_policy(role, answer, "answer")
        if violation:
            return _deny("output:answer", violation)

    if hits is not None:
        if not isinstance(hits, list):
            return _deny("output:hits", "Invalid hits payload type.")
        allowed_doc_set = set(allowed_docs)
        allowed_rel_set = set(allowed_relations)
        for idx, hit in enumerate(hits):
            if not isinstance(hit, dict):
                return _deny("output:hits", f"Malformed RAG hit at index {idx}.")
            doc_type = hit.get("doc_type")
            if not doc_type or doc_type not in allowed_doc_set:
                return _deny(
                    f"rag_chunks:{doc_type or 'unknown'}",
                    f"Role '{role}' cannot receive RAG hit of doc_type '{doc_type}'.",
                )
            if doc_type == "schema":
                source_table = hit.get("source_table")
                if not source_table or source_table not in allowed_rel_set:
                    return _deny(
                        f"rag_chunks:schema:{source_table or 'unknown'}",
                        f"Role '{role}' cannot receive schema hit for relation '{source_table}'.",
                    )
            if not is_hit_visible_to_caller(role, hit, operator_id=operator_id):
                return _deny(
                    f"rag_chunks:{doc_type}",
                    f"Role '{role}' is denied access to ACL-restricted hit '{hit.get('doc_key', 'unknown')}'.",
                )
            content = hit.get("content")
            if content:
                violation = _check_text_against_output_policy(role, str(content), f"hit[{idx}]")
                if violation:
                    return _deny(f"rag_chunks:{doc_type}", violation)

    if table is not None:
        if not isinstance(table, dict):
            return _deny("output:table", "Invalid table payload type.")
        query_id = str(table.get("query_id") or "").strip()
        columns = table.get("columns")
        rows = table.get("rows")
        if not query_id or not isinstance(columns, list) or not isinstance(rows, list):
            return _deny("output:table", "Malformed output table structure.")

        if query_id in CRM_OUTPUT_TABLE_RULES:
            from .crm_rules import evaluate_crm_access

            crm_resource, crm_action, crm_allowed_cols = CRM_OUTPUT_TABLE_RULES[query_id]
            crm_decision = evaluate_crm_access(role, crm_resource, crm_action)
            if not crm_decision.allowed:
                return _deny(f"crm:{crm_resource}", crm_decision.reason)
            allowed_col_set = set(crm_allowed_cols)
        else:
            from .sql_rules import SQL_ACCESS_RULES, evaluate_sql_access

            sql_decision = evaluate_sql_access(role, query_id)
            if query_id not in SQL_ACCESS_RULES:
                return _deny(f"sql_query:{query_id}", f"Unknown output table '{query_id}' rejected by PDP.")
            if not sql_decision.allowed:
                return _deny(sql_decision.resource, sql_decision.reason)
            allowed_col_set = set(sql_decision.projected_columns)

        if not columns or not set(columns).issubset(allowed_col_set):
            return _deny(
                f"table:{query_id}",
                f"Role '{role}' output table '{query_id}' contains unauthorized columns.",
            )
        for r_idx, row in enumerate(rows):
            if not isinstance(row, dict):
                return _deny(f"table:{query_id}", f"Malformed row {r_idx} in output table '{query_id}'.")
            extra_cols = set(row.keys()) - allowed_col_set
            if extra_cols:
                return _deny(
                    f"table:{query_id}",
                    f"Role '{role}' output table '{query_id}' row contains unauthorized columns: {', '.join(sorted(extra_cols))}.",
                )
            for col_name, cell_val in row.items():
                if cell_val is not None:
                    violation = _check_text_against_output_policy(role, str(cell_val), f"table:{query_id}.{col_name}")
                    if violation:
                        return _deny(f"table:{query_id}", violation)

    return PolicyDecision(
        allowed=True,
        role=role,
        action="output_check",
        resource=f"output:{role}",
        reason=f"Output validated against PDP rules for role '{role}'.",
        allowed_doc_types=allowed_docs,
        allowed_schema_relations=allowed_relations,
        projected_columns=[],
    )


def evaluate_ingestion_document(
    role_input: str,
    doc_type: str,
    source_table: str,
    *,
    ingestion_source_id: str | None = None,
) -> PolicyDecision:
    """PDP decision for ingesting a document using config column sensitivity and doc_type allowed roles."""
    _sync_rag_rules_from_config()
    cfg = get_domain_config()
    role = validate_role(role_input)

    is_user_pdf_upload = doc_type == "uploaded_pdf" and source_table == "uploaded_documents"
    if not is_user_pdf_upload:
        if cfg.name == "ecommerce_crm":
            from .crm_rules import evaluate_crm_access

            exec_decision = evaluate_crm_access(role, "rag_reindex", "execute")
            if not exec_decision.allowed:
                return PolicyDecision(
                    allowed=False,
                    role=role,
                    action="rag_ingest_doc",
                    resource=f"rag_chunks:{doc_type}:{source_table}",
                    reason=exec_decision.reason,
                    allowed_doc_types=[],
                    allowed_schema_relations=[],
                    projected_columns=[],
                )
        elif role != cfg.roles[-1]:
            return PolicyDecision(
                allowed=False,
                role=role,
                action="rag_ingest_doc",
                resource=f"rag_chunks:{doc_type}:{source_table}",
                reason=f"Role '{role}' is denied 'execute' access on 'rag_reindex'.",
                allowed_doc_types=[],
                allowed_schema_relations=[],
                projected_columns=[],
            )

    doc_cfg = cfg.doc_types.get(doc_type)
    if not doc_cfg or role not in doc_cfg.allowed_roles:
        return PolicyDecision(
            allowed=False,
            role=role,
            action="rag_ingest_doc",
            resource=f"rag_chunks:{doc_type}:{source_table}",
            reason=f"Unknown or unpermitted ingestion doc_type '{doc_type}'.",
            allowed_doc_types=[],
            allowed_schema_relations=[],
            projected_columns=[],
        )

    allowed_roles = list(doc_cfg.allowed_roles)
    lowest_role = cfg.roles[0]

    # Resolve column sensitivities & allowed roles from the active domain config
    src_cfg = next((s for s in cfg.ingestion_sources if ingestion_source_id and s.id == ingestion_source_id), None)
    if src_cfg is not None:
        if src_cfg.doc_type != doc_type:
            return PolicyDecision(
                allowed=False,
                role=role,
                action="rag_ingest_doc",
                resource=f"rag_chunks:{doc_type}:{source_table}",
                reason=f"Ingestion source '{src_cfg.id}' is bound to doc_type '{src_cfg.doc_type}', not '{doc_type}'.",
                allowed_doc_types=[],
                allowed_schema_relations=[],
                projected_columns=[],
            )
        # Check every column projected by this ingestion source (skip static governance docs)
        if not src_cfg.static_documents:
            for tbl_name, col_names in src_cfg.tables_used.items():
                tbl_cfg = cfg.tables[tbl_name]
                for col_name in col_names:
                    col_cfg = tbl_cfg.columns[col_name]
                    if not set(allowed_roles).issubset(set(col_cfg.allowed_roles)):
                        return PolicyDecision(
                            allowed=False,
                            role=role,
                            action="rag_ingest_doc",
                            resource=f"rag_chunks:{doc_type}:{source_table}",
                            reason=(
                                f"PDP blocked ingestion: column '{tbl_name}.{col_name}' "
                                f"(sensitivity={col_cfg.sensitivity}, allowed_roles={list(col_cfg.allowed_roles)}) "
                                f"cannot enter doc_type '{doc_type}' (allowed_roles={allowed_roles})."
                            ),
                            allowed_doc_types=[],
                            allowed_schema_relations=[],
                            projected_columns=[],
                        )
    else:
        # Ad-hoc / untagged document check against source_table column sensitivities in domain config
        table_tokens = [tok.strip() for tok in (source_table or "").split("+") if tok.strip()]
        for tbl_name in table_tokens:
            tbl_cfg = cfg.tables.get(tbl_name)
            if not tbl_cfg:
                continue
            union_roles: set[str] = set()
            has_restricted_sens = False
            for col_cfg in tbl_cfg.columns.values():
                union_roles.update(col_cfg.allowed_roles)
                if col_cfg.sensitivity in RESTRICTED_INGESTION_SENSITIVITIES:
                    has_restricted_sens = True
            disallowed_for_table = set(allowed_roles) - union_roles
            if has_restricted_sens and disallowed_for_table:
                return PolicyDecision(
                    allowed=False,
                    role=role,
                    action="rag_ingest_doc",
                    resource=f"rag_chunks:{doc_type}:{source_table}",
                    reason=(
                        f"PDP blocked ingestion: table '{tbl_name}' contains restricted columns not accessible to "
                        f"roles {sorted(disallowed_for_table)} in doc_type '{doc_type}'."
                    ),
                    allowed_doc_types=[],
                    allowed_schema_relations=[],
                    projected_columns=[],
                )
            # Also prevent lowest role from receiving tables whose sensitive/PII/financial nature excludes lowest role
            if lowest_role in allowed_roles and lowest_role not in union_roles:
                return PolicyDecision(
                    allowed=False,
                    role=role,
                    action="rag_ingest_doc",
                    resource=f"rag_chunks:{doc_type}:{source_table}",
                    reason=(
                        f"PDP blocked ingestion: restricted source '{tbl_name}' "
                        f"cannot use lowest-privilege doc_type '{doc_type}'."
                    ),
                    allowed_doc_types=[],
                    allowed_schema_relations=[],
                    projected_columns=[],
                )

    return PolicyDecision(
        allowed=True,
        role=role,
        action="rag_ingest_doc",
        resource=f"rag_chunks:{doc_type}:{source_table}",
        reason=f"Authorized ingestion for doc_type='{doc_type}' (allowed_roles={','.join(allowed_roles)}).",
        allowed_doc_types=[doc_type],
        allowed_schema_relations=list(SCHEMA_RELATIONS_BY_ROLE[role]),
        projected_columns=[],
    )
