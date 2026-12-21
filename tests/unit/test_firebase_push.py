from app.integrations.push import firebase


def test_send_push_notification_is_a_noop_without_credentials(monkeypatch):
    monkeypatch.setattr(firebase.settings, "FIREBASE_PROJECT_ID", "")
    monkeypatch.setattr(firebase.settings, "FIREBASE_PRIVATE_KEY", "")
    firebase._app = None

    invalid_tokens = firebase.send_push_notification(["some-token"], "Title", "Body")

    assert invalid_tokens == []


def test_send_push_notification_is_a_noop_with_no_tokens(monkeypatch):
    monkeypatch.setattr(firebase.settings, "FIREBASE_PROJECT_ID", "project")
    monkeypatch.setattr(firebase.settings, "FIREBASE_PRIVATE_KEY", "key")
    firebase._app = None

    invalid_tokens = firebase.send_push_notification([], "Title", "Body")

    assert invalid_tokens == []
