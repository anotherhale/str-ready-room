"""Architecture and security boundaries for decision intelligence.

These are static checks: they fail where the mistake is made, not when a second
provider is attempted.  The decisioning core is advice; it must not be able to
reach authorization, persistence, a vendor SDK, or the conversational path.
"""
from __future__ import annotations

import ast
import pathlib

APP = pathlib.Path(__file__).resolve().parents[2] / "app"

#: Modules that make up the decisioning core.  ``jev_decisions.py`` is the ASK
#: GOOSE use case that performs authorization before calling the core, so it is
#: deliberately not in this list.
CORE_MODULES = (
    "domain/decisioning/context.py",
    "domain/decisioning/decision.py",
    "application/ports/decisioning.py",
    "application/dto/decisioning.py",
    "application/services/decision_service.py",
    "decisioning/providers/fake.py",
)

VENDOR_TOKENS = ("typesafe", "systemone", "system_one", "openai", "anthropic")

FORBIDDEN_CORE_IMPORTS = (
    "authorization",
    "ports.identity",
    "ports.persistence",
    "adapters",
    "sqlalchemy",
)


def _imported_modules(path: pathlib.Path) -> set[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name)
                modules.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                modules.add("." * node.level + (node.module or ""))
            elif node.module:
                modules.add(node.module)
                modules.add(node.module.split(".")[0])
    return modules


def _iter_modules(*parts: str):
    return sorted(APP.joinpath(*parts).rglob("*.py"))


def test_decisioning_domain_is_pure_stdlib() -> None:
    allowed = ("hashlib", "json", "re", "dataclasses", "enum", "typing", "__future__")
    offenders = []
    for path in _iter_modules("domain", "decisioning"):
        for module in _imported_modules(path):
            if module.startswith("."):
                if not (
                    module.startswith(".context")
                    or module.startswith(".decision")
                    or module.startswith("..shared.errors")
                ):
                    offenders.append(f"{path.relative_to(APP)} imports {module}")
                continue
            if not any(module == prefix or module.startswith(prefix + ".") for prefix in allowed):
                offenders.append(f"{path.relative_to(APP)} imports {module}")
    assert not offenders, offenders


def test_decision_port_imports_only_the_domain_contract() -> None:
    port = APP / "application" / "ports" / "decisioning.py"
    allowed = ("...domain.decisioning.decision", "typing", "__future__")
    unexpected = {
        module
        for module in _imported_modules(port)
        if not any(module == prefix or module.startswith(prefix + ".") for prefix in allowed)
    }
    assert not unexpected, f"decision port has unexpected imports: {sorted(unexpected)}"


def test_decisioning_core_cannot_reach_authorization_or_persistence() -> None:
    offenders = []
    for relative in CORE_MODULES:
        path = APP / relative
        assert path.exists(), f"decisioning module moved: {relative}"
        for module in _imported_modules(path):
            if any(token in module for token in FORBIDDEN_CORE_IMPORTS):
                offenders.append(f"{relative} imports {module}")
    assert not offenders, "decisioning core reached authority or storage:\n" + "\n".join(offenders)


def test_application_does_not_import_concrete_decision_adapters() -> None:
    offenders = []
    for path in _iter_modules("application"):
        for module in _imported_modules(path):
            if "decisioning.providers" in module or module.startswith("app.decisioning"):
                offenders.append(f"{path.relative_to(APP)} imports {module}")
    assert not offenders, offenders


def test_conversational_and_decision_ports_are_independent() -> None:
    conversational = _imported_modules(APP / "application" / "ports" / "ai.py")
    decision = _imported_modules(APP / "application" / "ports" / "decisioning.py")

    assert not any("decisioning" in module for module in conversational)
    assert not any("ports.ai" in module or module == "ai" for module in decision)


def test_vendor_tokens_do_not_reach_inner_layers() -> None:
    offenders = []
    for layer in ("domain", "application"):
        for path in _iter_modules(layer):
            for module in _imported_modules(path):
                lowered = module.lower()
                if any(token in lowered for token in VENDOR_TOKENS):
                    offenders.append(f"{path.relative_to(APP)} imports {module}")
            tree = ast.parse(path.read_text(), filename=str(path))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Constant)
                    and isinstance(node.value, str)
                    and any(token in node.value.lower() for token in VENDOR_TOKENS)
                ):
                    offenders.append(
                        f"{path.relative_to(APP)}:{getattr(node, 'lineno', '?')} "
                        f"names vendor {node.value!r}"
                    )
    assert not offenders, "vendor leaked into the inner layers:\n" + "\n".join(offenders)


