from app.shared.enums import PostStatus as S

ALLOWED_TRANSITIONS: dict[S, set[S]] = {
    S.DRAFT: {S.RESEARCHING},
    S.RESEARCHING: {S.GENERATING, S.FAILED},
    S.GENERATING: {S.PENDING_APPROVAL, S.FAILED},
    S.PENDING_APPROVAL: {S.APPROVED, S.REJECTED, S.GENERATING},
    S.APPROVED: {S.PUBLISHING, S.PENDING_APPROVAL},
    S.PUBLISHING: {S.PUBLISHED, S.FAILED},
    S.PUBLISHED: set(),
    S.REJECTED: set(),
    S.FAILED: {S.RESEARCHING, S.GENERATING, S.PUBLISHING},
}


class InvalidTransition(Exception):
    pass


def ensure_transition(current: S, target: S) -> None:
    if target not in ALLOWED_TRANSITIONS[current]:
        raise InvalidTransition(f"Cannot move post from {current} to {target}")
