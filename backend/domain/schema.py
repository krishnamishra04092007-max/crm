"""Strict dataclasses and load-time validation for domain RBAC + query + ingestion configs."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

ALLOWED_COLUMN_TYPES: frozenset[str] = frozenset({"integer", "number", "text", "date", "boolean"})
ALLOWED_SENSITIVITIES: frozenset[str] = frozenset(
    {"public", "internal", "restricted_analytics", "pii", "financial", "audit"}
)
ALLOWED_DOC_SENSITIVITIES: frozenset[str] = frozenset(
    {"public", "role_filtered", "internal_ops", "restricted_analytics", "restricted_pii", "restricted_financial"}
)
RESTRICTED_INGESTION_SENSITIVITIES: frozenset[str] = frozenset(
    {"internal", "restricted_analytics", "pii", "financial", "audit"}
)


class DomainConfigError(ValueError):
    """Raised when a domain configuration file fails schema or cross-reference validation."""


@dataclass(frozen=True)
class RoleConfig:
    name: str
    title: str
    short_badge: str
    summary: str
    allowed_resources: tuple[str, ...]
    denied_resources: tuple[str, ...]
    display_id: str
    avatar_initials: str
    operator_ids: tuple[str, ...]
    pin_env: str
    allowed_doc_types: tuple[str, ...]
    allowed_schema_relations: tuple[str, ...]
    allow_unmasked_pii: bool = False
    allow_domain_masked_email: bool = False

    def to_profile_dict(self) -> dict[str, Any]:
        return {
            "role": self.name,
            "title": self.title,
            "short_badge": self.short_badge,
            "summary": self.summary,
            "allowed_resources": list(self.allowed_resources),
            "denied_resources": list(self.denied_resources),
            "display_id": self.display_id,
            "avatar_initials": self.avatar_initials,
        }


@dataclass(frozen=True)
class ColumnConfig:
    name: str
    type: str
    sensitivity: str
    allowed_roles: tuple[str, ...]


@dataclass(frozen=True)
class TableConfig:
    name: str
    description: str
    columns: dict[str, ColumnConfig]


@dataclass(frozen=True)
class MetricConfig:
    name: str
    table: str
    value: str
    time: str
    dimension: str
    description: str = ""


@dataclass(frozen=True)
class DocTypeConfig:
    name: str
    sensitivity: str
    allowed_roles: tuple[str, ...]


@dataclass(frozen=True)
class CategoryDimensionConfig:
    name: str
    table: str
    column: str
    description: str = ""
    values: tuple[str, ...] = ()
    synonyms: dict[str, tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class TopicRuleConfig:
    pattern: str
    reason: str
    compiled: re.Pattern[str]


@dataclass(frozen=True)
class SqlTemplateConfig:
    query_id: str
    title: str
    description: str
    resource: str
    from_clause: str
    where_clause: str
    order_by: str
    default_limit: int
    columns_by_role: dict[str, tuple[str, ...]]
    column_expressions: dict[str, str]
    role_expression_overrides: dict[str, dict[str, str]]
    routing_keywords: tuple[str, ...]
    routing_pattern: str = ""
    routing_priority: int = 100
    group_by: str = ""
    outer_order_by: str = ""
    time_column: str = ""
    filter_column: str = ""
    category_dimension: str = ""


@dataclass(frozen=True)
class IngestionSourceConfig:
    id: str
    doc_type: str
    source_table: str
    tables_used: dict[str, tuple[str, ...]] = field(default_factory=dict)
    from_clause: str = ""
    where_clause: str = ""
    group_by: str = ""
    order_by: str = ""
    limit: int | None = None
    select_fields: dict[str, str] = field(default_factory=dict)
    doc_key_template: str = ""
    content_template: str = ""
    metadata_fields: dict[str, str] = field(default_factory=dict)
    format_fields: dict[str, str] = field(default_factory=dict)
    margin_percent_expr: dict[str, str] | None = None
    static_documents: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class ForecastMetricConfig:
    id: str
    label: str
    sql_template: str
    value_column: str
    time_column: str
    filter_dimension: str = ""
    aliases: tuple[str, ...] = ()
    allowed_roles: tuple[str, ...] = ()


@dataclass(frozen=True)
class DomainConfig:
    name: str
    description: str
    roles: tuple[str, ...]
    role_configs: dict[str, RoleConfig]
    tables: dict[str, TableConfig]
    metrics: dict[str, MetricConfig]
    doc_types: dict[str, DocTypeConfig]
    category_dimensions: dict[str, CategoryDimensionConfig]
    restricted_topic_rules: dict[str, tuple[TopicRuleConfig, ...]]
    output_restricted_rules: dict[str, tuple[TopicRuleConfig, ...]]
    synonyms: dict[str, tuple[str, ...]]
    sql_templates: dict[str, SqlTemplateConfig]
    ingestion_sources: tuple[IngestionSourceConfig, ...]
    crm_output_table_rules: dict[str, tuple[str, str, tuple[str, ...]]] = field(default_factory=dict)
    forecast_metrics: dict[str, ForecastMetricConfig] = field(default_factory=dict)


def _require_mapping(val: Any, ctx: str) -> dict[str, Any]:
    if not isinstance(val, dict):
        raise DomainConfigError(f"Expected mapping for {ctx}, got {type(val).__name__}.")
    return val


def _require_non_empty_str(val: Any, ctx: str) -> str:
    if not isinstance(val, str) or not val.strip():
        raise DomainConfigError(f"Expected non-empty string for {ctx}.")
    return val.strip()


def _require_str_tuple(val: Any, ctx: str, *, allow_empty: bool = True) -> tuple[str, ...]:
    if val is None:
        if allow_empty:
            return ()
        raise DomainConfigError(f"Expected non-empty list for {ctx}.")
    if not isinstance(val, (list, tuple)):
        raise DomainConfigError(f"Expected list for {ctx}, got {type(val).__name__}.")
    items = [_require_non_empty_str(item, f"{ctx}[{idx}]") for idx, item in enumerate(val)]
    if not allow_empty and not items:
        raise DomainConfigError(f"Expected non-empty list for {ctx}.")
    return tuple(items)


def _compile_rule_list(raw_rules: Any, role_set: set[str], ctx: str) -> dict[str, tuple[TopicRuleConfig, ...]]:
    rules_map = _require_mapping(raw_rules or {}, ctx)
    out: dict[str, list[TopicRuleConfig]] = {r: [] for r in role_set}
    for role_name, entries in rules_map.items():
        if role_name not in role_set:
            raise DomainConfigError(f"Unknown role '{role_name}' in {ctx}.")
        if not isinstance(entries, list):
            raise DomainConfigError(f"Expected list for {ctx}.{role_name}.")
        for idx, entry in enumerate(entries):
            e_map = _require_mapping(entry, f"{ctx}.{role_name}[{idx}]")
            reason = _require_non_empty_str(e_map.get("reason"), f"{ctx}.{role_name}[{idx}].reason")
            pattern = e_map.get("pattern")
            keywords = e_map.get("keywords")
            if pattern:
                pat_str = _require_non_empty_str(pattern, f"{ctx}.{role_name}[{idx}].pattern")
            elif keywords:
                kw_tuple = _require_str_tuple(keywords, f"{ctx}.{role_name}[{idx}].keywords", allow_empty=False)
                pat_str = r"\b(" + "|".join(re.escape(k) for k in kw_tuple) + r")\b"
            else:
                raise DomainConfigError(f"Rule {ctx}.{role_name}[{idx}] must define 'pattern' or 'keywords'.")
            try:
                compiled = re.compile(pat_str, re.I)
            except re.error as exc:
                raise DomainConfigError(f"Invalid regex in {ctx}.{role_name}[{idx}]: {exc}") from exc
            out[role_name].append(TopicRuleConfig(pattern=pat_str, reason=reason, compiled=compiled))
    return {r: tuple(v) for r, v in out.items()}


def parse_domain_config(raw: Any) -> DomainConfig:
    """Validate raw parsed YAML/JSON domain specification and return immutable DomainConfig."""
    root = _require_mapping(raw, "domain config root")
    name = _require_non_empty_str(root.get("name"), "name")
    description = str(root.get("description") or "").strip()

    # 1. Roles (ordered lowest -> highest privilege)
    raw_roles = root.get("roles")
    if not isinstance(raw_roles, list) or not raw_roles:
        raise DomainConfigError("Domain config must define a non-empty 'roles' list ordered lowest to highest.")

    role_names: list[str] = []
    role_configs_raw: dict[str, dict[str, Any]] = {}
    for idx, item in enumerate(raw_roles):
        r_map = _require_mapping(item, f"roles[{idx}]")
        r_name = _require_non_empty_str(r_map.get("name"), f"roles[{idx}].name").lower()
        if r_name in role_configs_raw:
            raise DomainConfigError(f"Duplicate role '{r_name}' in roles.")
        role_names.append(r_name)
        role_configs_raw[r_name] = r_map

    roles_tuple = tuple(role_names)
    role_set = set(roles_tuple)

    # 2. Doc Types
    raw_doc_types = _require_mapping(root.get("doc_types"), "doc_types")
    if not raw_doc_types:
        raise DomainConfigError("Domain config must define at least one entry in 'doc_types'.")
    doc_types: dict[str, DocTypeConfig] = {}
    for dt_name, dt_val in raw_doc_types.items():
        dt_key = _require_non_empty_str(dt_name, "doc_types key")
        dt_map = _require_mapping(dt_val, f"doc_types.{dt_key}")
        sensitivity = _require_non_empty_str(dt_map.get("sensitivity"), f"doc_types.{dt_key}.sensitivity")
        if sensitivity not in ALLOWED_DOC_SENSITIVITIES:
            raise DomainConfigError(
                f"Invalid doc_type sensitivity '{sensitivity}' in doc_types.{dt_key}. "
                f"Expected one of: {', '.join(sorted(ALLOWED_DOC_SENSITIVITIES))}"
            )
        allowed_roles = _require_str_tuple(
            dt_map.get("allowed_roles"), f"doc_types.{dt_key}.allowed_roles", allow_empty=False
        )
        for r in allowed_roles:
            if r not in role_set:
                raise DomainConfigError(f"Unknown role '{r}' in doc_types.{dt_key}.allowed_roles.")
        doc_types[dt_key] = DocTypeConfig(name=dt_key, sensitivity=sensitivity, allowed_roles=allowed_roles)

    # 3. Complete RoleConfigs & validate allowed_doc_types
    role_configs: dict[str, RoleConfig] = {}
    for r_name in roles_tuple:
        r_map = role_configs_raw[r_name]
        allowed_docs = _require_str_tuple(r_map.get("allowed_doc_types"), f"roles.{r_name}.allowed_doc_types")
        for dt in allowed_docs:
            if dt not in doc_types:
                raise DomainConfigError(f"Unknown doc_type '{dt}' in roles.{r_name}.allowed_doc_types.")
            if r_name not in doc_types[dt].allowed_roles:
                raise DomainConfigError(
                    f"Role '{r_name}' lists doc_type '{dt}', but doc_types.{dt}.allowed_roles excludes '{r_name}'."
                )
        for dt_name, dt_cfg in doc_types.items():
            if r_name in dt_cfg.allowed_roles and dt_name not in allowed_docs:
                raise DomainConfigError(
                    f"doc_types.{dt_name}.allowed_roles includes '{r_name}', but roles.{r_name}.allowed_doc_types omits it."
                )
        role_configs[r_name] = RoleConfig(
            name=r_name,
            title=_require_non_empty_str(r_map.get("title"), f"roles.{r_name}.title"),
            short_badge=_require_non_empty_str(r_map.get("short_badge"), f"roles.{r_name}.short_badge"),
            summary=_require_non_empty_str(r_map.get("summary"), f"roles.{r_name}.summary"),
            allowed_resources=_require_str_tuple(r_map.get("allowed_resources"), f"roles.{r_name}.allowed_resources"),
            denied_resources=_require_str_tuple(r_map.get("denied_resources"), f"roles.{r_name}.denied_resources"),
            display_id=_require_non_empty_str(r_map.get("display_id"), f"roles.{r_name}.display_id"),
            avatar_initials=_require_non_empty_str(
                r_map.get("avatar_initials"), f"roles.{r_name}.avatar_initials"
            ),
            operator_ids=_require_str_tuple(
                r_map.get("operator_ids"), f"roles.{r_name}.operator_ids", allow_empty=False
            ),
            pin_env=_require_non_empty_str(r_map.get("pin_env"), f"roles.{r_name}.pin_env"),
            allowed_doc_types=allowed_docs,
            allowed_schema_relations=_require_str_tuple(
                r_map.get("allowed_schema_relations"), f"roles.{r_name}.allowed_schema_relations"
            ),
            allow_unmasked_pii=bool(r_map.get("allow_unmasked_pii", False)),
            allow_domain_masked_email=bool(r_map.get("allow_domain_masked_email", False)),
        )

    # 4. Tables & Columns
    raw_tables = _require_mapping(root.get("tables"), "tables")
    if not raw_tables:
        raise DomainConfigError("Domain config must define at least one entry in 'tables'.")
    tables: dict[str, TableConfig] = {}
    for tbl_name, tbl_val in raw_tables.items():
        t_key = _require_non_empty_str(tbl_name, "tables key")
        t_map = _require_mapping(tbl_val, f"tables.{t_key}")
        raw_cols = _require_mapping(t_map.get("columns"), f"tables.{t_key}.columns")
        if not raw_cols:
            raise DomainConfigError(f"tables.{t_key}.columns must define at least one column.")
        cols: dict[str, ColumnConfig] = {}
        for col_name, col_val in raw_cols.items():
            c_key = _require_non_empty_str(col_name, f"tables.{t_key}.columns key")
            c_map = _require_mapping(col_val, f"tables.{t_key}.columns.{c_key}")
            c_type = _require_non_empty_str(c_map.get("type"), f"tables.{t_key}.columns.{c_key}.type")
            if c_type not in ALLOWED_COLUMN_TYPES:
                raise DomainConfigError(
                    f"Unknown column type '{c_type}' on {t_key}.{c_key}. "
                    f"Expected one of: {', '.join(sorted(ALLOWED_COLUMN_TYPES))}"
                )
            sens = _require_non_empty_str(
                c_map.get("sensitivity"), f"tables.{t_key}.columns.{c_key}.sensitivity"
            )
            if sens not in ALLOWED_SENSITIVITIES:
                raise DomainConfigError(
                    f"Unknown column sensitivity '{sens}' on {t_key}.{c_key}. "
                    f"Expected one of: {', '.join(sorted(ALLOWED_SENSITIVITIES))}"
                )
            col_roles = _require_str_tuple(
                c_map.get("allowed_roles"), f"tables.{t_key}.columns.{c_key}.allowed_roles", allow_empty=False
            )
            for r in col_roles:
                if r not in role_set:
                    raise DomainConfigError(f"Unknown role '{r}' in {t_key}.{c_key}.allowed_roles.")
            cols[c_key] = ColumnConfig(name=c_key, type=c_type, sensitivity=sens, allowed_roles=col_roles)
        tables[t_key] = TableConfig(
            name=t_key,
            description=str(t_map.get("description") or "").strip(),
            columns=cols,
        )

    # 5. Metrics
    raw_metrics = _require_mapping(root.get("metrics") or {}, "metrics")
    metrics: dict[str, MetricConfig] = {}
    for m_name, m_val in raw_metrics.items():
        m_key = _require_non_empty_str(m_name, "metrics key")
        m_map = _require_mapping(m_val, f"metrics.{m_key}")
        tbl = _require_non_empty_str(m_map.get("table"), f"metrics.{m_key}.table")
        if tbl not in tables:
            raise DomainConfigError(f"Unknown table '{tbl}' in metrics.{m_key}.table.")
        val_col = _require_non_empty_str(m_map.get("value"), f"metrics.{m_key}.value")
        time_col = _require_non_empty_str(m_map.get("time"), f"metrics.{m_key}.time")
        dim_col = _require_non_empty_str(m_map.get("dimension"), f"metrics.{m_key}.dimension")
        for ref_name, ref_col in (("value", val_col), ("time", time_col), ("dimension", dim_col)):
            if ref_col not in tables[tbl].columns:
                raise DomainConfigError(
                    f"Unknown column '{ref_col}' on table '{tbl}' in metrics.{m_key}.{ref_name}."
                )
        metrics[m_key] = MetricConfig(
            name=m_key,
            table=tbl,
            value=val_col,
            time=time_col,
            dimension=dim_col,
            description=str(m_map.get("description") or "").strip(),
        )

    # 6. Category Dimensions
    raw_dims = _require_mapping(root.get("category_dimensions") or {}, "category_dimensions")
    category_dimensions: dict[str, CategoryDimensionConfig] = {}
    for d_name, d_val in raw_dims.items():
        d_key = _require_non_empty_str(d_name, "category_dimensions key")
        d_map = _require_mapping(d_val, f"category_dimensions.{d_key}")
        tbl = _require_non_empty_str(d_map.get("table"), f"category_dimensions.{d_key}.table")
        if tbl not in tables:
            raise DomainConfigError(f"Unknown table '{tbl}' in category_dimensions.{d_key}.table.")
        col = _require_non_empty_str(d_map.get("column"), f"category_dimensions.{d_key}.column")
        if col not in tables[tbl].columns:
            raise DomainConfigError(
                f"Unknown column '{col}' on table '{tbl}' in category_dimensions.{d_key}.column."
            )
        fixed_values = _require_str_tuple(d_map.get("values"), f"category_dimensions.{d_key}.values")
        dim_synonyms_raw = _require_mapping(
            d_map.get("synonyms") or {}, f"category_dimensions.{d_key}.synonyms"
        )
        dim_synonyms: dict[str, tuple[str, ...]] = {}
        for cat_val, syn_list in dim_synonyms_raw.items():
            c_val = _require_non_empty_str(cat_val, f"category_dimensions.{d_key}.synonyms key")
            if fixed_values and c_val not in fixed_values:
                raise DomainConfigError(
                    f"Unknown category '{c_val}' in category_dimensions.{d_key}.synonyms "
                    f"(expected one of: {', '.join(fixed_values)})."
                )
            dim_synonyms[c_val] = _require_str_tuple(
                syn_list, f"category_dimensions.{d_key}.synonyms.{c_val}", allow_empty=False
            )
        category_dimensions[d_key] = CategoryDimensionConfig(
            name=d_key,
            table=tbl,
            column=col,
            description=str(d_map.get("description") or "").strip(),
            values=fixed_values,
            synonyms=dim_synonyms,
        )

    # 7. Restricted-Topic & Output-Restricted Rules
    restricted_topic_rules = _compile_rule_list(root.get("restricted_topic_rules"), role_set, "restricted_topic_rules")
    output_restricted_rules = _compile_rule_list(
        root.get("output_restricted_rules"), role_set, "output_restricted_rules"
    )

    # 8. Synonyms
    raw_synonyms = _require_mapping(root.get("synonyms") or {}, "synonyms")
    synonyms: dict[str, tuple[str, ...]] = {}
    for canonical, aliases in raw_synonyms.items():
        c_key = _require_non_empty_str(canonical, "synonyms key")
        synonyms[c_key] = _require_str_tuple(aliases, f"synonyms.{c_key}", allow_empty=False)

    # 9. SQL Templates
    raw_sql = _require_mapping(root.get("sql_templates"), "sql_templates")
    if not raw_sql:
        raise DomainConfigError("Domain config must define at least one entry in 'sql_templates'.")
    sql_templates: dict[str, SqlTemplateConfig] = {}
    for qid, q_val in raw_sql.items():
        q_key = _require_non_empty_str(qid, "sql_templates key")
        q_map = _require_mapping(q_val, f"sql_templates.{q_key}")
        col_exprs_raw = _require_mapping(q_map.get("column_expressions"), f"sql_templates.{q_key}.column_expressions")
        if not col_exprs_raw:
            raise DomainConfigError(f"sql_templates.{q_key}.column_expressions cannot be empty.")
        col_exprs: dict[str, str] = {
            _require_non_empty_str(k, f"sql_templates.{q_key}.column_expressions key"): _require_non_empty_str(
                v, f"sql_templates.{q_key}.column_expressions.{k}"
            )
            for k, v in col_exprs_raw.items()
        }

        cols_by_role_raw = _require_mapping(q_map.get("columns_by_role"), f"sql_templates.{q_key}.columns_by_role")
        cols_by_role: dict[str, tuple[str, ...]] = {}
        for r_name, col_list in cols_by_role_raw.items():
            if r_name not in role_set:
                raise DomainConfigError(f"Unknown role '{r_name}' in sql_templates.{q_key}.columns_by_role.")
            c_tuple = _require_str_tuple(col_list, f"sql_templates.{q_key}.columns_by_role.{r_name}", allow_empty=False)
            for c_alias in c_tuple:
                if c_alias not in col_exprs:
                    raise DomainConfigError(
                        f"Unknown column alias '{c_alias}' for role '{r_name}' in sql_templates.{q_key}."
                    )
            cols_by_role[r_name] = c_tuple

        overrides_raw = _require_mapping(
            q_map.get("role_expression_overrides") or {}, f"sql_templates.{q_key}.role_expression_overrides"
        )
        role_overrides: dict[str, dict[str, str]] = {}
        for r_name, ov_map_raw in overrides_raw.items():
            if r_name not in role_set:
                raise DomainConfigError(f"Unknown role '{r_name}' in sql_templates.{q_key}.role_expression_overrides.")
            ov_map = _require_mapping(ov_map_raw, f"sql_templates.{q_key}.role_expression_overrides.{r_name}")
            clean_ov: dict[str, str] = {}
            for c_alias, expr in ov_map.items():
                if c_alias not in col_exprs:
                    raise DomainConfigError(
                        f"Unknown override column '{c_alias}' in sql_templates.{q_key}.role_expression_overrides.{r_name}."
                    )
                clean_ov[c_alias] = _require_non_empty_str(
                    expr, f"sql_templates.{q_key}.role_expression_overrides.{r_name}.{c_alias}"
                )
            role_overrides[r_name] = clean_ov

        routing_pat = str(q_map.get("routing_pattern") or "").strip()
        if routing_pat:
            try:
                re.compile(routing_pat, re.I)
            except re.error as exc:
                raise DomainConfigError(f"Invalid routing_pattern in sql_templates.{q_key}: {exc}") from exc

        default_limit = int(q_map.get("default_limit") or 25)
        if default_limit <= 0:
            raise DomainConfigError(f"sql_templates.{q_key}.default_limit must be positive.")

        cat_dim = str(q_map.get("category_dimension") or "").strip()
        if cat_dim and cat_dim not in category_dimensions:
            raise DomainConfigError(f"Unknown category_dimension '{cat_dim}' in sql_templates.{q_key}.")
        filter_col = str(q_map.get("filter_column") or "").strip()
        if filter_col and filter_col not in col_exprs:
            raise DomainConfigError(f"Unknown filter_column '{filter_col}' in sql_templates.{q_key}.")
        time_col = str(q_map.get("time_column") or "").strip()
        if time_col and time_col not in col_exprs:
            raise DomainConfigError(f"Unknown time_column '{time_col}' in sql_templates.{q_key}.")

        sql_templates[q_key] = SqlTemplateConfig(
            query_id=q_key,
            title=_require_non_empty_str(q_map.get("title"), f"sql_templates.{q_key}.title"),
            description=_require_non_empty_str(q_map.get("description"), f"sql_templates.{q_key}.description"),
            resource=_require_non_empty_str(q_map.get("resource"), f"sql_templates.{q_key}.resource"),
            from_clause=_require_non_empty_str(q_map.get("from_clause"), f"sql_templates.{q_key}.from_clause"),
            where_clause=str(q_map.get("where_clause") or "").strip(),
            order_by=_require_non_empty_str(q_map.get("order_by"), f"sql_templates.{q_key}.order_by"),
            default_limit=default_limit,
            columns_by_role=cols_by_role,
            column_expressions=col_exprs,
            role_expression_overrides=role_overrides,
            routing_keywords=_require_str_tuple(
                q_map.get("routing_keywords"), f"sql_templates.{q_key}.routing_keywords"
            ),
            routing_pattern=routing_pat,
            routing_priority=int(q_map.get("routing_priority", 100)),
            group_by=str(q_map.get("group_by") or "").strip(),
            outer_order_by=str(q_map.get("outer_order_by") or "").strip(),
            time_column=time_col,
            filter_column=filter_col,
            category_dimension=cat_dim,
        )

    # 10. Ingestion Sources
    raw_ingestion = root.get("ingestion_sources") or []
    if not isinstance(raw_ingestion, list):
        raise DomainConfigError("Expected list for 'ingestion_sources'.")
    ingestion_sources: list[IngestionSourceConfig] = []
    seen_ing_ids: set[str] = set()
    for idx, src_val in enumerate(raw_ingestion):
        s_map = _require_mapping(src_val, f"ingestion_sources[{idx}]")
        s_id = _require_non_empty_str(s_map.get("id"), f"ingestion_sources[{idx}].id")
        if s_id in seen_ing_ids:
            raise DomainConfigError(f"Duplicate ingestion source id '{s_id}'.")
        seen_ing_ids.add(s_id)

        dt = _require_non_empty_str(s_map.get("doc_type"), f"ingestion_sources[{idx}].doc_type")
        if dt not in doc_types:
            raise DomainConfigError(f"Unknown doc_type '{dt}' in ingestion_sources.{s_id}.")
        source_table = _require_non_empty_str(
            s_map.get("source_table"), f"ingestion_sources[{idx}].source_table"
        )

        tables_used_raw = _require_mapping(
            s_map.get("tables_used") or {}, f"ingestion_sources[{idx}].tables_used"
        )
        tables_used: dict[str, tuple[str, ...]] = {}
        for t_name, col_list in tables_used_raw.items():
            if t_name not in tables:
                raise DomainConfigError(f"Unknown table '{t_name}' in ingestion_sources.{s_id}.tables_used.")
            c_tuple = _require_str_tuple(col_list, f"ingestion_sources.{s_id}.tables_used.{t_name}", allow_empty=False)
            for col in c_tuple:
                if col not in tables[t_name].columns:
                    raise DomainConfigError(
                        f"Unknown column '{col}' on table '{t_name}' in ingestion_sources.{s_id}.tables_used."
                    )
            tables_used[t_name] = c_tuple

        static_docs_raw = s_map.get("static_documents") or []
        if not isinstance(static_docs_raw, list):
            raise DomainConfigError(f"ingestion_sources.{s_id}.static_documents must be a list.")

        limit_val = s_map.get("limit")
        if limit_val is not None:
            limit_val = int(limit_val)
            if limit_val <= 0:
                raise DomainConfigError(f"ingestion_sources.{s_id}.limit must be positive.")

        select_fields = {
            _require_non_empty_str(k, f"ingestion_sources.{s_id}.select_fields key"): _require_non_empty_str(
                v, f"ingestion_sources.{s_id}.select_fields.{k}"
            )
            for k, v in _require_mapping(
                s_map.get("select_fields") or {}, f"ingestion_sources.{s_id}.select_fields"
            ).items()
        }
        metadata_fields = {
            _require_non_empty_str(k, f"ingestion_sources.{s_id}.metadata_fields key"): _require_non_empty_str(
                v, f"ingestion_sources.{s_id}.metadata_fields.{k}"
            )
            for k, v in _require_mapping(
                s_map.get("metadata_fields") or {}, f"ingestion_sources.{s_id}.metadata_fields"
            ).items()
        }
        format_fields = {
            _require_non_empty_str(k, f"ingestion_sources.{s_id}.format_fields key"): _require_non_empty_str(
                v, f"ingestion_sources.{s_id}.format_fields.{k}"
            )
            for k, v in _require_mapping(
                s_map.get("format_fields") or {}, f"ingestion_sources.{s_id}.format_fields"
            ).items()
        }

        if not static_docs_raw:
            _require_non_empty_str(s_map.get("from_clause"), f"ingestion_sources.{s_id}.from_clause")
            _require_non_empty_str(s_map.get("doc_key_template"), f"ingestion_sources.{s_id}.doc_key_template")
            _require_non_empty_str(s_map.get("content_template"), f"ingestion_sources.{s_id}.content_template")
            if not select_fields:
                raise DomainConfigError(f"ingestion_sources.{s_id}.select_fields cannot be empty.")

        margin_pct_expr = s_map.get("margin_percent_expr")
        if margin_pct_expr is not None:
            m_map = _require_mapping(margin_pct_expr, f"ingestion_sources.{s_id}.margin_percent_expr")
            margin_pct_expr = {
                "base": _require_non_empty_str(m_map.get("base"), "margin_percent_expr.base"),
                "cost": _require_non_empty_str(m_map.get("cost"), "margin_percent_expr.cost"),
            }

        ingestion_sources.append(
            IngestionSourceConfig(
                id=s_id,
                doc_type=dt,
                source_table=source_table,
                tables_used=tables_used,
                from_clause=str(s_map.get("from_clause") or "").strip(),
                where_clause=str(s_map.get("where_clause") or "").strip(),
                group_by=str(s_map.get("group_by") or "").strip(),
                order_by=str(s_map.get("order_by") or "").strip(),
                limit=limit_val,
                select_fields=select_fields,
                doc_key_template=str(s_map.get("doc_key_template") or "").strip(),
                content_template=str(s_map.get("content_template") or "").strip(),
                metadata_fields=metadata_fields,
                format_fields=format_fields,
                margin_percent_expr=margin_pct_expr,
                static_documents=tuple(dict(d) for d in static_docs_raw),
            )
        )

    # 11. Optional CRM output table schemas
    crm_tbl_raw = _require_mapping(root.get("crm_output_table_rules") or {}, "crm_output_table_rules")
    crm_output_table_rules: dict[str, tuple[str, str, tuple[str, ...]]] = {}
    for qid, spec in crm_tbl_raw.items():
        s_map = _require_mapping(spec, f"crm_output_table_rules.{qid}")
        crm_output_table_rules[_require_non_empty_str(qid, "crm_output_table_rules key")] = (
            _require_non_empty_str(s_map.get("resource"), f"crm_output_table_rules.{qid}.resource"),
            _require_non_empty_str(s_map.get("action"), f"crm_output_table_rules.{qid}.action"),
            _require_str_tuple(s_map.get("columns"), f"crm_output_table_rules.{qid}.columns", allow_empty=False),
        )

    # 12. Optional Forecast Metrics
    raw_fm = root.get("forecast_metrics")
    forecast_metrics: dict[str, ForecastMetricConfig] = {}
    if raw_fm is not None:
        if isinstance(raw_fm, dict):
            fm_items = [
                (_require_non_empty_str(k, "forecast_metrics key"), _require_mapping(v, f"forecast_metrics.{k}"))
                for k, v in raw_fm.items()
            ]
        elif isinstance(raw_fm, list):
            fm_items = []
            for idx, item in enumerate(raw_fm):
                m_map = _require_mapping(item, f"forecast_metrics[{idx}]")
                m_id = _require_non_empty_str(m_map.get("id"), f"forecast_metrics[{idx}].id")
                fm_items.append((m_id, m_map))
        else:
            raise DomainConfigError(f"Expected mapping or list for forecast_metrics, got {type(raw_fm).__name__}.")

        for fm_id, fm_map in fm_items:
            if fm_id in forecast_metrics:
                raise DomainConfigError(f"Duplicate forecast_metrics id '{fm_id}'.")
            label = _require_non_empty_str(fm_map.get("label"), f"forecast_metrics.{fm_id}.label")
            tmpl_id = _require_non_empty_str(fm_map.get("sql_template"), f"forecast_metrics.{fm_id}.sql_template")
            if tmpl_id not in sql_templates:
                raise DomainConfigError(
                    f"Unknown sql_template '{tmpl_id}' in forecast_metrics.{fm_id}.sql_template."
                )
            tmpl = sql_templates[tmpl_id]
            val_col = _require_non_empty_str(fm_map.get("value_column"), f"forecast_metrics.{fm_id}.value_column")
            if val_col not in tmpl.column_expressions:
                raise DomainConfigError(
                    f"Unknown value_column '{val_col}' on sql_template '{tmpl_id}' in forecast_metrics.{fm_id}."
                )
            t_col = _require_non_empty_str(fm_map.get("time_column"), f"forecast_metrics.{fm_id}.time_column")
            if t_col not in tmpl.column_expressions:
                raise DomainConfigError(
                    f"Unknown time_column '{t_col}' on sql_template '{tmpl_id}' in forecast_metrics.{fm_id}."
                )
            f_dim = str(fm_map.get("filter_dimension") or "").strip()
            if f_dim and f_dim not in category_dimensions:
                raise DomainConfigError(
                    f"Unknown filter_dimension '{f_dim}' in forecast_metrics.{fm_id}."
                )
            aliases = _require_str_tuple(fm_map.get("aliases"), f"forecast_metrics.{fm_id}.aliases")
            raw_allowed = fm_map.get("allowed_roles")
            if raw_allowed is not None:
                allowed_roles = _require_str_tuple(
                    raw_allowed, f"forecast_metrics.{fm_id}.allowed_roles", allow_empty=False
                )
                for r_name in allowed_roles:
                    if r_name not in role_set:
                        raise DomainConfigError(
                            f"Unknown role '{r_name}' in forecast_metrics.{fm_id}.allowed_roles."
                        )
                    role_cols = tmpl.columns_by_role.get(r_name, ())
                    if val_col not in role_cols:
                        raise DomainConfigError(
                            f"Role '{r_name}' in forecast_metrics.{fm_id}.allowed_roles cannot access "
                            f"value_column '{val_col}' in sql_template '{tmpl_id}'."
                        )
                    if t_col not in role_cols:
                        raise DomainConfigError(
                            f"Role '{r_name}' in forecast_metrics.{fm_id}.allowed_roles cannot access "
                            f"time_column '{t_col}' in sql_template '{tmpl_id}'."
                        )
            else:
                allowed_roles = tuple(
                    r_name
                    for r_name in roles_tuple
                    if val_col in tmpl.columns_by_role.get(r_name, ())
                    and t_col in tmpl.columns_by_role.get(r_name, ())
                )
                if not allowed_roles:
                    raise DomainConfigError(
                        f"No role in sql_template '{tmpl_id}' can access both '{val_col}' and '{t_col}' "
                        f"for forecast_metrics.{fm_id}."
                    )

            forecast_metrics[fm_id] = ForecastMetricConfig(
                id=fm_id,
                label=label,
                sql_template=tmpl_id,
                value_column=val_col,
                time_column=t_col,
                filter_dimension=f_dim,
                aliases=aliases,
                allowed_roles=allowed_roles,
            )

    return DomainConfig(
        name=name,
        description=description,
        roles=roles_tuple,
        role_configs=role_configs,
        tables=tables,
        metrics=metrics,
        doc_types=doc_types,
        category_dimensions=category_dimensions,
        restricted_topic_rules=restricted_topic_rules,
        output_restricted_rules=output_restricted_rules,
        synonyms=synonyms,
        sql_templates=sql_templates,
        ingestion_sources=tuple(ingestion_sources),
        crm_output_table_rules=crm_output_table_rules,
        forecast_metrics=forecast_metrics,
    )
