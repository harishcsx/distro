"""DenseNet-121 (CheXNet-style) with 14 sigmoid outputs."""

from __future__ import annotations

import logging
import os

import torch
import torch.nn as nn
import torchvision

from ml.labels import NUM_CLASSES

log = logging.getLogger(__name__)

# torchvision's weights host may be unreachable from locked-down sites; the
# identical torchvision ImageNet weights are mirrored on Hugging Face (timm).
HF_REPO = "timm/densenet121.tv_in1k"


def _load_imagenet_state() -> dict | None:
    try:
        from torchvision.models import DenseNet121_Weights

        return DenseNet121_Weights.IMAGENET1K_V1.get_state_dict(progress=False)
    except Exception as exc:  # noqa: BLE001
        log.info("torchvision weights unavailable (%s); trying HF mirror", exc)
    try:
        from huggingface_hub import hf_hub_download
        from safetensors.torch import load_file

        return load_file(hf_hub_download(HF_REPO, "model.safetensors"))
    except Exception as exc:  # noqa: BLE001
        log.warning("ImageNet weights unavailable (%s); using random init", exc)
        return None


class RadioFedNet(nn.Module):
    """DenseNet-121 backbone + dropout + linear head producing 14 logits."""

    def __init__(self, pretrained: bool = True, dropout: float = 0.2):
        super().__init__()
        net = torchvision.models.densenet121()
        if pretrained and os.environ.get("RADIOFED_NO_PRETRAINED") != "1":
            state = _load_imagenet_state()
            if state is not None:
                net.load_state_dict(state)
        self.features = net.features
        self.dropout = nn.Dropout(dropout)
        self.classifier = nn.Linear(net.classifier.in_features, NUM_CLASSES)

    def embed(self, x: torch.Tensor) -> torch.Tensor:
        f = torch.relu(self.features(x))
        return torch.flatten(nn.functional.adaptive_avg_pool2d(f, 1), 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.classifier(self.dropout(self.embed(x)))


def build_model(pretrained: bool = True) -> RadioFedNet:
    return RadioFedNet(pretrained=pretrained)


def gradcam_target_layer(model: RadioFedNet) -> nn.Module:
    """Last dense block's final norm (output of the last dense block)."""
    return model.features.norm5
