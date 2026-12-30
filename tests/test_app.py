import json
from io import BytesIO
from types import SimpleNamespace

import gradio as gr
import pytest

from script2video import app


SCRIPT = {"title": "Forest", "shots": [{"id": 1, "duration_sec": 1, "prompt": "A forest at sunrise"}]}


def test_chat_sends_history_and_extracts_script(monkeypatch):
    sent = []

    class Opener:
        def open(self, request, timeout):
            sent.append(json.loads(request.data))
            answer = "```json\n" + json.dumps(SCRIPT) + "\n```"
            return BytesIO(json.dumps({"choices": [{"message": {"content": answer}}]}).encode())

    monkeypatch.setattr(app, "build_opener", lambda *args: Opener())
    history = [{"role": "user", "content": "Make a video"}, {"role": "assistant", "content": "What setting?"}]
    updated, message, script = app.chat("A forest", history, "")
    assert [m["content"] for m in sent[0]["messages"][1:]] == ["Make a video", "What setting?", "A forest"]
    assert updated[-1]["role"] == "assistant"
    assert message == ""
    assert json.loads(script)["title"] == "Forest"


def test_chat_does_not_keep_stale_script_when_new_json_is_invalid(monkeypatch):
    class Opener:
        def open(self, request, timeout):
            return BytesIO(b'{"choices":[{"message":{"content":"```json\\n{\\"shots\\": []}\\n```"}}]}')

    monkeypatch.setattr(app, "build_opener", lambda *args: Opener())
    updated, _, script = app.chat("Revise", [], json.dumps(SCRIPT))
    assert script == ""
    assert "could not be validated" in updated[-1]["content"]


def test_render_validation_and_job_status(monkeypatch):
    job = SimpleNamespace(id="abc", status="queued", error=None, result=None)
    manager = SimpleNamespace(submit=lambda script, preset: job, get=lambda job_id: job)
    monkeypatch.setattr(app, "get_manager", lambda: manager)
    job_id, status, video = app.submit_render(json.dumps(SCRIPT), "preview", None)
    assert (job_id, status, video) == ("abc", "Job abc: queued", None)
    with pytest.raises(gr.Error):
        app.submit_render(json.dumps(SCRIPT), "preview", job_id)
    with pytest.raises(gr.Error):
        app.submit_render('{"shots":[]}', "preview", None)


def test_reject_duplicate_shot_ids():
    duplicated = {**SCRIPT, "shots": [SCRIPT["shots"][0], SCRIPT["shots"][0]]}
    with pytest.raises(ValueError, match="unique"):
        app.parse_script(duplicated)


def test_completed_job_exposes_video_and_failed_job_exposes_error(monkeypatch):
    job = SimpleNamespace(
        status="done", error=None, result={"video": "example.mp4"},
        to_public=lambda: {"progress": {"stage": "shot_done", "shot": 1}},
    )
    monkeypatch.setattr(app, "get_manager", lambda: SimpleNamespace(get=lambda job_id: job))
    status, video = app.job_status("abc")
    assert "done" in status
    assert video == "example.mp4"
    job.status, job.error, job.result = "failed", "GPU unavailable", None
    status, video = app.job_status("abc")
    assert "GPU unavailable" in status
    assert video is None


@pytest.mark.parametrize(("host", "expected"), [(None, "127.0.0.1"), ("0.0.0.0", "0.0.0.0")])
def test_ui_bind_address(monkeypatch, host, expected):
    if host is None:
        monkeypatch.delenv("S2V_UI_HOST", raising=False)
    else:
        monkeypatch.setenv("S2V_UI_HOST", host)
    launched = {}
    studio = SimpleNamespace(launch=lambda **kwargs: launched.update(kwargs))
    monkeypatch.setattr(app, "create_app", lambda: SimpleNamespace(queue=lambda: studio))
    app.main()
    assert launched["server_name"] == expected