def test_api_does_not_import_decisioning_adapters() -> None:
    offenders = []
    for path in _iter_modules("api"):
        for module in _imported_modules(path):
            if "decisioning.providers" in module or module.startswith("app.decisioning"):
                offenders.append(f"{path.relative_to(APP)} imports {module}")
    assert not offenders, offenders


def test_decisioning_has_no_sqlalchemy_import() -> None:
    offenders = []
    for path in _iter_modules("domain", "decisioning"):
        if "sqlalchemy" in _imported_modules(path):
            offenders.append(str(path.relative_to(APP)))
    for relative in CORE_MODULES:
        if "sqlalchemy" in _imported_modules(APP / relative):
            offenders.append(relative)
    assert not offenders, offenders


def test_decision_contract_has_no_authority_fields() -> None:
    """The contract has nowhere to hold a grant, a principal, or a connection."""
    from app.domain.decisioning.decision import Decision, DecisionRequest

    forbidden = {
        "actor",
        "authorization",
        "connection",
        "database",
        "permission",
        "permissions",
        "principal",
        "principal_id",
        "repository",
        "session",
        "token",
        "user_id",
    }

    assert not forbidden & set(DecisionRequest.__dataclass_fields__)
    assert not forbidden & set(Decision.__dataclass_fields__)


def test_decision_port_is_one_method_wide() -> None:
    """An adapter must not be able to grow an escape hatch."""
    from app.application.ports.decisioning import DecisionProvider

    members = {name for name in dir(DecisionProvider) if not name.startswith("_")}

    assert members == {"decide", "name", "version"}


def test_decision_core_does_not_import_the_conversational_port() -> None:
    offenders = []
    for relative in CORE_MODULES:
        for module in _imported_modules(APP / relative):
            if "ports.ai" in module or module == "ai":
                offenders.append(f"{relative} imports {module}")
    assert not offenders, offenders


def test_decision_audit_port_surface_is_narrow() -> None:
    """Evidence may be added, read, and expired whole; never rewritten."""
    from app.application.ports.decision_audit import DecisionAuditPort

    members = {name for name in dir(DecisionAuditPort) if not name.startswith("_")}

    assert members == {
        "append",
        "get_by_id",
        "list_for_squadron",
        "delete_recorded_before",
    }


def test_decision_audit_port_cannot_reach_infrastructure() -> None:
    port = APP / "application" / "ports" / "decision_audit.py"
    unexpected = {
        module
        for module in _imported_modules(port)
        if not any(
            module == prefix or module.startswith(prefix + ".")
            for prefix in ("..dto.decision_audit", "datetime", "typing", "__future__")
        )
    }

    assert not unexpected, f"audit port has unexpected imports: {sorted(unexpected)}"


def test_decision_audit_service_cannot_reach_a_concrete_adapter() -> None:
    service = APP / "application" / "services" / "decision_audit.py"
    offenders = [
        module
        for module in _imported_modules(service)
        if "sqlalchemy" in module or "adapters" in module
    ]

    assert not offenders, offenders


def test_decision_audit_dto_cannot_reach_infrastructure() -> None:
    """The audit contract is application-owned; it must not import storage."""
    dto = APP / "application" / "dto" / "decision_audit.py"
    offenders = [
        module
        for module in _imported_modules(dto)
        if "sqlalchemy" in module or "adapters" in module
    ]

    assert not offenders, offenders


def test_decision_provenance_has_no_sensitive_or_authority_fields() -> None:
    """The new chosen_value/score must not open a path for sensitive data."""
    from app.application.dto.decisioning import DecisionProvenance

    forbidden = {
        "actor",
        "authorization",
        "connection",
        "database",
        "permission",
        "permissions",
        "principal",
        "principal_id",
        "question",
        "raw_context",
        "repository",
        "secret",
        "session",
        "token",
        "user_id",
        "withheld_value",
    }

    assert not forbidden & set(DecisionProvenance.__dataclass_fields__)
    assert {"chosen_value", "score"} <= set(DecisionProvenance.__dataclass_fields__)
