# Plan: simplify chat layout

- [x] Combine status and session details in one area above the input.
- [x] Test status updates and layout at normal and narrow terminal widths.
  Very long status text may be clipped.
- [x] Run focused chat tests, the project gate, and the documentation build.

Symbolic found `_set_status` in `scam/agent/chat_view.py` after a complete
scan. Source inspection and Textual tests cover layout behavior, which Symbolic
cannot establish.
