from typing import Any

import llm

from scam.agent.models import LlmModel


def test_llm_conversation_round_trip_without_network(monkeypatch):
    seen = []

    class Backend(llm.Model):
        model_id = "fake"
        supports_tools = True

        def execute(self, prompt, stream, response, conversation):
            seen.append([message.to_dict() for message in prompt.messages])
            yield "hello back"

    monkeypatch.setattr("scam.agent.models.llm.get_model", lambda _: Backend())
    first = LlmModel(protocol="native")
    messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "first question"},
    ]
    messages.append(first.query(messages))
    chain = first.export_conversation()
    restored = LlmModel(protocol="native")
    restored.restore_conversation(chain, 1)
    messages.append(
        {"role": "exit", "content": "hello back", "extra": {"exit_status": "Submitted"}}
    )
    messages.append({"role": "user", "content": "follow up"})
    restored.query(messages)
    contents = str(seen[-1])
    assert "first question" in contents
    assert "hello back" in contents
    assert "follow up" in contents


def test_restored_conversation_retains_tool_results(monkeypatch):
    seen = []

    class Backend(llm.Model):
        model_id = "fake-tools"
        supports_tools = True

        def execute(self, prompt, stream, response, conversation):
            seen.append([message.to_dict() for message in prompt.messages])
            if len(seen) == 1:
                response.add_tool_call(
                    llm.ToolCall(
                        name="read", arguments={"path": "x"}, tool_call_id="call-1"
                    )
                )
                yield "reading"
            else:
                yield "done"

    monkeypatch.setattr("scam.agent.models.llm.get_model", lambda _: Backend())
    model = LlmModel(protocol="native")
    messages: list[dict[str, Any]] = [{"role": "user", "content": "read it"}]
    action = model.query(messages)
    observations = model.format_observation_messages(
        action, [{"output": "file contents"}]
    )
    messages += [action, *observations]
    messages.append(model.query(messages))
    chain = model.export_conversation()
    resumed = LlmModel(protocol="native")
    resumed.restore_conversation(chain, 2)
    messages += [
        {"role": "exit", "content": "done", "extra": {"exit_status": "Submitted"}},
        {"role": "user", "content": "continue"},
    ]
    resumed.query(messages)
    serialized = str(seen[-1])
    assert "call-1" in serialized
    assert "file contents" in serialized
    assert "continue" in serialized
