"""ComfyUI API-format graphs, mirroring the official ComfyUI templates:

- Turnaround: template_qwen_multiangle.app.json (Qwen-Image-Edit-2511 + fal Multiple-Angles
  LoRA + Lightning 4-step LoRA).
- Motion: video_wan2_2_14B_flf2v.json, "fp8_scaled + 4steps LoRA" branch.

Only core ComfyUI nodes are used, so no custom node installs are needed.
"""
from __future__ import annotations

from typing import Any

from .config import Config

QWEN_UNET = "qwen_image_edit_2511_int8_convrot.safetensors"
QWEN_CLIP = "qwen_2.5_vl_7b_fp8_scaled.safetensors"
QWEN_VAE = "qwen_image_vae.safetensors"
QWEN_LIGHTNING = "Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors"
QWEN_ANGLES = "qwen-image-edit-2511-multiple-angles-lora.safetensors"

WAN_HIGH = "wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors"
WAN_LOW = "wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors"
WAN_LORA_HIGH = "wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors"
WAN_LORA_LOW = "wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors"
WAN_VAE = "wan_2.1_vae.safetensors"
WAN_CLIP = "umt5_xxl_fp8_e4m3fn_scaled.safetensors"

OUTPUT_NODE = "save"


def angle_prompt(cfg: Config, direction: str) -> str:
    t = cfg.turnaround
    return f"<sks> {t['angles'][direction]} {t['elevation']} {t['distance']}"


def turnaround_graph(cfg: Config, image_name: str, direction: str, seed: int) -> dict[str, Any]:
    t = cfg.turnaround
    prompt = angle_prompt(cfg, direction)
    return {
        "_forge": {"kind": "turnaround", "image": image_name, "seed": seed, "direction": direction},
        "unet": {"class_type": "UNETLoader", "inputs": {"unet_name": QWEN_UNET, "weight_dtype": "default"}},
        "angles": {"class_type": "LoraLoaderModelOnly",
                   "inputs": {"model": ["unet", 0], "lora_name": QWEN_ANGLES,
                              "strength_model": float(t["angle_lora_strength"])}},
        "sampling": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["angles", 0], "shift": 3.1}},
        "cfgnorm": {"class_type": "CFGNorm", "inputs": {"model": ["sampling", 0], "strength": 1.0}},
        "lightning": {"class_type": "LoraLoaderModelOnly",
                      "inputs": {"model": ["cfgnorm", 0], "lora_name": QWEN_LIGHTNING, "strength_model": 1.0}},
        "clip": {"class_type": "CLIPLoader",
                 "inputs": {"clip_name": QWEN_CLIP, "type": "qwen_image", "device": "default"}},
        "vae": {"class_type": "VAELoader", "inputs": {"vae_name": QWEN_VAE}},
        "load": {"class_type": "LoadImage", "inputs": {"image": image_name}},
        "scale": {"class_type": "FluxKontextImageScale", "inputs": {"image": ["load", 0]}},
        "pos": {"class_type": "TextEncodeQwenImageEditPlus",
                "inputs": {"clip": ["clip", 0], "prompt": prompt, "vae": ["vae", 0], "image1": ["scale", 0]}},
        "neg": {"class_type": "TextEncodeQwenImageEditPlus",
                "inputs": {"clip": ["clip", 0], "prompt": "", "vae": ["vae", 0], "image1": ["scale", 0]}},
        "pos_ref": {"class_type": "FluxKontextMultiReferenceLatentMethod",
                    "inputs": {"conditioning": ["pos", 0], "reference_latents_method": "index_timestep_zero"}},
        "neg_ref": {"class_type": "FluxKontextMultiReferenceLatentMethod",
                    "inputs": {"conditioning": ["neg", 0], "reference_latents_method": "index_timestep_zero"}},
        "latent": {"class_type": "VAEEncode", "inputs": {"pixels": ["scale", 0], "vae": ["vae", 0]}},
        "sampler": {"class_type": "KSampler",
                    "inputs": {"model": ["lightning", 0], "seed": seed, "steps": int(t["steps"]),
                               "cfg": float(t["cfg"]), "sampler_name": "euler", "scheduler": "simple",
                               "positive": ["pos_ref", 0], "negative": ["neg_ref", 0],
                               "latent_image": ["latent", 0], "denoise": 1.0}},
        "decode": {"class_type": "VAEDecode", "inputs": {"samples": ["sampler", 0], "vae": ["vae", 0]}},
        OUTPUT_NODE: {"class_type": "SaveImage",
                      "inputs": {"images": ["decode", 0], "filename_prefix": f"forge/turn_{direction}"}},
    }


