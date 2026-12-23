"""Fetch the Kokoro model and its English voices from Hugging Face into kokoro/model."""
import os
from pathlib import Path

DEST = Path(__file__).resolve().parent / "model"
os.environ["HF_HOME"] = str(DEST / ".hf")  # keep every download inside this folder
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

from huggingface_hub import snapshot_download  # imported here: it reads HF_HOME on import

REPO = "mlx-community/Kokoro-82M-bf16"
REVISION = "a71e4d38b236d968966a2002c4c895dbd12b1c3c"  # pinned

snapshot_download(REPO, revision=REVISION, local_dir=DEST,
                  allow_patterns=["config.json", "kokoro-v1_0.safetensors", "voices/a*.safetensors", "voices/b*.safetensors"])
print(f"[OK] model in {DEST}")
