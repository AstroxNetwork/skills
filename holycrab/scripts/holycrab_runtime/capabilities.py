"""HolyCrab capabilities responsibilities."""
from __future__ import annotations
from . import results as _results

from collections import Counter
import copy
import json
import math
import os
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from . import settings as _settings
from . import state as _state
from . import tasks as _tasks

def capabilities_path() -> Path:
    if "HOLYCRAB_CAPABILITIES_PATH" in os.environ:
        raise SystemExit(
            "Capability overrides are not supported. Run `" + _results.clear_environment_command("HOLYCRAB_CAPABILITIES_PATH") + "` and try again."
        )
    candidates = [
        Path(str(_settings.RUNTIME_ROOT / "holycrab_cli.py")).resolve().parents[1] / "references" / "capabilities.json",
        Path(str(_settings.RUNTIME_ROOT / "holycrab_cli.py")).resolve().parent / "references" / "capabilities.json",
    ]
    for candidate in candidates:
        if candidate and candidate.is_file():
            return candidate
    raise SystemExit("HolyCrab capability manifest is missing; reinstall the CLI")


@contextmanager
def capability_operation():
    """Release-local snapshot, shared only inside this CLI command or MCP call."""
    token = _settings._CAPABILITY_OPERATION.set({})
    try:
        yield
    finally:
        _settings._CAPABILITY_OPERATION.reset(token)


def _capability_manifest() -> dict[str, Any]:
    cache = _settings._CAPABILITY_OPERATION.get()
    if cache is not None and "manifest" in cache:
        return cache["manifest"]
    value = _state.read_json_file(capabilities_path(), {})
    if not isinstance(value, dict):
        raise SystemExit("HolyCrab capability manifest is invalid")
    if cache is not None:
        cache["manifest"] = value
    return value


def load_capabilities() -> dict[str, Any]:
    return copy.deepcopy(_capability_manifest())


def all_models() -> list[dict[str, Any]]:
    cache = _settings._CAPABILITY_OPERATION.get()
    if cache is not None and "models" in cache:
        return copy.deepcopy(cache["models"])
    manifest = _capability_manifest()
    source = manifest.get("source")
    if not isinstance(source, dict):
        raise SystemExit("HolyCrab capability snapshot metadata is missing")
    snapshot_version = source.get("version")
    published_at = source.get("publishedAt")
    if not isinstance(snapshot_version, str) or not isinstance(published_at, str):
        raise SystemExit("HolyCrab capability snapshot version is missing")
    schemas = manifest.get("requestSchemas")
    if not isinstance(schemas, dict):
        raise SystemExit("HolyCrab capability request schemas are missing")
    output = []
    for kind, group in (("video", "videoModels"), ("image", "imageModels"), ("audio", "audioModels")):
        for model in manifest.get(group, []):
            resolved = {
                "kind": kind,
                "capabilitySnapshotVersion": snapshot_version,
                "capabilitySnapshotPublishedAt": published_at,
                **model,
            }
            schema_ref = resolved.pop("requestSchemaRef", None)
            schema = schemas.get(schema_ref)
            if not isinstance(schema, dict):
                raise SystemExit(f"HolyCrab capability schema is missing: {schema_ref}")
            resolved["requestSchema"] = schema
            final_ref = resolved.pop("finalRequestSchemaRef", None)
            if final_ref:
                resolved["finalRequestSchema"] = schemas[final_ref]
            output.append(resolved)
    if cache is not None:
        cache["models"] = output
        cache["modelIndex"] = {model["id"]: model for model in output}
    return copy.deepcopy(output)


