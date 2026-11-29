# SCAM (Small Coding Agent with Metrics)

**Note** This agent tool chain is under development. You should not
  use this, please instead use [PI Agent](https://pi.dev/) if you need
  something production worth.

This project defines a new coding agent designed to make benchmarking
and evaluation easier.

The goal is to build a agent tool, similar to PI Agent, but without
the plugin or ecosystem. Instead the focus in on building a Agent that
can be crafted to the user's needs and then evaluated for its
effectiveness.

SCAM can be configured via a YAML file. `scam.yml` defines all of the
agents and allows you to select any of the agents. SCAM offers a rich
command line interface via the Python Click library.

We model this tool on the `mini-swe-agent` but without the
[LiteLLM](https://www.litellm.ai/) dependency. Instead we use
[LLM](https://llm.datasette.io/en/stable/) and its library to interact
with reomte interfance engines/endpoints.

SCAM supports two major modes of interacting with the LLM Agent. One
is interactive mode. This is similar to the major coding agents
work. SCAM also supports a batch mode similar to how the
mini-swe-agent works.
