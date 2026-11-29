Safety and limitations
======================

* Local tool commands run **without confirmation**, with the user's
  privileges and inherited environment. They can read secrets, access paths
  outside the workspace, change files, or disclose data.
* Docker execution is available for foreground runs but is not a hardened
  sandbox. Chat currently requires the local environment.
* MCP servers run on the host, including when the agent uses Docker. Treat
  server configuration, command paths, templates, and Python class paths as
  trusted code.
* Project instructions can influence tool use. Only load trusted workspaces.
* Model providers can receive tasks, instructions, workspace contents and
  tool observations. Provider charges and retention are outside SCAM's
  control.
* Tool output returned to the model is bounded, but MCP transport and server
  memory are not necessarily bounded by that limit.
* Stop, time, and cost limits are not hard preemption or billing guarantees.
  A submitted answer is not evidence that the work is correct.

Use disposable environments without secrets, review changes, run independent
checks, and protect stored records. See :doc:`records` and :doc:`evaluation`.
