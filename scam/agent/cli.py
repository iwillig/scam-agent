"""Command line interface for the SCAM coding agent."""

import os
import sys
from pathlib import Path

import click
import yaml
from rich.console import Console

from scam.agent_config import build_agent
from scam.config import load_config_file, select_agent


@click.group(name="scam-agent")
@click.option(
    "--config",
    "config_path",
    type=click.Path(path_type=Path),
    default=None,
    help="SCAM configuration file.",
)
@click.pass_context
def agent_commands(ctx, config_path):
    """Run a configurable coding agent."""
    try:
        state = ctx.ensure_object(dict)
        state["config_path"] = config_path
        state["scam"] = load_config_file(
            config_path, defer_prompt_files=ctx.invoked_subcommand in {"chat", "prompt"}
        )
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc


@agent_commands.group(name="prompt")
def prompt_commands():
    """Inspect the local SPB prompt catalog without rendering."""


@prompt_commands.command(name="list")
@click.pass_context
def prompt_list(ctx):
    """List configured prompt references without network access."""
    from spb.catalog import list_catalog

    from scam.config import find_config

    config_path = ctx.obj.get("config_path") or find_config()
    root = Path(config_path).resolve().parent if config_path else Path.cwd()
    try:
        entries = list_catalog(root)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise click.ClickException(str(exc)) from exc
    for entry in entries:
        click.echo(f"{entry.name}\t{entry.kind}")


@prompt_commands.command(name="inspect")
@click.argument("name")
@click.pass_context
def prompt_inspect(ctx, name):
    """Show a catalog entry without rendering or reading artifacts."""
    import json

    from spb.catalog import list_catalog

    from scam.config import find_config

    config_path = ctx.obj.get("config_path") or find_config()
    root = Path(config_path).resolve().parent if config_path else Path.cwd()
    try:
        entry = next((item for item in list_catalog(root) if item.name == name), None)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise click.ClickException(str(exc)) from exc
    if entry is None:
        raise click.ClickException(f"Unknown catalog prompt: {name}")
    click.echo(
        json.dumps(
            {
                "name": entry.name,
                "kind": entry.kind,
                "prompt": str(entry.prompt),
                "harness": entry.harness,
                "manifest": str(entry.manifest) if entry.manifest else None,
                "variable_names": [key for key, _ in entry.variables],
            },
            indent=2,
        )
    )


@agent_commands.group(name="eval")
def eval_commands():
    """Run and compare trusted local task suites."""


@eval_commands.command(name="run")
@click.argument("suite", type=click.Path(exists=True, path_type=Path))
@click.option("--agent", "agent_name", default=None)
@click.option("--step-limit", type=click.IntRange(min=1), default=20, show_default=True)
@click.option(
    "--wall-time-limit", type=click.IntRange(min=1), default=300, show_default=True
)
@click.option(
    "--check-timeout", type=click.IntRange(min=1), default=30, show_default=True
)
@click.pass_context
def eval_run(ctx, suite, agent_name, step_limit, wall_time_limit, check_timeout):
    import json

    from scam.evaluation import run_suite
    from scam.storage import Storage

    try:
        _, config = select_agent(ctx.obj["scam"], agent_name)
        result = run_suite(
            suite,
            config,
            step_limit=step_limit,
            wall_time_limit=wall_time_limit,
            check_timeout=check_timeout,
        )
        run_id = Storage().save_evaluation(result)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps({"run_id": run_id, **result}, indent=2))
    if not all(case["passed"] for case in result["cases"]):
        raise click.exceptions.Exit(1)


@eval_commands.command(name="compare")
@click.argument("before")
@click.argument("after")
def eval_compare(before, after):
    import json

    from sqlalchemy.exc import NoResultFound

    from scam.evaluation import compare_runs
    from scam.storage import Storage

    try:
        storage = Storage()
        comparison = compare_runs(
            storage.get_evaluation(before), storage.get_evaluation(after)
        )
    except NoResultFound as exc:
        raise click.ClickException("Evaluation run not found") from exc
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(comparison, indent=2))


