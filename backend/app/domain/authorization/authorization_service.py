"""Authorization decision value objects and pure decision logic."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from ..identity.principal import Principal
from ..squadron.enums import MembershipStatus
from .permissions import Permission
from .policies import Policy


class ResourceScope(str, Enum):
    """The visibility scope of the resource being accessed (ADR-006).

    ``duty_position`` is a scope for the decision only; it is an assignee kind,
    never a fifth task scope.  See ADR-006 §4.
    """

    PERSONAL = "personal"
    SHARED = "shared"
    TEAM = "team"
    SQUADRON = "squadron"
    DUTY_POSITION = "duty_position"


@dataclass(frozen=True)
class ActorContext:
    """What the decision needs to know about the acting principal (ADR-004).

    Identity (``Principal``) answers *who*; this answers *which squadron, teams,
    and duty positions* they act through, plus their membership standing.  It is
    assembled in the application layer from the resolved principal and never
    from a request field (ADR-005).
    """

    principal: Principal
    membership_status: MembershipStatus | None = None
    squadron_id: str | None = None
    team_ids: frozenset[str] = field(default_factory=frozenset)
    duty_position_ids: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True)
class AuthorizationContext:
    """Optional contextual information for a decision."""

    owner_id: str | None = None
    resource_type: str | None = None
    scope: ResourceScope | None = None
    squadron_id: str | None = None
    team_id: str | None = None
    duty_position_id: str | None = None


@dataclass(frozen=True)
class AuthorizationDecision:
    """The result of an authorization check."""

    allowed: bool
    permission: Permission
    reason: str
    code: str = "ok"

    @classmethod
    def allow(cls, permission: Permission, reason: str = "granted") -> AuthorizationDecision:
        return cls(allowed=True, permission=permission, reason=reason, code="ok")

    @classmethod
    def deny(cls, permission: Permission, reason: str, code: str = "forbidden") -> AuthorizationDecision:
        return cls(allowed=False, permission=permission, reason=reason, code=code)


class AuthorizationPolicyService:
    """Pure authorization evaluator.

    It answers two questions independently:

    1. Does the principal hold the required permission (policy)?
    2. Does the principal own the resource (ownership)?

    Both must pass.  Ownership is *not* a substitute for a permission check.
    """

    def __init__(self, policy: Policy) -> None:
        self._policy = policy

    @property
    def policy(self) -> Policy:
        return self._policy

    def permissions_for(self, principal: Principal) -> frozenset[Permission]:
        return self._policy.permissions_for(principal)

    def decide(
        self,
        principal: Principal,
        permission: Permission,
        resource: object | None = None,
        context: AuthorizationContext | None = None,
        actor: ActorContext | None = None,
    ) -> AuthorizationDecision:
        """Evaluate membership, permission, then resource scope (ADR-004 §4).

        Evaluation is ordered and short-circuiting.  When ``actor`` is supplied
        a non-``ACTIVE`` membership is denied before any permission is read.
        When the context names a ``scope`` the resource relationship is decided
        against the actor's squadron, teams, and duty positions.  With neither,
        the historical owner-equality check is preserved unchanged.
        """
        if (
            actor is not None
            and actor.membership_status is not None
            and actor.membership_status is not MembershipStatus.ACTIVE
        ):
            return AuthorizationDecision.deny(
                permission,
                f"membership is {actor.membership_status.value}",
                code="forbidden_membership",
            )

        if permission not in self.permissions_for(principal):
            return AuthorizationDecision.deny(
                permission, f"principal {principal.id!r} lacks {permission.value}"
            )

        if context is not None and context.scope is not None:
            return self._decide_scope(principal, permission, context, actor)

        owner_id = self._resolve_owner_id(resource, context)
        if owner_id is not None and owner_id != principal.id:
            return AuthorizationDecision.deny(
                permission,
                f"principal {principal.id!r} does not own resource owned by {owner_id!r}",
                code="forbidden_ownership",
            )

        return AuthorizationDecision.allow(permission)

    def _decide_scope(
        self,
        principal: Principal,
        permission: Permission,
        context: AuthorizationContext,
        actor: ActorContext | None,
    ) -> AuthorizationDecision:
        scope = context.scope
        owner_id = context.owner_id
        owns = owner_id is not None and owner_id == principal.id

        if scope is ResourceScope.PERSONAL:
            if owner_id is not None and not owns:
                return AuthorizationDecision.deny(
                    permission,
                    f"principal {principal.id!r} does not own personal resource",
                    code="forbidden_scope",
                )
            return AuthorizationDecision.allow(permission)

        # Every non-personal scope needs an assembled actor and, for team and
        # squadron resources, a confirmed same-squadron relationship.
        if actor is None:
            return AuthorizationDecision.deny(
                permission, "actor context is required for this scope", code="forbidden_scope"
            )
        if self._crosses_squadron(context, actor):
            return AuthorizationDecision.deny(
                permission, "resource belongs to another squadron", code="forbidden_scope"
            )

        if scope is ResourceScope.SHARED:
            if owns or self._in_squadron(actor):
                return AuthorizationDecision.allow(permission)
            return AuthorizationDecision.deny(
                permission, "principal is not a member of the resource's squadron",
                code="forbidden_scope",
            )

        if scope is ResourceScope.SQUADRON:
            if owns or self._in_squadron(actor):
                return AuthorizationDecision.allow(permission)
            return AuthorizationDecision.deny(
                permission, "principal is not a member of the resource's squadron",
                code="forbidden_scope",
            )

        if scope is ResourceScope.TEAM:
            if owns or (context.team_id is not None and context.team_id in actor.team_ids):
                return AuthorizationDecision.allow(permission)
            return AuthorizationDecision.deny(
                permission, "principal is not a member of the resource's team",
                code="forbidden_scope",
            )

        if scope is ResourceScope.DUTY_POSITION:
            if owns or (
                context.duty_position_id is not None
                and context.duty_position_id in actor.duty_position_ids
            ):
                return AuthorizationDecision.allow(permission)
            return AuthorizationDecision.deny(
                permission, "principal does not hold the required duty position",
                code="forbidden_scope",
            )

        return AuthorizationDecision.deny(
            permission, f"unknown resource scope {scope!r}", code="forbidden_scope"
        )

    @staticmethod
    def _in_squadron(actor: ActorContext) -> bool:
        return actor.squadron_id is not None

    @staticmethod
    def _crosses_squadron(context: AuthorizationContext, actor: ActorContext) -> bool:
        return (
            context.squadron_id is not None
            and actor.squadron_id is not None
            and context.squadron_id != actor.squadron_id
        )

    @staticmethod
    def _resolve_owner_id(
        resource: object | None, context: AuthorizationContext | None
    ) -> str | None:
        if context is not None and context.owner_id is not None:
            return context.owner_id
        if resource is not None:
            return getattr(resource, "owner_id", None)
        return None