def capability_snapshot() -> dict[str, Any]:
    try:
        status, response, account = _tasks.query_account()
    except OSError:
        raise ValueError("Could not read account information. Please retry.") from None
    if status in (401, 403) or (isinstance(response, dict) and str(response.get("code")) in ("401", "403")):
        raise ValueError("Connect your account with `holycrab setup`.")
    disabled = account.get("disabled_models") if account is not None else None
    if not isinstance(disabled, list) or not all(isinstance(item, str) and item.strip() for item in disabled):
        raise ValueError("Could not read account information. Please retry.")
    hidden = {_canonical_model_id(item.strip()).casefold() for item in disabled}
    models = all_models()
    first = models[0] if models else {}
    models = [model for model in models if model["id"].casefold() not in hidden]
    for model in models:
        for name in ("requestSchema", "finalRequestSchema"):
            field = model.get(name, {}).get("properties", {}).get("model", {})
            if "enum" in field:
                field["enum"] = [item for item in field["enum"] if _canonical_model_id(item).casefold() not in hidden]
    return {
        "snapshotVersion": first.get("capabilitySnapshotVersion"),
        "publishedAt": first.get("capabilitySnapshotPublishedAt"),
        "models": models,
    }


def _canonical_model_id(model_id: str) -> str:
    candidate = model_id.strip().lower()
    return _settings.WAN_MODEL_ALIASES.get(candidate, candidate if candidate in _settings.WAN_MODEL_IDS else model_id)


def account_model(model_id: str) -> dict[str, Any]:
    model_id = _canonical_model_id(model_id.strip())
    for model in capability_snapshot()["models"]:
        if model["id"] == model_id:
            return model
    raise SystemExit("未找到该模型，请运行 `holycrab models list`")


def find_model(model_id: str) -> dict[str, Any]:
    model_id = _canonical_model_id(model_id)
    cache = _settings._CAPABILITY_OPERATION.get()
    if cache is not None:
        if "modelIndex" not in cache:
            all_models()
        if model_id in cache["modelIndex"]:
            return copy.deepcopy(cache["modelIndex"][model_id])
        raise SystemExit(f"Unknown public model: {model_id}. Run `holycrab models list`.")
    for model in all_models():
        if model.get("id") == model_id:
            return model
    raise SystemExit(f"Unknown public model: {model_id}. Run `holycrab models list`.")


def _validate_schema_value(name: str, value: Any, rule: dict[str, Any]) -> None:
    expected = rule.get("type")
    matches = {
        "string": isinstance(value, str),
        "integer": type(value) is int,
        "boolean": type(value) is bool,
        "array": isinstance(value, list),
        "object": isinstance(value, dict),
    }.get(expected, True)
    if not matches:
        raise SystemExit(f"Generation field {name} must be {expected}")
    if "enum" in rule and value not in rule["enum"]:
        raise SystemExit(f"Generation field {name} has an unsupported value")
    if "const" in rule and value != rule["const"]:
        raise SystemExit(f"Generation field {name} must be {rule['const']}")
    if isinstance(value, str):
        length = len(value.encode("utf-16-le", errors="surrogatepass")) // 2 if rule.get("lengthUnit") == "utf16" else len(value)
        if length < rule.get("minLength", 0) or length > rule.get("maxLength", math.inf):
            raise SystemExit(f"Generation field {name} has an invalid length")
    if type(value) is int and (value < rule.get("minimum", -math.inf) or value > rule.get("maximum", math.inf)):
        raise SystemExit(f"Generation field {name} is out of range")
    if isinstance(value, list):
        if len(value) > rule.get("maxItems", math.inf):
            raise SystemExit(f"Generation field {name} contains too many items")
        if rule.get("uniqueItems") and len({json.dumps(item, sort_keys=True) for item in value}) != len(value):
            raise SystemExit(f"Generation field {name} must not contain duplicates")
        item_rule = rule.get("items")
        if isinstance(item_rule, dict):
            for index, item in enumerate(value):
                _validate_schema_value(f"{name}[{index}]", item, item_rule)
    if isinstance(value, dict):
        properties = rule.get("properties", {})
        if rule.get("additionalProperties") is False and set(value) - set(properties):
            raise SystemExit(f"Generation field {name} contains an unsupported property")
        for required in rule.get("required", []):
            if required not in value:
                raise SystemExit(f"Generation field {name} is missing {required}")
        for key, item in value.items():
            if isinstance(properties.get(key), dict):
                _validate_schema_value(f"{name}.{key}", item, properties[key])
        one_of = rule.get("oneOf")
        if isinstance(one_of, list) and not any(
            set(option.get("required", [])).issubset(value)
            for option in one_of if isinstance(option, dict)
        ):
            raise SystemExit(f"Generation field {name} does not match a supported form")