@agent_commands.command(name="chat")
@click.option("--agent", "agent_name", default=None, help="Named agent to use.")
@click.option(
    "-m", "--model", "model_name", default=None, help="Override the model ID."
)
@click.option("--cwd", default=None, help="Working directory for commands.")
@click.option(
    "--resume",
    "resume_id",
    default=None,
    help="Resume a safely completed session by ID.",
)
@click.pass_context
def chat_agent(ctx, agent_name, model_name, cwd, resume_id):
    """Start or resume a locally saved full-screen conversation."""
    from scam.agent.chat_view import AgentChat
    from scam.agent.default_agent import SAFE_EXIT_STATUSES
    from scam.agent.environments import LocalEnvironment
    from scam.agent.interactive import InteractiveAgent
    from scam.instructions import load_project_instructions
    from scam.storage import Storage

    try:
        project = ctx.obj["scam"]
        _, config = select_agent(project, agent_name, model_override=model_name)
        # Persist chat in SCAM's database, not a second LLM log.
        config["scam"] = {"llm": {"logging": {"enabled": False}}}
        if model_name:
            config["model"]["model_name"] = model_name
        if cwd is not None:
            config["environment"]["cwd"] = cwd
        # Do not write a separate batch trajectory for chat.
        config["agent"]["output_path"] = None
        agent = build_agent(config)
        if not isinstance(agent.env, LocalEnvironment):
            raise ValueError("Chat currently requires a local environment")
        if not isinstance(agent, InteractiveAgent):
            raise ValueError("Chat requires the interactive agent class")
        if not resume_id and agent.config.project_instructions_enabled is None:
            agent.project_instructions = load_project_instructions(
                agent.env.config.cwd or os.getcwd()
            )
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    try:
        storage = Storage()
    except (ValueError, OSError) as exc:
        raise click.ClickException(f"Cannot open session database: {exc}") from exc
    if resume_id:
        try:
            saved = storage.get_session(resume_id)
            record = saved["record"]
            # A session is resumable when its saved status shows the run
            # returned at a safe boundary and the model conversation was
            # saved. Running or errored sessions are not.
            if saved["status"] not in SAFE_EXIT_STATUSES or not record.get(
                "conversation"
            ):
                raise ValueError(
                    "Only sessions that ended at a safe boundary with a saved model conversation can be resumed"
                )
            current_cwd = Path(agent.env.config.cwd or os.getcwd()).resolve()
            if Path(saved["cwd"]).resolve() != current_cwd:
                raise ValueError("Session working directory does not match; use --cwd")
            if saved["model"] != (
                getattr(agent.model.config, "model_name", None) or "default"
            ):
                raise ValueError(
                    "Session model does not match; select the original model"
                )
            agent.messages = record["messages"]
            agent.prompt_provenance = record.get("prompt_provenance")
            agent.n_calls = record.get("model_calls", 0)
            agent.cost = record.get("cost", 0)
            count = sum(m.get("role") == "assistant" for m in agent.messages)
            agent.model.restore_conversation(record["conversation"], count)
        except (KeyError, ValueError, TypeError, AttributeError) as exc:
            raise click.ClickException(f"Cannot resume session: {exc}") from exc
    AgentChat(
        agent,
        storage=storage,
        resumed_session=resume_id,
        session_revision=saved["revision"] if resume_id else None,
    ).run()


def _run_then_chat(agent, task):
    """Run once, then hand the same safe conversation to the chat UI."""
    from scam.agent.chat_view import AgentChat
    from scam.agent.environments import LocalEnvironment
    from scam.agent.interactive import InteractiveAgent
    from scam.instructions import load_project_instructions
    from scam.storage import Storage

    if not isinstance(agent, InteractiveAgent) or not isinstance(
        agent.env, LocalEnvironment
    ):
        raise click.ClickException(
            "--interactive requires the interactive agent class and a local environment"
        )
    try:
        if agent.config.project_instructions_enabled is None:
            agent.project_instructions = load_project_instructions(
                agent.env.config.cwd or os.getcwd()
            )
        storage = Storage()
        session_id = storage.start_session(
            agent.env.config.cwd or os.getcwd(),
            getattr(agent.model.config, "model_name", None) or "default",
        )
        owner = storage.claim_session(
            session_id, 0, "running", {"messages": [], "pending_task": task}
        )
    except (OSError, ValueError) as exc:
        raise click.ClickException(f"Cannot start interactive session: {exc}") from exc

    result = None
    error = None
    agent.message_sink = lambda messages: storage.save_session(
        session_id, "running", {"messages": messages}, owner=owner
    )
    try:
        result = agent.run(task)
    except Exception as exc:
        error = exc
    finally:
        agent.message_sink = None
    status = result.get("exit_status", "Unknown") if result is not None else "Error"
    revision = None
    try:
        export = getattr(agent.model, "export_conversation", None)
        revision = storage.save_session(
            session_id,
            status,
            {
                "messages": agent.messages,
                "model_calls": agent.n_calls,
                "cost": agent.cost,
                # A returned run ended at a safe boundary; save the model
                # conversation so the session stays resumable.
                "conversation": export() if export and result is not None else None,
                "prompt_provenance": agent.prompt_provenance,
            },
            owner=owner,
        )
    except Exception as exc:
        # The task has already run. Do not replay it or hide the storage failure.
        error = exc
        click.echo(
            f"Session save failed; the task may not be recoverable: {exc}", err=True
        )
    agent.config.output_path = None
    if hasattr(agent.model, "_log_database"):
        agent.model._log_database = None
    AgentChat(
        agent,
        storage=storage,
        resumed_session=session_id,
        session_revision=revision if error is None else None,
        initial_task=task,
        initial_result=result,
        initial_error=error,
    ).run()


