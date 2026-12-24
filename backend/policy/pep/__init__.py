"""Policy Enforcement Point (PEP) package."""
from .ingestion import (
    authorize_ingestion,
    authorize_pdf_upload,
    enforce_ingestion_documents,
    tag_document_access,
)
from .output import enforce_output_policy
from .input import enforce_crm_access, enforce_rag_search, enforce_sql_query, get_health_status
from .retrieval import execute_projected_sql, retrieve_scoped_chunks
from .session import (
    SESSION_COOKIE_NAME,
    authorize_request,
    create_session_token,
    extract_session,
    generate_captcha_challenge,
    require_session,
    verify_captcha_challenge,
    verify_role_credentials,
    verify_session_token,
)

__all__ = [
    "SESSION_COOKIE_NAME",
    "authorize_ingestion",
    "authorize_pdf_upload",
    "authorize_request",
    "create_session_token",
    "enforce_crm_access",
    "enforce_ingestion_documents",
    "enforce_output_policy",
    "enforce_rag_search",
    "enforce_sql_query",
    "execute_projected_sql",
    "extract_session",
    "generate_captcha_challenge",
    "get_health_status",
    "require_session",
    "retrieve_scoped_chunks",
    "tag_document_access",
    "verify_captcha_challenge",
    "verify_role_credentials",
    "verify_session_token",
]
