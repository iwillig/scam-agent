import json
from typing import cast

import pytest

from scam.agent.models import LlmModel


class Response:
    def text(self):
        return "done"

    def tool_calls(self):
        return []

    def usage(self):
        return type("Usage", (), {"input": 1, "output": 1})()


class Conversation:
    def __init__(self):
        self.responses = []
        self.requests = []

    def prompt(self, prompt, **kwargs):
        self.requests.append(kwargs)
        response = Response()
        self.responses.append(response)
        return response


class Backend:
    def conversation(self):
        return Conversation()


@pytest.fixture
def backend(monkeypatch):
    monkeypatch.setattr("scam.agent.models.llm.get_model", lambda _: Backend())


def test_key_from_environment_is_passed_without_serializing(backend, monkeypatch):
    monkeypatch.setenv("HF_TOKEN", "test-secret-value")
    model = LlmModel(protocol="native", api_key_env="HF_TOKEN")
    message = model.query([{"role": "user", "content": "hello"}])
    assert (
        cast(Conversation, model._conversation).requests[0]["key"]
        == "test-secret-value"
    )
    assert "test-secret-value" not in json.dumps(model.serialize())
    assert "test-secret-value" not in json.dumps(message)
    assert model.serialize()["info"]["config"]["model"]["api_key_env"] == "HF_TOKEN"


@pytest.mark.parametrize("value", [None, ""])
def test_missing_key_fails_before_request(backend, monkeypatch, value):
    monkeypatch.delenv("HF_TOKEN", raising=False)
    if value is not None:
        monkeypatch.setenv("HF_TOKEN", value)
    model = LlmModel(protocol="native", api_key_env="HF_TOKEN")
    with pytest.raises(ValueError, match="HF_TOKEN"):
        model.query([{"role": "user", "content": "hello"}])
    assert cast(Conversation, model._conversation).requests == []


def test_openai_compatible_model_uses_explicit_key(monkeypatch):
    from llm.default_plugins.openai_models import Chat

    remote = Chat("test", model_name="test", api_base="https://example.invalid/v1")
    remote.needs_key = None
    monkeypatch.setattr("scam.agent.models.llm.get_model", lambda _: remote)
    model = LlmModel(protocol="native", api_key_env="HF_TOKEN")
    client = cast(Chat, model._model).get_client("test-secret-value")
    assert client.api_key == "test-secret-value"
    client.close()


def test_key_environment_is_read_for_each_call(backend, monkeypatch):
    monkeypatch.setenv("HF_TOKEN", "first")
    model = LlmModel(protocol="native", api_key_env="HF_TOKEN")
    messages = [{"role": "user", "content": "hello"}]
    messages.append(model.query(messages))
    messages.append({"role": "user", "content": "again"})
    monkeypatch.setenv("HF_TOKEN", "second")
    model.query(messages)
    assert [r["key"] for r in cast(Conversation, model._conversation).requests] == [
        "first",
        "second",
    ]