@agent_commands.command(name="run")
@click.option("-t", "--task", required=True, help="The task for the agent to solve.")
@click.option(
    "--agent",
    "agent_name",
    default=None,
    help="Name of an agent in the YAML configuration.",
)
@click.option(
    "-m",
    "--model",
    "model_name",
    default=None,
    help="Override the configured llm model ID or alias.",
)
@click.option(
    "-y",
    "--yolo",
    is_flag=True,
    help="Deprecated; commands already run without confirmation.",
)
@click.option(
    "-o",
    "--output",
    type=click.Path(path_type=Path),
    default=None,
    help="Save the trajectory to this file.",
)
@click.option(
    "--no-live",
    is_flag=True,
    help="Use plain output instead of the live terminal view.",
)
@click.option("--cwd", default=None, help="Working directory for commands.")
@click.option(
    "--interactive",
    "interactive_after",
    is_flag=True,
    help="Open chat after the task finishes or fails.",
)
@click.option(
    "--image",
    default=None,
    help="Run commands in this Docker image instead of locally.",
)
@click.option(
    "--step-limit",
    type=int,
    default=None,
    help="Maximum number of model calls.",
)
@click.option(
    "--timeout", type=int, default=None, help="Per-command timeout in seconds."
)
def run_agent(
    task,
    agent_name,
    model_name,
    yolo,
    output,
    no_live,
    cwd,
    interactive_after,
    image,
    step_limit,
    timeout,
):
    """Run the agent on a task. Flags override values from the YAML config."""
    context = click.get_current_context(silent=True)
    try:
        project = (
            context.obj.get("scam", {})
            if context and context.obj
            else load_config_file()
        )
        _, config = select_agent(project, agent_name, model_override=model_name)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    if project:
        config["scam"] = project
    if model_name:
        config["model"]["model_name"] = model_name
    if output:
        config["agent"]["output_path"] = output
    if step_limit is not None:
        config["agent"]["step_limit"] = step_limit
    if cwd is not None:
        config["environment"]["cwd"] = cwd
    if timeout is not None:
        config["environment"]["timeout"] = timeout
    if image:
        if interactive_after:
            raise click.ClickException(
                "--interactive currently requires a local environment; --image is not supported"
            )
        config["environment"]["environment_class"] = "docker"
        config["environment"]["image"] = image
        config["environment"].setdefault("cwd", "/")
    agent = build_agent(config)
    from scam.agent.interactive import InteractiveAgent

    if interactive_after:
        _run_then_chat(agent, task)
        return

    if (
        not no_live
        and os.name == "posix"
        and sys.stdin.isatty()
        and sys.stdout.isatty()
        and isinstance(agent, InteractiveAgent)
    ):
        from scam.agent.live_view import AgentLiveView
        from scam.agent.supervised import SupervisedAgent

        view = AgentLiveView(SupervisedAgent(config), task)
        outcome = view.run(inline=True)
        if outcome is None:
            raise click.ClickException("Live view exited without an agent result")
        if outcome.get("tool_history"):
            click.echo("Recent tools:")
            for event in outcome["tool_history"]:
                click.echo(event)
        if outcome.get("tool_count"):
            click.echo(outcome["tool_count"])
        if outcome.get("error") is not None:
            raise outcome["error"]
        result = outcome["result"]
        if view.latest_usage.startswith("[tokens]"):
            click.echo(view.latest_usage)
        if getattr(view, "latest_thinking", "") != "No model output yet":
            click.echo(view.latest_thinking)
    else:
        result = agent.run(task)
    for warning in result.get("mcp_warnings", []):
        click.echo(f"Warning: {warning}", err=True)
    click.echo(f"exit status: {result.get('exit_status', '')}")
    if result.get("submission"):
        Console().print(
            result["submission"], markup=False, highlight=False, soft_wrap=True
        )
    if result.get("cleanup_warning"):
        click.echo(result["cleanup_warning"], err=True)
    if output:
        click.echo(f"trajectory saved to {output}")
    if result.get("exit_status") == "UserInterruption":
        click.echo(
            "Interrupted. Changes, remote work, or cleanup may be incomplete.",
            err=True,
        )
        raise click.exceptions.Exit(130)
    if result.get("exit_status") != "Submitted":
        raise click.exceptions.Exit(1)
