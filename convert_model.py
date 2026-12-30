"""One-time download + OpenVINO conversion of Wan2.2-TI2V-5B.

    python convert_model.py                 # INT4 (default, recommended for iGPU)
    python convert_model.py --precision INT8
    python convert_model.py --precision FP16

Needs ~32 GB RAM and ~25 GB disk (checkpoint + IR). Takes 15-40 minutes.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--precision", choices=["FP16", "INT8", "INT4"], default=os.environ.get("S2V_MODEL_PRECISION", "INT4"))
    parser.add_argument("--model-id", default=os.environ.get("S2V_MODEL_ID", "Wan-AI/Wan2.2-TI2V-5B-Diffusers"))
    parser.add_argument("--models-dir", default=None, help="Where to place the converted IR (default: ./models)")
    args = parser.parse_args()

    os.environ["S2V_MODEL_PRECISION"] = args.precision
    os.environ["S2V_MODEL_ID"] = args.model_id
    if args.models_dir:
        os.environ["S2V_MODELS_DIR"] = args.models_dir

    import nncf

    from script2video import config
    from script2video.ov_wan_helper import convert_pipeline

    if args.precision == "INT4":
        compression = {"mode": nncf.CompressWeightsMode.INT4_ASYM, "group_size": 64, "ratio": 1.0}
    elif args.precision == "INT8":
        compression = {"mode": nncf.CompressWeightsMode.INT8_ASYM}
    else:
        compression = None

    print(f"Model:     {config.MODEL_ID}")
    print(f"Precision: {config.MODEL_PRECISION}")
    print(f"Output:    {config.MODEL_DIR}")
    t0 = time.time()
    convert_pipeline(config.MODEL_ID, config.MODEL_DIR, compression_config=compression)
    print(f"Done in {(time.time() - t0) / 60:.1f} min")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
