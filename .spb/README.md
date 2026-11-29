# Project assistant prompt

The Pi and SCAM system prompts are composed from
`.spb/prompts/project-assistant.md`, its layout, and the fragments. The SCAM
harness metadata describes the local built-in tools; MCP tools are discovered at
runtime. After installing project dependencies with
`just setup`, validate and rebuild it from the repository root:

```sh
pipenv run spb validate
pipenv run spb render
pipenv run spb eval validate .spb/evals/project-assistant.yaml
pipenv run spb eval run .spb/prompts/project-assistant.md --suite .spb/evals/project-assistant.yaml --harness pi_agent --dry-run
pipenv run spb eval run .spb/prompts/project-assistant.md --suite .spb/evals/project-assistant.yaml --harness scam_agent --dry-run
```

The build output is ignored by Git. `.pi/SYSTEM.md` links to that output, so
render after a fresh checkout and after editing fragments. SCAM resolves the
`project-assistant` catalog entry from source for each new session; it does not
require a pre-rendered SCAM artifact. Source resolution can access Git and
write caches if Git skills are configured. Bump the prompt
version when changing a released prompt; SPB rejects changed content for an
existing release unless `--replace-release` is explicitly used. If the link is
missing, `pipenv run spb link` creates it. SPB may create an absolute symlink;
if moving the checkout, recreate the link or use the relative target
`../.spb/build/pi_agent/project-assistant.md`. Do not replace an existing
system prompt without checking it first.

The evaluation suite uses the `hf-glm` model alias for generation and judging.
A live run requires a configured model and credentials, sends prompt and test
contents to the provider, and can incur charges. Dry-run and validation do not
call a model. These cases assess responses, not actual agent tool use.
