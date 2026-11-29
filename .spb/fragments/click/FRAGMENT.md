## Click CLI

Follow the existing command group, options, context and error-handling patterns in `scam/agent/cli.py`. Use Click types to validate command-line inputs, surface actionable errors with `click.ClickException` where appropriate, and preserve documented command names, output, and exit codes unless a change is requested. Keep business logic outside command handlers when practical.

Test CLI behavior with Click's `CliRunner` and isolated temporary files or existing project fixtures. Cover successful output, invalid input, and exit codes as appropriate. Avoid live provider calls in offline tests.
