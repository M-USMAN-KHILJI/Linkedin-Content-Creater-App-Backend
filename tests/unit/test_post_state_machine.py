import pytest

from app.modules.content.state_machine import InvalidTransition, ensure_transition
from app.shared.enums import PostStatus as S


def test_rejected_post_can_never_be_published():
    for target in (S.APPROVED, S.PUBLISHING, S.PUBLISHED):
        with pytest.raises(InvalidTransition):
            ensure_transition(S.REJECTED, target)


def test_pending_post_cannot_skip_approval():
    with pytest.raises(InvalidTransition):
        ensure_transition(S.PENDING_APPROVAL, S.PUBLISHED)


def test_approved_post_can_start_publishing():
    ensure_transition(S.APPROVED, S.PUBLISHING)
