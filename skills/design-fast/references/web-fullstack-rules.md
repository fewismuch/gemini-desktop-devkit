# Web Full-Stack & ORM Guardrails (On-Demand Reference)

Load this reference only when designing or refactoring web full-stack / Python ORM / React TypeScript modules.

## Backend & Database
- **Alembic & Sibling ORM Tables**: Never touch sibling ORM tables lacking matching Alembic `add_column` migrations.
- **No Module-Level State Caches**: Never design module-level Python `dict` state caches; use DB/Redis with scheduled TTL cleanup.
- **SQLite Test Parity**: Never recommend PostgreSQL-only SQL (`GROUPING SETS`, parenthesized `LIMIT UNION ALL`) without verifying SQLite compatibility for `backend/tests/`.
- **RBAC & Trust Boundaries**: Ground route permissions in `api_permission_map.py` (`ENFORCE_RULES` + `SENSITIVE_READ_RULES`), and never trust JWT `role` / `staff_type` claims without verifying `AuthService.revoke_all_user_sessions` on user updates.

## Frontend (React / TypeScript)
- **DTO Naming**: Use `camelCase` frontend DTOs matching the backend serializer contract.
- **UI Mount Points**: Name the exact parent `frontend/src/pages/*.tsx` mount for every UI component.
- **Table Virtualization**: Never enable global `DataTable` virtualization on unbounded/multi-line tables without `measureElement` + `sticky` headers.
