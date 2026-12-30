# Script to Video

Use the local Gradio studio to chat with Qwen, edit a shot-list script and render
it with Wan2.2 through OpenVINO. AnythingLLM is not required.

## Requirements

- Windows 11 or Linux with a supported Intel GPU
  with current Intel graphics and OpenCL drivers.
- 32 GB RAM minimum; 64 GB recommended. Model downloads and conversion need
  substantial free disk space.
- Intel OpenVINO Model Server (OVMS), the Qwen2.5-7B INT4 model and the converted
  Wan2.2 model. Internet access is needed for initial downloads.

## First-time setup

From this directory, run `.\setup.ps1 -ConvertModel` on Windows or
`./setup.sh --convert-model` on Ubuntu 24.04. The scripts create a Python environment,
install dependencies, download OVMS and convert Wan2.2 to OpenVINO IR.
Windows script execution must be allowed by your local policy.

For an existing installation, install the new UI dependency:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

On Ubuntu, use `.venv/bin/python -m pip install -r requirements.txt`.
Converted models are stored under the path in `.models_dir`, or under `models`
by default. Set `S2V_MODELS_DIR` to override it.

## Linux Docker Compose

The Compose deployment runs OVMS and the Gradio/video app in separate containers,
using the host's Intel GPU through `/dev/dri`. It targets native Linux x86-64
with Docker Engine, the Compose plugin, GNU Make, a compatible Intel GPU kernel
driver, and a render node such as `/dev/dri/renderD128`. Install a driver
appropriate for the GPU and kernel using Intel's
[Linux GPU guide](https://dgpu-docs.intel.com/driver/client/overview.html).
Access to Docker and the render device must already be configured for your user.
The Docker build and Linux GPU runtime have not yet been tested on the target
machine; WSL and non-Intel GPUs are not validated.

Copy the project to the Linux machine, **excluding** `.venv`, `ovms`, `.models_dir`,
and `logs` from Windows. From the project directory:

```bash
make build
make gpu-check
make convert
make up
```

`make convert` downloads and converts the Wan2.2 model once; this is resource
intensive. `make up` starts both containers and OVMS downloads Qwen on first
start. Open http://127.0.0.1:7860 after they load. `make status`, `make logs`,
and `make down` show status, follow logs, and stop the containers. Stopping does
not remove models or videos. `depends_on` does not wait for OVMS model loading;
watch the logs and retry chat after the model is ready.

The default bind-mounted directories are `models`, `output`, and `hf-cache`.
They persist independently of the containers and are created by Make with your
user's permissions. You can point to an existing Linux-accessible model folder:

```bash
make gpu-check S2V_DOCKER_MODELS_DIR=/path/to/models
make up S2V_DOCKER_MODELS_DIR=/path/to/models
```

Use the same override for every Make command, including `convert` and `down`.
An existing converted model can be reused if its directory layout matches
`models/Wan2.2-TI2V-5B-Diffusers/INT4`; if using an existing model folder,
`make convert` may be skipped. Do not copy Windows OpenVINO compiled GPU caches
into the Linux cache directory. Docker images and model downloads require network
access and considerable disk space. The UI port is published on host loopback
only; OVMS is not published to the host. This is a local-use deployment, not
a hardened multi-user service.

Make reads the render device group ID and current UID/GID automatically. If
your device is not `/dev/dri/renderD128`, pass for example
`RENDER_DEVICE=/dev/dri/renderD129` on each Make command. This determines
the supplemental group, not which GPU OpenVINO selects; Compose passes the
host's `/dev/dri` devices through. To use `docker compose` directly, export
`S2V_UID=$(id -u)`, `S2V_GID=$(id -g)`, and
`RENDER_GID=$(stat -c '%g' /dev/dri/renderD128)`, and create the three bind
mount directories first.

Intel integrated GPUs share memory with the system; Docker does not remove that
limit. The HD preset previously failed to allocate GPU memory on this machine.
Start with `preview`, and if needed try `LLM_DEVICE=CPU make up` to leave more
GPU memory for rendering. The exact GPU/driver and model combination still
requires testing on the target Linux host. Prevent host sleep during long
renders; the container cannot reliably inhibit host sleep.

## Start

Windows PowerShell:

```powershell
.\start.ps1
```

Ubuntu:

```bash
./start.sh
```

Open **http://127.0.0.1:7860**. The launcher starts OVMS on port 8000 and the
Gradio application on port 7860. Allow time for OVMS to load the model. The
launchers reuse an existing OVMS if it serves the configured model.
On Ubuntu, logs are in `logs/`; stop processes started by the launcher with
`./start.sh --stop`.

If OVMS is already running, the UI can also be started in a terminal:

```powershell
.\.venv\Scripts\python.exe -m script2video.app
```

On Ubuntu use `.venv/bin/python -m script2video.app`. Keep the terminal open.
Check OVMS at http://127.0.0.1:8000/v1/config: the Qwen model should be
`AVAILABLE`. The app is bound to localhost and has no authentication; do not
expose it to an untrusted network.

## Create a video

1. In the chat, describe the video and ask the assistant to write a shot list.
2. Refine the result in chat or edit the JSON in **Editable shot-list JSON**.
   The JSON must contain a `shots` array with unique IDs, durations and prompts.
3. Choose `preview`, `standard` or `hd`, then click **Render video**. The
   progress and completed video appear in the page; the output path is displayed.
4. **Cancel render** requests cancellation between segments. Jobs are held in
   memory, so restarting the app loses their status. Rendered files remain in
   the output directory.

Wan2.2 OpenVINO support is experimental. Video generation can take several
minutes per shot and may stress GPU and shared memory. Start with `preview`.
Actual speed and visual quality vary by machine, shot and preset. The model
does not generate narration or sound.

## Configuration

| Variable | Default | Description |
|---|---|---|
| `S2V_LLM_URL` | `http://127.0.0.1:8000/v3` | OVMS OpenAI-compatible API |
| `S2V_LLM_MODEL` | `OpenVINO/Qwen2.5-7B-Instruct-int4-ov` | OVMS model name |
| `S2V_UI_PORT` | `7860` | Gradio port |
| `S2V_UI_HOST` | `127.0.0.1` | UI bind address; Compose binds inside the container and publishes host loopback only |
| `S2V_DEVICE` | `GPU` | OpenVINO video device |
| `S2V_DEVICE_TRANSFORMER`, `S2V_DEVICE_TEXT_ENCODER`, `S2V_DEVICE_VAE` | `S2V_DEVICE` | Per-component devices |
| `S2V_MODEL_PRECISION` | `INT4` | Converted video precision |
| `S2V_MODELS_DIR`, `S2V_OUTPUT_DIR`, `S2V_CACHE_DIR` | `.models_dir` or `models`, `output`, model cache | Storage paths |
| `S2V_DEFAULT_PRESET` | `standard` | Initial UI preset |

`start.ps1` accepts `-LlmModel`, `-LlmDevice`, `-LlmPort`, `-VideoDevice`,
`-UiPort`, `-NoLlm` and `-NoVideo`. On Ubuntu set `LLM_MODEL`, `LLM_DEVICE`,
`LLM_PORT`, `S2V_DEVICE` or `S2V_UI_PORT` before running `start.sh`.
The existing command-line renderer remains available:
`python render_cli.py examples/kyoto.json --preset preview`.

## Troubleshooting

- **Chat request failed:** ensure OVMS is running, the model is `AVAILABLE`,
  and `S2V_LLM_URL` and `S2V_LLM_MODEL` match it.
- **Video model not found:** run `convert_model.py` in the project environment
  and check `S2V_MODELS_DIR` and `S2V_MODEL_PRECISION`.
- **GPU unavailable:** check Intel drivers and
  `python -c "import openvino as ov; print(ov.Core().available_devices)"`.
- **Long renders:** keep the laptop on power. Outside Docker, the renderer requests
  a sleep inhibitor, but interruption can still occur. Completed shots remain in the
  output directory. The CLI has a `--resume` option; only reuse an output
  directory with the original script and preset.
- **PowerShell blocks setup/start scripts:** follow your organization's script
  execution policy. The direct Python UI command above does not launch OVMS.

## Components and licenses

The UI uses Gradio; the LLM is served by Intel OpenVINO Model Server. The video
pipeline is adapted from Intel's
[OpenVINO notebooks](https://github.com/openvinotoolkit/openvino_notebooks).
Consult the respective model and software licenses before deployment.
