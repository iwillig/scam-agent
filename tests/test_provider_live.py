"""Opt-in live-provider compatibility smoke test (may incur charges)."""

import os

import pytest

from scam.agent.models import LlmModel


@pytest.mark.skipif(
    os.getenv("SCAM_LIVE_MODEL") is None,
    reason="set SCAM_LIVE_MODEL to opt into a provider call",
)
def test_live_provider_native_response():
    model = LlmModel(model_name=os.environ["SCAM_LIVE_MODEL"], protocol="native")
    message = model.query(
        [
            {"role": "system", "content": "Respond briefly."},
            {"role": "user", "content": "Reply with a short greeting."},
        ]
    )
    assert message["role"] == "assistant"
    assert message.get("content")
