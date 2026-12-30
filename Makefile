S2V_UID := $(shell id -u)
S2V_GID := $(shell id -g)
RENDER_DEVICE ?= /dev/dri/renderD128
RENDER_GID ?= $(shell stat -c '%g' $(RENDER_DEVICE) 2>/dev/null)
S2V_DOCKER_MODELS_DIR ?= ./models
S2V_DOCKER_OUTPUT_DIR ?= ./output
S2V_DOCKER_HF_DIR ?= ./hf-cache
export S2V_UID S2V_GID RENDER_GID S2V_DOCKER_MODELS_DIR S2V_DOCKER_OUTPUT_DIR S2V_DOCKER_HF_DIR
COMPOSE := docker compose

.PHONY: build convert up down logs status gpu-check

build:
	$(COMPOSE) build studio

convert:
	mkdir -p "$(S2V_DOCKER_MODELS_DIR)" "$(S2V_DOCKER_OUTPUT_DIR)" "$(S2V_DOCKER_HF_DIR)"
	$(COMPOSE) run --rm --no-deps studio python convert_model.py

up:
	mkdir -p "$(S2V_DOCKER_MODELS_DIR)" "$(S2V_DOCKER_OUTPUT_DIR)" "$(S2V_DOCKER_HF_DIR)"
	$(COMPOSE) up -d --build
	@echo "Studio: http://127.0.0.1:$${S2V_UI_PORT:-7860} (OVMS model loading may take time)"

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f

status:
	$(COMPOSE) ps

gpu-check:
	mkdir -p "$(S2V_DOCKER_MODELS_DIR)" "$(S2V_DOCKER_OUTPUT_DIR)" "$(S2V_DOCKER_HF_DIR)"
	$(COMPOSE) run --rm --no-deps studio python -c "import openvino as ov; c=ov.Core(); print('Devices:', c.available_devices); assert any(d.startswith('GPU') for d in c.available_devices), 'Intel GPU not detected'"
