Interactive chat
================

Run ``scam-agent chat`` in a terminal. Chat uses a full-screen Textual interface and
retains context across successful turns. Enter submits the editor; Shift+Enter
or Ctrl+J inserts a newline when the terminal supports it. The output includes
Markdown-rendered answers and full-width tool result blocks. Blue means success,
orange means failure, and gray means unknown; each block also has a text label.
Tool arguments and output previews may contain sensitive data.

Commands and controls
---------------------

* ``/help`` lists commands; ``/session`` reports the current session.
* ``/sessions`` lists saved sessions; ``/new`` starts a new context.
* ``/exit``, ``/quit``, or Ctrl+Q exits between turns.
* Ctrl+C requests a stop while working, or exits between turns.

A stop is cooperative: an active model request or tool finishes before the
agent stops. Already-running parallel tools can also finish; side effects
cannot be undone. Use ``/new`` after a stopped or failed turn. You cannot quit
from the UI until the current operation finishes. Unknown slash commands are
not sent to the model.

While a turn runs, the status line shows the remaining step, time, and cost
budget from the configured limits. Streaming model output temporarily
replaces it, and a queued request adds its count to the line.

Queued and steered input
------------------------

Input stays available while a turn runs. A request submitted during a turn is
queued in order and shown in the status line. At the next safe boundary
between agent steps, the queued request is delivered to the model as a user
message inside the running turn, so the agent can act on it without
restarting. The transcript shows each delivery.

If the turn ends before a request can be delivered, it runs as a normal
follow-up turn after the current one. Slash commands are not accepted while a
turn runs. After a failed or stopped turn, queued requests are held and do
not run; start a new session with ``/new`` to clear them. The saved session
records how many requests came from the queue (``inputs_from_queue``).

Run a task, then chat
---------------------

To run an initial task and open chat when it finishes or fails::

   scam-agent run --task 'Review this project' --interactive

The initial task runs in the foreground with plain progress output; chat opens
when it ends. On successful submission, follow-up messages use the same
conversation. On an error or a non-submission outcome, the error or status is
shown and ``/new`` is required before another task, so uncertain tool calls
are not replayed. Failures that prevent configuration, model initialization,
or session storage from opening cannot enter chat.

This mode requires a local environment and the interactive agent class. The
initial task uses project instructions and is recorded in the chat database.
If ``--output`` is supplied, the separate trajectory contains the initial task
only; later chat turns use the session database. After entering chat, its normal
persistence and stop rules apply. Closing chat exits the command; use the saved
session or trajectory to inspect the initial outcome.

Sessions
--------

Chat requires the interactive agent class and a local environment. It saves
sessions to the SQLite database described in :doc:`records`. To resume a
safely completed session with the same model and working directory::

   scam-agent chat --resume SESSION_ID

Stopped, incomplete, or otherwise unsafe sessions cannot be resumed. SCAM does
not replay uncertain tool calls. Chat disables separate batch trajectory output
and the optional LLM response log. Restart SCAM to load changes made to its own
Python code.