def motion_prompt(cfg: Config, action: str, direction: str) -> str:
    v = cfg.video
    a = cfg.actions[action]
    return " ".join(f"{a.prompt}. {v['direction_hint'][direction]}. {v['style']}".split())


def motion_graph(cfg: Config, action: str, direction: str, start_name: str,
                 end_name: str | None, seed: int) -> dict[str, Any]:
    v = cfg.video
    a = cfg.actions[action]
    steps = int(v["steps"])
    split = steps // 2
    flf_inputs: dict[str, Any] = {
        "positive": ["pos", 0], "negative": ["neg", 0], "vae": ["vae", 0],
        "width": cfg.hd_canvas, "height": cfg.hd_canvas, "length": a.frames, "batch_size": 1,
        "start_image": ["start", 0],
    }
    graph: dict[str, Any] = {
        "_forge": {"kind": "motion", "image": start_name, "seed": seed, "length": a.frames,
                   "end_same": end_name is not None, "action": action, "direction": direction},
        "unet_high": {"class_type": "UNETLoader", "inputs": {"unet_name": WAN_HIGH, "weight_dtype": "default"}},
        "unet_low": {"class_type": "UNETLoader", "inputs": {"unet_name": WAN_LOW, "weight_dtype": "default"}},
        "lora_high": {"class_type": "LoraLoaderModelOnly",
                      "inputs": {"model": ["unet_high", 0], "lora_name": WAN_LORA_HIGH, "strength_model": 1.0}},
        "lora_low": {"class_type": "LoraLoaderModelOnly",
                     "inputs": {"model": ["unet_low", 0], "lora_name": WAN_LORA_LOW, "strength_model": 1.0}},
        "shift_high": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["lora_high", 0], "shift": float(v["shift"])}},
        "shift_low": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["lora_low", 0], "shift": float(v["shift"])}},
        "clip": {"class_type": "CLIPLoader", "inputs": {"clip_name": WAN_CLIP, "type": "wan", "device": "default"}},
        "pos": {"class_type": "CLIPTextEncode",
                "inputs": {"clip": ["clip", 0], "text": motion_prompt(cfg, action, direction)}},
        "neg": {"class_type": "CLIPTextEncode",
                "inputs": {"clip": ["clip", 0], "text": " ".join(str(v["negative"]).split())}},
        "vae": {"class_type": "VAELoader", "inputs": {"vae_name": WAN_VAE}},
        "start": {"class_type": "LoadImage", "inputs": {"image": start_name}},
        "flf": {"class_type": "WanFirstLastFrameToVideo", "inputs": flf_inputs},
        "high": {"class_type": "KSamplerAdvanced",
                 "inputs": {"model": ["shift_high", 0], "add_noise": "enable", "noise_seed": seed,
                            "steps": steps, "cfg": float(v["cfg"]), "sampler_name": "euler",
                            "scheduler": "simple", "positive": ["flf", 0], "negative": ["flf", 1],
                            "latent_image": ["flf", 2], "start_at_step": 0, "end_at_step": split,
                            "return_with_leftover_noise": "enable"}},
        "low": {"class_type": "KSamplerAdvanced",
                "inputs": {"model": ["shift_low", 0], "add_noise": "disable", "noise_seed": 0,
                           "steps": steps, "cfg": float(v["cfg"]), "sampler_name": "euler",
                           "scheduler": "simple", "positive": ["flf", 0], "negative": ["flf", 1],
                           "latent_image": ["high", 0], "start_at_step": split, "end_at_step": 10000,
                           "return_with_leftover_noise": "disable"}},
        "decode": {"class_type": "VAEDecode", "inputs": {"samples": ["low", 0], "vae": ["vae", 0]}},
        OUTPUT_NODE: {"class_type": "SaveImage",
                      "inputs": {"images": ["decode", 0], "filename_prefix": f"forge/{action}_{direction}"}},
    }
    if end_name is not None:
        graph["end"] = {"class_type": "LoadImage", "inputs": {"image": end_name}}
        flf_inputs["end_image"] = ["end", 0]
    return graph
