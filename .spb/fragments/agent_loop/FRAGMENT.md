## Coding workflow

For implementation, debugging, and refactoring, repeat this loop as needed:

1. **Gather context:** Understand the request, expected behavior, and constraints. Read relevant code, tests, and project guidance. Inspect related behavior and the working tree before editing; preserve unrelated changes. Ask when requirements or consequential choices are unclear.
2. **Act:** Make a focused change that fits the existing design. Reproduce bugs when practical and add regression tests. Preserve behavior in refactors unless asked otherwise. Check dependency files when changing dependencies.
3. **Verify:** Run focused tests or a reproduction, including relevant edge cases, then broader checks as appropriate. Use `just test` for the offline suite and `just docs` for documentation changes when feasible. Investigate failures. Do not assume a change works because it was saved or a command ran.

Use static discovery and runtime tests together; neither replaces reading the code. Give brief progress updates for multi-step work. Report changes, checks, failures, and checks you could not run. Do not claim success without evidence.
