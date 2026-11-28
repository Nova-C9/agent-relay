import json

import pytest


def test_claude_resume_and_result_filter(cli, mock_cmd, tmp_path):
    cli("bind", "review", "--adapter", "claude_code", "--options", json.dumps({"binary": mock_cmd}))
    for prompt in ("初次评价", "续接 ✓"):
        result = cli("run", "--to", "review", "--prompt", prompt)
        assert result["final_answer"] == prompt and result["raw_event_count"] == 3
        binding = json.loads((tmp_path / ".agent-relay/sessions.json").read_text(encoding="utf-8"))
        assert binding["agents"]["review"]["thread_id"] == "claude-session"
    result = cli("run", "--to", "review", "--prompt", "FAIL", ok=False)
    assert result["status"] == "failed" and "FAIL" in result["error"]


def test_generic_json_and_jsonl(cli, mock_cmd, tmp_path):
    for mode in ("json", "jsonl"):
        options = {"cmd_template": [*mock_cmd, "structured", mode], "output_mode": mode,
                   "result_jmespath": "data.{final_answer: final_answer, artifacts: artifacts}"}
        cli("bind", mode, "--adapter", "generic_cli", "--options", json.dumps(options))
        result = cli("run", "--to", mode, "--prompt", "summarize")
        assert result["raw_event_count"] == (1 if mode == "json" else 3)
        assert result["final_answer"] == "summary ✓"
        assert result["artifacts"] == [str(tmp_path / "report.md")]


def test_long_utf8_via_file_and_stdin(cli, mock_cmd, tmp_path):
    source = tmp_path / "输入 prompt.md"
    prompt = '测 "quoted" {task_id} $& ✓\n' * 4000
    source.write_text(prompt, encoding="utf-8-sig")
    for suffix in ([], ["{prompt_file}"]):
        config = tmp_path / "options.json"
        config.write_text(json.dumps({"cmd_template": [*mock_cmd, "echo", *suffix]}), encoding="utf-8")
        cli("bind", "writer", "--adapter", "generic_cli", "--options-file", config)
        result = cli("run", "--to", "writer", "--prompt-file", source)
        assert result["final_answer"] == prompt.strip()


def test_provider_text_artifact_envelope(cli, tmp_path, mock_cmd):
    cli("bind", "coder", "--adapter", "codex_exec", "--options", json.dumps({"binary": mock_cmd}))
    payload = json.dumps({"final_answer": "ready", "artifacts": ["nested/out.py"]})
    result = cli("run", "--to", "coder", "--prompt", payload)
    assert result["final_answer"] == "ready" and result["artifacts"] == [str(tmp_path / "nested/out.py")]


@pytest.mark.parametrize("options", [
    {"output_mode": "json"}, {"output_mode": "jsonl", "result_jmespath": "missing"},
    {"output_mode": "unknown"}, {"cmd_template": ["agent-relay-no-such-binary-8542"]},
])
def test_generic_failures_are_terminal(cli, mock_cmd, options):
    config = {"cmd_template": [*mock_cmd, "echo"], **options}
    cli("bind", "test", "--adapter", "generic_cli", "--options", json.dumps(config))
    result = cli("run", "--to", "test", "--prompt", "bad data", ok=False)
    assert result["status"] == "failed" and result["error"]
