"""Local Gradio chat and video studio backed by OVMS and OpenVINO."""

from __future__ import annotations

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

import gradio as gr

from . import config
from .jobs import get_manager
from .script_schema import parse_script

LLM_URL = os.environ.get("S2V_LLM_URL", "http://127.0.0.1:8000/v3").rstrip("/")
LLM_MODEL = os.environ.get("S2V_LLM_MODEL", "OpenVINO/Qwen2.5-7B-Instruct-int4-ov")
SYSTEM_PROMPT = (config.PROJECT_ROOT / "prompts" / "screenwriter_system_prompt.md").read_text(encoding="utf-8")


def chat(message: str, history: list[dict], current_script: str):
    if not message.strip():
        raise gr.Error("Enter a message first.")
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend({"role": m["role"], "content": m["content"]} for m in history if m["role"] in ("user", "assistant"))
    messages.append({"role": "user", "content": message.strip()})
    payload = json.dumps({
        "model": LLM_MODEL, "messages": messages, "max_tokens": 1500,
        "temperature": 0.7, "stream": False,
    }).encode("utf-8")
    request = Request(f"{LLM_URL}/chat/completions", data=payload, headers={"Content-Type": "application/json"})
    try:
        # OVMS runs locally; proxy settings for model downloads must not intercept it.
        with build_opener(ProxyHandler({})).open(request, timeout=300) as response:
            data = json.load(response)
        answer = data["choices"][0]["message"]["content"]
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("OVMS returned an empty chat response.")
    except HTTPError as exc:
        raise gr.Error(f"OVMS returned HTTP {exc.code}: {exc.read().decode('utf-8', errors='replace')}") from exc
    except (URLError, TimeoutError, ValueError, KeyError, IndexError, TypeError) as exc:
        raise gr.Error(f"Chat request failed: {exc}. Check that OVMS is running at {LLM_URL}.") from exc

    updated = history + [{"role": "user", "content": message.strip()}, {"role": "assistant", "content": answer}]
    try:
        script = parse_script(answer)
    except ValueError as exc:
        if "```json" in answer.lower() or answer.lstrip().startswith("{"):
            updated[-1]["content"] += f"\n\nThe script could not be validated: {exc}. Ask me to correct it."
            script_text = ""
        else:
            script_text = current_script
    else:
        script_text = script.model_dump_json(indent=2)
    return updated, "", script_text


def submit_render(script_text: str, preset: str, active_job: str | None):
    manager = get_manager()
    if active_job:
        previous = manager.get(active_job)
        if previous and previous.status in ("queued", "running"):
            raise gr.Error("A render is already running for this session.")
    try:
        script = parse_script(script_text)
        job = manager.submit(script, preset)
    except ValueError as exc:
        raise gr.Error(f"Invalid script or preset: {exc}") from exc
    return job.id, f"Job {job.id}: {job.status}", None


def job_status(job_id: str | None):
    if not job_id:
        return "No render submitted.", None
    job = get_manager().get(job_id)
    if job is None:
        return f"Job {job_id} not found. Jobs are not retained after restarting the app.", None
    info = job.to_public()
    progress = info["progress"]
    status = f"Job {job_id}: {job.status}"
    if progress.get("message"):
        status += f"\n{progress['message']}"
    if progress.get("shot") is not None:
        status += f"\nShot {progress['shot']}"
        if progress.get("shots_total"):
            status += f"/{progress['shots_total']}"
    if progress.get("segment") is not None:
        status += f" | Segment {progress['segment']}/{progress['segments_in_shot']}"
    if progress.get("step") is not None:
        status += f" | Step {progress['step']}/{progress['steps']}"
    if job.error:
        status += f"\nError: {job.error}"
    if job.result:
        status += f"\nSaved to: {job.result['video']}"
        return status, job.result["video"]
    return status, None


def cancel_render(job_id: str | None):
    if not job_id or not get_manager().cancel(job_id):
        return "No active render to cancel."
    return f"Cancellation requested for job {job_id}; it stops between segments."


def create_app():
    with gr.Blocks(title="Script to Video") as app:
        gr.Markdown("# Script to Video\nChat to draft a script, edit it, then render with OpenVINO on your Intel GPU.")
        active_job = gr.State(None)
        with gr.Row():
            with gr.Column():
                chatbot = gr.Chatbot(label="Screenwriter", type="messages", height=440)
                message = gr.Textbox(label="Your instruction", placeholder="Describe the video you want to make")
                send = gr.Button("Send")
            with gr.Column():
                script = gr.Textbox(label="Editable shot-list JSON", lines=20, placeholder="A valid script from the chat will appear here.")
                preset = gr.Dropdown(choices=list(config.PRESETS), value=config.DEFAULT_PRESET, label="Quality preset")
                with gr.Row():
                    render = gr.Button("Render video", variant="primary")
                    cancel = gr.Button("Cancel render")
                status = gr.Textbox(label="Render status", value="No render submitted.", interactive=False, lines=4)
                video = gr.Video(label="Generated video")
        send.click(chat, [message, chatbot, script], [chatbot, message, script])
        message.submit(chat, [message, chatbot, script], [chatbot, message, script])
        render.click(submit_render, [script, preset, active_job], [active_job, status, video])
        cancel.click(cancel_render, [active_job], [status])
        gr.Timer(5).tick(job_status, [active_job], [status, video], show_progress="hidden")
    return app


def main():
    create_app().queue().launch(
        server_name=os.environ.get("S2V_UI_HOST", "127.0.0.1"),
        server_port=int(os.environ.get("S2V_UI_PORT", "7860")),
        inbrowser=False,
        allowed_paths=[str(config.OUTPUT_DIR.resolve())],
    )


if __name__ == "__main__":
    main()