def _magi2_references(payload: dict[str, Any], model: dict[str, Any]) -> list[dict[str, str]]:
    ordered = payload.get("references")
    refs = [] if ordered is None else list(ordered)
    for role, field, limit in (("image", "imageAssetIds", "images"), ("video", "videoAssetIds", "videos")):
        ids = payload.get(field, [])
        if ordered is None:
            refs.extend({"type": role, "assetId": asset_id} for asset_id in ids)
        selected = [ref["assetId"] for ref in refs if ref["type"] == role]
        if ids and ids != selected:
            raise SystemExit(f"Magi-2 {field} must match the ordered references")
        if len(selected) > model["referenceLimits"][limit]:
            raise SystemExit(f"Too many Magi-2 {role} references")
        if any(not asset.strip() or "://" in asset or asset.lstrip().lower().startswith("data:") for asset in selected):
            raise SystemExit("Magi-2 references require uploaded asset IDs")
    return refs


def _validate_happywan(payload: dict[str, Any], model: dict[str, Any]) -> None:
    references = payload.get("references", [])
    if not references and not payload.get("prompt", "").strip():
        raise SystemExit("HappyWan requires a prompt or reference assets")
    if any(not asset.strip() or "://" in asset or asset.lstrip().lower().startswith("data:")
           for asset in (ref["assetId"] for ref in references)):
        raise SystemExit("HappyWan references require uploaded asset IDs")
    counts = Counter(ref["type"] for ref in references)
    if any(count > model["roleLimits"][role] for role, count in counts.items()):
        raise SystemExit("Too many HappyWan references for the selected role")
    has_frames = "first_frame" in counts or "last_frame" in counts
    mode = payload.get("referenceTaskType", "auto")
    if has_frames and any(role.startswith("reference_") for role in counts):
        raise SystemExit("HappyWan frame inputs cannot be combined with reference inputs")
    if (has_frames or not references) and mode != "auto":
        raise SystemExit("HappyWan text and frame inputs require auto mode")
    if mode in ("edit", "extend"):
        if set(counts) != {"reference_video"} or payload.get("ratio") != "adaptive":
            raise SystemExit("HappyWan edit and extend require reference videos and adaptive ratio")
        if mode == "edit" and payload.get("duration") != -1:
            raise SystemExit("HappyWan edit requires duration -1")


def _validate_banana3_image(payload: dict[str, Any], model: dict[str, Any]) -> None:
    mode = payload.get("mode", "reference")
    rules = model["modes"][mode]
    resolution = payload.get("resolution", rules["resolutions"][0])
    if resolution not in rules["resolutions"]:
        raise SystemExit(f"Nano Banana 3 {mode} supports only {', '.join(rules['resolutions'])}")
    ids = payload.get("imageAssetIds", [])
    urls = payload.get("imageUrls", [])
    if ids and urls:
        raise SystemExit("Use imageAssetIds or imageUrls, not both")
    if any(not value.strip() for value in (ids or urls)):
        raise SystemExit("Reference images require nonblank asset IDs or URLs")
    if not rules["minImages"] <= len(ids or urls) <= rules["maxImages"]:
        raise SystemExit(f"Nano Banana 3 {mode} requires {rules['minImages']} to {rules['maxImages']} source images")
    prompt = payload.get("prompt", "").strip()
    if rules["prompt"] == "required" and not prompt:
        raise SystemExit(f"Nano Banana 3 {mode} requires a nonblank prompt")
    if rules["prompt"] == "unsupported" and prompt:
        raise SystemExit("Omit the prompt for Nano Banana 3 upscale")
    if mode != "reference" and payload.get("aspectRatio", "auto") != "auto":
        raise SystemExit("A custom aspectRatio is only available in Nano Banana 3 reference mode")
    if mode != "layers_png" and "layerFormat" in payload:
        raise SystemExit("layerFormat is only available in Nano Banana 3 layers_png mode")


def validate_generation_request(kind: str, payload: dict[str, Any], *, for_estimate: bool = False) -> None:
    if kind == "video" and "sourceDraftTaskUniqId" in payload:
        _validate_schema_value("request", payload, load_capabilities()["requestSchemas"]["seedanceDraftFinal"])
        if not re.fullmatch(r"[A-Za-z0-9]{1,64}", payload["sourceDraftTaskUniqId"]):
            raise SystemExit("Invalid source draft task ID")
        return
    model_id = payload.get("model", "seed-audio-1.0" if kind == "audio" else None)
    model = find_model(model_id) if isinstance(model_id, str) else None
    if not isinstance(model, dict) or model.get("kind") != kind:
        raise SystemExit(f"Generation request does not select a {kind} model")
    schema = model.get("requestSchema")
    if not isinstance(schema, dict):
        raise SystemExit("Generation capability schema is missing")
    allowed = schema.get("properties", {})
    unknown = set(payload) - set(allowed)
    if schema.get("additionalProperties") is False and unknown:
        raise SystemExit(f"Unsupported generation field: {sorted(unknown)[0]}")
    kling_image = model["id"] == "kling-image-4.0"
    missing = [name for name in schema.get("required", []) if name not in payload
               and not (kling_image and for_estimate and name == "prompt")]
    if missing:
        raise SystemExit(f"Missing required generation field: {missing[0]}")
    if kind == "audio" and isinstance(payload.get("references"), list):
        if any(isinstance(item, dict) and set(item) & {"speaker", "audio_data", "image_data"} for item in payload["references"]):
            raise SystemExit("Legacy audio sources are no longer supported; upload the reference and use {assetId, type}, or provide an audio_url/image_url URL")
    for name, value in payload.items():
        rule = allowed.get(name)
        if isinstance(rule, dict):
            _validate_schema_value(name, value, rule)

    if model["id"] == "magi-2":
        if not payload["prompt"].strip():
            raise SystemExit("Magi-2 requires a nonblank prompt")
        if not re.fullmatch(allowed["aspectRatio"]["pattern"], payload.get("aspectRatio", model["defaults"]["aspectRatio"])):
            raise SystemExit("Magi-2 aspectRatio must contain two positive integers separated by ':'")
        _magi2_references(payload, model)
        return

    if model["id"] in _settings.HAPPYWAN_MODEL_IDS:
        _validate_happywan(payload, model)
        return

    if model["id"] == _settings.SEED_AUDIO_15_MODEL:
        _validate_seed_audio_15(payload, model)
        return

    if kind == "audio":
        for reference in payload.get("references", []) or []:
            sources = [name for name in ("assetId", "audio_url", "image_url") if name in reference]
            if len(sources) != 1 or not isinstance(reference[sources[0]], str) or not reference[sources[0]].strip():
                raise SystemExit("Each audio reference must provide exactly one nonempty assetId or URL")
            if sources[0] == "assetId" and reference.get("type") not in {"audio", "image"}:
                raise SystemExit("Audio assetId references require type audio or image")
            if sources[0] != "assetId" and "type" in reference:
                raise SystemExit("Use type only with an audio reference assetId")

    model_id = model["id"]
    if model_id == _settings.BANANA3_IMAGE_MODEL:
        _validate_banana3_image(payload, model)
        return
    if kling_image:
        prompt = payload.get("prompt", "").strip()
        ascii_count = sum(ord(character) < 128 for character in prompt)
        if (not for_estimate and not prompt) or ascii_count * 21 + (len(prompt) - ascii_count) * 50 > 1_050_000:
            raise SystemExit("Kling Image prompt is blank or exceeds its weighted length limit")
        count_field = "n" if payload.get("resultType", "single") == "series" else "seriesAmount"
        if count_field in payload:
            raise SystemExit(f"Kling Image {count_field} conflicts with the selected resultType")
        references = payload.get("references", [])
        ids = [reference["id"] for reference in references]
        if (len(set(ids)) != len(ids) or any(not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", identifier) for identifier in ids)
                or any(not reference["assetId"].strip() for reference in references)):
            raise SystemExit("Kling Image references require nonempty asset IDs and unique reference IDs starting with an ASCII letter")
        return
    if model_id.startswith("kling-"):
        prompt = payload["prompt"].strip()
        english = sum(ord(c) < 128 for c in prompt)
        if not prompt or english * 11000 + (len(prompt)-english) * 26000 > 286000000:
            raise SystemExit("Kling prompt exceeds weighted length limit")
        refs = payload.get("references", [])
        ids = [r["id"].strip() for r in refs]
        if len(set(ids)) != len(ids) or any(not all(c.isalpha() or c.isdecimal() or c in "_-" for c in i) or len(i)>64 for i in ids):
            raise SystemExit("Kling reference IDs must be unique letters, numbers, underscores or hyphens")
        if any(not r["assetId"].strip() for r in refs): raise SystemExit("Empty asset ID")
        images = sum(r["type"] in {"first_frame","middle_frame","last_frame","refer_image"} for r in refs)
        videos = sum(r["type"] in {"feature_video","base_video"} for r in refs)
        voices = sum(r["type"] == "voice" for r in refs)
        if len(refs)>15 or images>10 or videos>5 or voices>3 or any(sum(r["type"]==role for r in refs)>1 for role in ["first_frame","last_frame","base_video"]):
            raise SystemExit("Kling reference count exceeds limit")
        if payload.get("audio")=="original" and (not videos or voices): raise SystemExit("Original audio requires video and excludes voice references")
    if payload.get("draft") and (model_id != "dreamina-seedance-2-5-260628" or payload.get("resolution") != "480p"):
        raise SystemExit("Draft requires Seedance 2.5 at 480p")
    if model_id in {"MiniMax-H3-Image", "MiniMax-H3-Image-Highspeed"}:
        size = payload.get("size", "auto")
        fixed = size != "auto"
        if fixed:
            match = re.fullmatch(r"([0-9]{1,8})x([0-9]{1,8})", size)
            if not match: raise SystemExit("Image size must be auto or WIDTHxHEIGHT")
            w,h = map(int,match.groups())
            if not 655360 <= w*h <= 20000000 or min(w,h)<=0 or max(w,h)>3*min(w,h): raise SystemExit("MiniMax image size outside limits")
        else:
            ratio=payload.get("aspectRatio", "auto")
            if ratio != "auto":
                match=re.fullmatch(r"([0-9]{1,3}):([0-9]{1,3})",ratio)
                if not match: raise SystemExit("Invalid aspect ratio")
                x,y=map(int,match.groups())
                if not (1<=x<=300 and 1<=y<=300) or max(x,y)>3*min(x,y): raise SystemExit("Invalid aspect ratio")
        if max(len(payload.get("imageAssetIds", [])), len(payload.get("imageUrls", []))) > 16: raise SystemExit("At most 16 reference images")
        edit_mode=bool(payload.get("imageAssetIds") or payload.get("imageUrls"))
        if payload.get("imageAssetIds") and payload.get("imageUrls"): raise SystemExit("Use imageAssetIds or imageUrls, not both")
        if payload.get("disablePromptEnhanced") and (edit_mode or (not fixed and payload.get("aspectRatio","auto")=="auto")): raise SystemExit("Disabling enhancement requires text-to-image with concrete dimensions or ratio")
        return
    if kind == "image":
        if payload.get("imageAssetIds") and payload.get("imageUrls"):
            raise SystemExit("Use imageAssetIds or imageUrls, not both")
        size = payload.get("size")
        if isinstance(size, str) and size:
            named = {str(item).lower() for item in model.get("sizes", [])}
            if size.lower() not in named:
                match = re.fullmatch(r"(\d+)\s*[xX×]\s*(\d+)", size)
                if not match:
                    raise SystemExit("Image size must be a supported named size or WIDTHxHEIGHT")
                width, height = int(match.group(1)), int(match.group(2))
                custom = model.get("customSize", {})
                pixels = width * height
                if pixels < custom.get("minPixels", 1) or pixels > custom.get("maxPixels", 0):
                    raise SystemExit("Image custom size pixel count is outside the selected model limit")
                if width <= 0 or height <= 0 or not 1 / 16 <= width / height <= 16:
                    raise SystemExit("Image custom size aspect ratio must be between 1:16 and 16:1")
                multiple = custom.get("dimensionMultiple")
                if type(multiple) is int and multiple > 1 and (width % multiple or height % multiple):
                    raise SystemExit(f"Image width and height must be multiples of {multiple}")
        if payload.get("outputFormat") is not None and not model.get("outputFormatSupported"):
            raise SystemExit(f"Model {model['id']} does not support outputFormat")
        resolution = payload.get("resolution")
        if resolution is not None and resolution.upper() not in model.get("sizes", []):
            raise SystemExit(f"Image resolution {resolution} is not supported by {model['id']}")

    if kind == "video":
        resolution = payload.get(model.get("resolutionFieldInRequest", "resolution"))
        if resolution not in model.get("resolutions", []):
            raise SystemExit(f"Resolution {resolution} is not supported by {model['id']}")
        duration = payload.get(model.get("durationFieldInRequest", "duration"))
        explicit_task_type = payload.get("videoTaskType")
        task_type = explicit_task_type or ("frames" if payload.get("firstFrameAssetId") else "reference")
        if task_type not in model.get("taskTypes", ["reference", "frames"]):
            raise SystemExit(f"Video task type {task_type} is not supported by {model['id']}")
        if task_type == "edit":
            if duration != -1:
                raise SystemExit("Seedance edit requests require duration -1")
        else:
            limits = model.get("durationSeconds", {})
            if type(duration) is not int or duration < limits.get("min", 0) or duration > limits.get("max", 0):
                raise SystemExit("Video duration is outside the selected model limit")
        if model.get("rules", {}).get("size1KRequiresSquareRatio") and resolution == "1K" and payload.get("ratio") != "1:1":
            raise SystemExit("Agnes Video 2.5 size 1K requires ratio 1:1")
        if model_id in _settings.WAN_MODEL_IDS and not payload.get("prompt", "").strip():
            raise SystemExit("WAN 3.0 prompt must not be blank")


def _validate_seed_audio_15(payload: dict[str, Any], model: dict[str, Any]) -> None:
    operation = model["operations"][payload["operation"]]
    for field in operation["required"]:
        if field not in payload:
            raise SystemExit(f"Missing required generation field: {field}")
    for field in operation["excluded"]:
        if field in payload:
            raise SystemExit(f"Generation field {field} must be omitted for {payload['operation']}")

    prompt = payload.get("textPrompt", "")
    if "textPrompt" in operation["required"] and not prompt.strip():
        raise SystemExit("Seed Audio 1.5 textPrompt must not be blank")
    audio_ids = payload.get("referenceAudioAssetIds", [])
    if len(audio_ids) > model["referenceLimits"]["audio"]:
        raise SystemExit("Seed Audio 1.5 accepts at most six reference audio assets")
    image_id = payload.get("referenceImageAssetId")
    if image_id and (audio_ids or "sourceVideoAssetId" in payload):
        raise SystemExit("Seed Audio 1.5 reference image must be the sole reference")

    for field in ("referenceImageAssetId", "sourceVideoAssetId", "sourceAudioAssetId"):
        if field in payload and not payload[field].strip():
            raise SystemExit(f"Generation field {field} must be a nonempty asset ID")
    if any(not asset_id.strip() for asset_id in audio_ids):
        raise SystemExit("Seed Audio 1.5 referenceAudioAssetIds must contain nonempty asset IDs")
    for pair in payload.get("dubbingConfig", {}).get("glossaries", []):
        if not pair["source"].strip() or not pair["target"].strip():
            raise SystemExit("Seed Audio 1.5 glossary source and target must not be blank")
    for labels, count in (("Image|图片", int(bool(image_id))), ("Audio|音频", len(audio_ids))):
        for mention in re.finditer(rf"@(?:{labels})([1-9][0-9]*)(?![A-Za-z0-9_])", prompt):
            if len(mention[1]) > len(str(count)) or int(mention[1]) > count:
                raise SystemExit(f"Reference {mention[0]} does not match a selected asset")

    config = payload.get("audioConfig", {})
    if config.get("format") == "ogg_opus" and config.get("sampleRate", 48000) != 48000:
        raise SystemExit("Seed Audio 1.5 ogg_opus requires sampleRate 48000")
    if not operation["voiceAdjustments"] and {"speechRate", "loudnessRate", "pitchRate"} & config.keys():
        raise SystemExit(f"Seed Audio 1.5 voice adjustments must be omitted for {payload['operation']}")


def normalize_generation_request(kind: str, payload: dict[str, Any], *, for_estimate: bool = False) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise SystemExit("Generation request must be an object")
    normalized = dict(payload)
    if kind == "audio" and normalized.get("model") == "seed-audio-1.0":
        del normalized["model"]
    if kind == "video" and "sourceDraftTaskUniqId" in normalized:
        validate_generation_request(kind, normalized)
        return normalized
    if kind == "image" and normalized.get("model") == _settings.BANANA3_IMAGE_MODEL:
        mode = normalized.setdefault("mode", "reference")
        if isinstance(normalized.get("resolution"), str):
            normalized["resolution"] = normalized["resolution"].strip().upper()
        if isinstance(normalized.get("prompt"), str):
            normalized["prompt"] = normalized["prompt"].strip()
        validate_generation_request(kind, normalized, for_estimate=for_estimate)
        rules = find_model(_settings.BANANA3_IMAGE_MODEL)["modes"][mode]
        normalized.setdefault("resolution", rules["resolutions"][0])
        if mode == "upscale":
            normalized.pop("prompt", None)
            normalized.pop("aspectRatio", None)
        elif mode == "layers_png":
            normalized.setdefault("layerFormat", "png")
        return normalized
    if kind == "image" and normalized.get("model") == "dola-seedream-5-5-261028":
        if isinstance(normalized.get("size"), str):
            size = normalized["size"].strip()
            normalized["size"] = size.upper() if size.lower() in {"1k", "1.5k", "2k"} else size
        normalized.setdefault("outputFormat", "png")
        if for_estimate and "prompt" not in normalized:
            validate_generation_request(kind, dict(normalized, prompt="credit-estimate"))
            return normalized
    if kind == "image" and str(normalized.get("model", "")).lower() in {"minimax-h3-image", "minimax-h3-image-highspeed"}:
        normalized["model"] = "MiniMax-H3-Image" + ("-Highspeed" if normalized["model"].lower().endswith("highspeed") else "")
        normalized.setdefault("size", "auto")
        normalized.setdefault("n", 1)
        normalized.setdefault("outputFormat", "jpeg")
        normalized["outputFormat"] = normalized["outputFormat"].lower().replace("jpg", "jpeg")
        if "resolution" in normalized: normalized["resolution"] = normalized["resolution"].lower()
        if normalized["size"] != "auto":
            normalized.pop("aspectRatio", None); normalized.pop("area", None)
        normalized["prompt"] = normalized.get("prompt", "").strip()
        if for_estimate and not normalized["prompt"]:
            checked = dict(normalized, prompt="credit-estimate")
            validate_generation_request(kind, checked)
            return normalized
    if kind == "image" and for_estimate and str(normalized.get("model", "")).startswith("seedream-") and not normalized.get("prompt"):
        validate_generation_request(kind, dict(normalized, prompt="credit-estimate"))
        return normalized
    if kind == "image" and normalized.get("model") == "kling-image-4.0":
        normalized.setdefault("resultType", "single")
        normalized.setdefault("resolution", "2k")
        normalized.setdefault("aspectRatio", "auto")
        if normalized["resultType"] == "single":
            normalized.setdefault("n", 1)
        elif normalized["resultType"] == "series":
            normalized.setdefault("seriesAmount", "4")
        if isinstance(normalized.get("prompt"), str):
            normalized["prompt"] = normalized["prompt"].strip()
    if kind == "video" and str(normalized.get("model", "")).startswith("kling-"):
        normalized["model"] = normalized["model"].strip()
        for field in ("prompt", "ratio", "audio"):
            if isinstance(normalized.get(field), str): normalized[field] = normalized[field].strip()
        if isinstance(normalized.get("resolution"), str): normalized["resolution"] = normalized["resolution"].strip().lower()
    if kind == "video":
        model_id = normalized.get("model")
        if model_id in _settings.HAPPYWAN_MODEL_IDS and isinstance(normalized.get("resolution"), str):
            normalized["resolution"] = normalized["resolution"].strip().upper()
        if isinstance(model_id, str) and _canonical_model_id(model_id) in _settings.WAN_MODEL_IDS:
            model_id = normalized["model"] = _canonical_model_id(model_id)
            if isinstance(normalized.get("resolution"), str):
                normalized["resolution"] = normalized["resolution"].strip().lower()
        if not isinstance(model_id, str):
            raise SystemExit("Generation request must include model")
        model = find_model(model_id)
        if model_id == "magi-2":
            for field, default in model["defaults"].items():
                normalized.setdefault(field, default)
            validate_generation_request(kind, normalized, for_estimate=for_estimate)
            normalized["references"] = _magi2_references(normalized, model)
            normalized.pop("imageAssetIds", None)
            normalized.pop("videoAssetIds", None)
            normalized["prompt"] = normalized["prompt"].strip()
            return normalized
        if model_id in {"MiniMax-H3-Highspeed", "MiniMax-H3-Lite"}:
            # Match the server's ratio defaults without duplicating material validation.
            frames = any(isinstance(normalized.get(key), str) and normalized[key].strip()
                         for key in ("firstFrameAssetId", "lastFrameAssetId"))
            references = any(isinstance(normalized.get(key), list) and
                             any(isinstance(item, str) and item.strip() for item in normalized[key])
                             for key in ("imageAssetIds", "videoAssetIds", "audioAssetIds"))
            if frames:
                normalized["ratio"] = "adaptive"
            elif references and not normalized.get("ratio"):
                normalized["ratio"] = "adaptive"
            if not frames and (not references or model["rules"]["referenceRequiresConcreteRatio"]):
                if normalized.get("ratio") not in model["ratios"] or normalized["ratio"] == "adaptive":
                    raise SystemExit(f"{model_id} requires a concrete ratio for this request")
        if model_id in _settings.WAN_MODEL_IDS:
            for name, default in {"duration": 5, "resolution": "1080p", "ratio": "adaptive", "audio": True}.items():
                normalized.setdefault(name, default)
        if model.get("generateAudioSupported") is True and model.get("generateAudioDefault") is True:
            normalized.setdefault("generateAudio", True)
    validate_generation_request(kind, normalized, for_estimate=for_estimate)
    return normalized
