#!/usr/bin/env python3
"""Verify release acceptance and explicitly scoped, unchanged-core reuse evidence."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path

LOCAL_EVIDENCE_TAG = "v0.4.4"
LOCAL_EVIDENCE_TAGS = {LOCAL_EVIDENCE_TAG, "v0.5.0"}
CANDIDATE_CONTRACT_TAGS = {"v0.6.0", "v0.7.0", "v0.7.1", "v0.7.2", "v0.7.3", "v0.7.4", "v0.7.5", "v0.8.0", "v0.9.0", "v0.10.0", "v0.10.1", "v0.10.2", "v0.10.3", "v0.10.4", "v0.10.5"}
REUSED_CORE_TAG = "v0.5.0"
REUSED_CORE_HASH = "dde70a8d891d97c6837276e9a3daa32016f7ca987e9cc92adec620e0912da94a"
V075_BASELINE_VERSION = "v0.7.4"
V075_BASELINE_COMMIT = "c5838ae836fb1f8482951dbc404a8329d98e5cf5"
V075_BASELINE_RECORD = "docs/release-acceptance/v0.7.4.json"
V075_BASELINE_RECORD_SHA256 = "08dc20a5c1abd6559202cae95925f98394de67243c6ee1d8fd46525b58acf8fa"
V075_BASELINE_CORE_SHA256 = "85531df53bbeea2e7d669190c5398cf2c8528d19d8f1a9dc5c226f3117eccbac"
V075_REVIEWED_SHARED_SHA256 = "efe913197209f92a6f4a754b9c4ea7a0b260a0cc70d3e3a8f240aa6dcdaac41a"
V075_RUNTIME = "holycrab/scripts/holycrab_runtime"
V075_FIXED_CORE_FILES = (
    "bin/holycrab", "holycrab/scripts/holycrab_cli.py",
    "holycrab/scripts/vendor/segno-1.6.6-py3-none-any.whl",
) + tuple(
    f"{V075_RUNTIME}/{module}.py" for module in (
        "__init__", "cli", "downloads", "exports", "lifecycle", "mcp", "media", "presentation",
        "real_human", "results", "skills", "state", "tasks", "transport", "uploads", "workflows",
    )
)
V075_REVIEWED_SHARED_FILES = tuple(
    f"{V075_RUNTIME}/{module}.py" for module in ("capabilities", "generation", "settings")
)
V080_BASELINE_VERSION = "v0.7.5"
V080_BASELINE_COMMIT = "087a4dc72f6d729cf2ce741ee837250490f89a1b"
V080_BASELINE_RECORD_SHA256 = "7dc2dfecd60e90149ec0d31f79e0e00f66d6335de9419e5aca0f5c48802ea5a9"
V080_REVIEWED_AUDIO_FILES = tuple(
    f"{V075_RUNTIME}/{module}.py" for module in (
        "capabilities", "generation", "mcp", "presentation", "results", "settings", "workflows",
    )
)
V080_UNCHANGED_CORE_FILES = tuple(
    name for name in V075_FIXED_CORE_FILES + V075_REVIEWED_SHARED_FILES
    if name not in V080_REVIEWED_AUDIO_FILES
)
V080_UNCHANGED_CORE_SHA256 = "9f8bb676eabc2a831f84ade6c6f4b6a19cd531f9d64f80f9925418ff75e6291d"
V080_REVIEWED_AUDIO_SHA256 = "936e49c3e6a81ec54c04092d6360bdf6ff7c53d977766ef01271fcab7e22dccb"

MODEL_UPDATE_NODES = {"VERSION", "GENERATION_ROUTES", "MODEL_GENERATION_ROUTES", "PUBLIC_ACCOUNT_FIELDS",
                      "public_account_data", "format_terminal_result", "validate_generation_request", "generation_endpoints"}


def unchanged_core_fingerprint(source):
    tree = ast.parse(source)
    tree.body = [node for node in tree.body if not (
        isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in MODEL_UPDATE_NODES
        or isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id in MODEL_UPDATE_NODES for target in node.targets)
    )]
    # AST dump defaults changed in 3.13; serialize stable fields explicitly.
    def canonical(value):
        if isinstance(value, ast.AST):
            return [type(value).__name__, [[name, canonical(item)] for name, item in ast.iter_fields(value)
                    if name != "type_params" or item]]
        if isinstance(value, list):
            return [canonical(item) for item in value]
        if isinstance(value, bytes):
            return ["bytes", value.hex()]
        if value is Ellipsis:
            return ["ellipsis"]
        return value
    return hashlib.sha256(json.dumps(canonical(tree), ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()


def validate_unchanged_core(flow, root):
    evidence = flow.get("unchangedCore")
    if root is None or not isinstance(evidence, dict) or evidence.get("baselineVersion") != "v0.4.4":
        raise ValueError("v0.5.0 reuse requires the checked v0.4.4 core baseline and local source")
    if evidence.get("sha256") != REUSED_CORE_HASH:
        raise ValueError("Unchanged-core evidence does not match the verified baseline")
    actual = unchanged_core_fingerprint((root / "holycrab/scripts/holycrab_cli.py").read_text(encoding="utf-8"))
    if actual != REUSED_CORE_HASH:
        raise ValueError("Real-person/upload or other non-model core code changed; fresh acceptance is required")


def _file_set_sha256(root: Path, names: tuple[str, ...]) -> str:
    hashes = {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in names}
    return hashlib.sha256(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def validate_v075_reused_core(flow, root: Path) -> None:
    if not all(isinstance(flow.get(key), str) and flow[key].strip() for key in ("operator", "confirmedAt", "notes")):
        raise ValueError("v0.7.5 reuse requires explicit operator confirmation")
    if flow.get("baselineVersion") != V075_BASELINE_VERSION or flow.get("baselineCommit") != V075_BASELINE_COMMIT:
        raise ValueError("v0.7.5 reuse requires its pinned v0.7.4 baseline")
    historical = (root / V075_BASELINE_RECORD).read_bytes()
    if hashlib.sha256(historical).hexdigest() != V075_BASELINE_RECORD_SHA256:
        raise ValueError("Pinned v0.7.4 real-person acceptance record changed")
    baseline = json.loads(historical)
    tested = datetime.fromisoformat(baseline["realHumanCoreFlow"]["testedAt"].replace("Z", "+00:00"))
    confirmed = datetime.fromisoformat(flow["confirmedAt"].replace("Z", "+00:00"))
    if confirmed.tzinfo is None or not tested <= confirmed <= datetime.now(timezone.utc) + timedelta(minutes=5):
        raise ValueError("v0.7.5 reuse requires a valid confirmation time after the original test")
    if _file_set_sha256(root, V075_FIXED_CORE_FILES) != V075_BASELINE_CORE_SHA256:
        raise ValueError("Real-person core code changed since v0.7.4")
    if _file_set_sha256(root, V075_REVIEWED_SHARED_FILES) != V075_REVIEWED_SHARED_SHA256:
        raise ValueError("Reviewed v0.7.5 shared generation or settings code changed")


def validate_v080_reused_core(flow, root: Path) -> None:
    if not all(isinstance(flow.get(key), str) and flow[key].strip() for key in ("operator", "confirmedAt", "notes")):
        raise ValueError("v0.8.0 reuse requires explicit operator confirmation")
    if flow.get("baselineVersion") != V080_BASELINE_VERSION or flow.get("baselineCommit") != V080_BASELINE_COMMIT:
        raise ValueError("v0.8.0 reuse requires the pinned v0.7.5 baseline")
    record = (root / f"docs/release-acceptance/{V080_BASELINE_VERSION}.json").read_bytes()
    if hashlib.sha256(record).hexdigest() != V080_BASELINE_RECORD_SHA256:
        raise ValueError("Pinned v0.7.5 real-person acceptance record changed")
    original = (root / V075_BASELINE_RECORD).read_bytes()
    if hashlib.sha256(original).hexdigest() != V075_BASELINE_RECORD_SHA256:
        raise ValueError("Pinned v0.7.4 real-person test record changed")
    baseline = json.loads(record)["realHumanCoreFlow"]
    previous = datetime.fromisoformat(baseline["confirmedAt"].replace("Z", "+00:00"))
    confirmed = datetime.fromisoformat(flow["confirmedAt"].replace("Z", "+00:00"))
    if confirmed.tzinfo is None or not previous <= confirmed <= datetime.now(timezone.utc) + timedelta(minutes=5):
        raise ValueError("v0.8.0 reuse requires a valid confirmation time after v0.7.5")
    audited_modules = {name for name in V080_UNCHANGED_CORE_FILES + V080_REVIEWED_AUDIO_FILES
                       if name.startswith(V075_RUNTIME + "/")}
    actual_modules = {file.relative_to(root).as_posix() for file in (root / V075_RUNTIME).glob("*.py")}
    if actual_modules != audited_modules:
        raise ValueError("v0.8.0 reuse requires the exact audited runtime modules")
    if _file_set_sha256(root, V080_UNCHANGED_CORE_FILES) != V080_UNCHANGED_CORE_SHA256:
        raise ValueError("Real-person core code changed since v0.7.5")
    if _file_set_sha256(root, V080_REVIEWED_AUDIO_FILES) != V080_REVIEWED_AUDIO_SHA256:
        raise ValueError("Reviewed v0.8.0 audio-only runtime changes differ")


def validate_v090_reused_core(flow, root: Path) -> None:
    """Operator-approved reuse for the reviewed HappyWan runtime only."""
    if flow.get("baselineVersion") != "v0.8.0" or flow.get("baselineCommit") != "da057d9b2bdacb8cd9f4f5daf1afb73048c53cab":
        raise ValueError("v0.9.0 reuse requires the pinned v0.8.0 release")
    if not all(isinstance(flow.get(k), str) and flow[k].strip() for k in ("operator", "notes", "confirmedAt")):
        raise ValueError("v0.9.0 reuse requires explicit operator confirmation")
    record = (root / "docs/release-acceptance/v0.8.0.json").read_bytes()
    if hashlib.sha256(record).hexdigest() != "04d6bfac526a6c1beea1eccbc60347cb2921ba2c96d55d25e66b4d4cb99f717d":
        raise ValueError("Pinned v0.8.0 acceptance record changed")
    previous = datetime.fromisoformat(json.loads(record)["realHumanCoreFlow"]["confirmedAt"])
    confirmed = datetime.fromisoformat(flow["confirmedAt"].replace("Z", "+00:00"))
    if confirmed.tzinfo is None or not previous <= confirmed <= datetime.now(timezone.utc) + timedelta(minutes=5):
        raise ValueError("v0.9.0 reuse requires a valid confirmation time after v0.8.0")
    files = V075_FIXED_CORE_FILES + V075_REVIEWED_SHARED_FILES
    audited = {name for name in files if name.startswith(V075_RUNTIME + "/")}
    actual = {p.relative_to(root).as_posix() for p in (root / V075_RUNTIME).rglob("*.py")}
    if actual != audited or _file_set_sha256(root, files) != "cce2ab4dc55350530f7d61848ec8ce5c20883311a0667d6da3bdd4b01d50c260":
        raise ValueError("Reviewed HappyWan runtime changed; fresh acceptance is required")


def validate_pinned_runtime(flow, root: Path, *, baseline, commit, record_hash, runtime_hash, extra_files=()) -> None:
    if flow.get("baselineVersion") != baseline or flow.get("baselineCommit") != commit:
        raise ValueError(f"Reuse requires the pinned {baseline} release")
    if not all(isinstance(flow.get(k), str) and flow[k].strip() for k in ("operator", "notes", "confirmedAt")):
        raise ValueError("Reuse requires explicit operator confirmation")
    record = (root / f"docs/release-acceptance/{baseline}.json").read_bytes()
    if hashlib.sha256(record).hexdigest() != record_hash:
        raise ValueError(f"Pinned {baseline} acceptance record changed")
    previous = datetime.fromisoformat(json.loads(record)["realHumanCoreFlow"]["confirmedAt"])
    confirmed = datetime.fromisoformat(flow["confirmedAt"].replace("Z", "+00:00"))
    if confirmed.tzinfo is None or not previous <= confirmed <= datetime.now(timezone.utc) + timedelta(minutes=5):
        raise ValueError(f"Reuse requires a valid confirmation time after {baseline}")
    files = V075_FIXED_CORE_FILES + V075_REVIEWED_SHARED_FILES + extra_files
    audited = {name for name in files if name.startswith(V075_RUNTIME + "/")}
    actual = {p.relative_to(root).as_posix() for p in (root / V075_RUNTIME).rglob("*.py")}
    if actual != audited or _file_set_sha256(root, files) != runtime_hash:
        raise ValueError("Reviewed runtime changed; fresh acceptance is required")


CONTRACT_FILES = ("holycrab/scripts/holycrab_cli.py", "holycrab/references/capabilities.json",
                  "tools/validate_generate_contract.py")


def validate_contract(record, root):
    if record.get("version") not in LOCAL_EVIDENCE_TAGS:
        raise ValueError("Local contract evidence requires an explicitly authorized release version")
    contract = record.get("generateMainContract")
    if not isinstance(contract, dict) or contract.get("status") != "passed" or contract.get("mode") != "local-synced-main":
        raise ValueError("A passed local Generate main contract record is required")
    local, remote = contract.get("localMainCommit"), contract.get("remoteMainCommit")
    if not isinstance(local, str) or re.fullmatch(r"[0-9a-f]{40}", local) is None or local != remote:
        raise ValueError("Validated local Generate main must match the verified remote main commit")
    datetime.fromisoformat(contract["verifiedAt"].replace("Z", "+00:00"))
    hashes = contract.get("files")
    if not isinstance(hashes, dict) or set(hashes) != set(CONTRACT_FILES):
        raise ValueError("Local contract evidence must identify all validated CLI inputs")
    for relative in CONTRACT_FILES:
        actual = hashlib.sha256((root / relative).read_bytes()).hexdigest()
        if hashes[relative] != actual:
            raise ValueError("Local contract evidence is stale for " + relative + "; rerun the local check")



def evidence_digest(proof):
    value = {key: item for key, item in proof.items() if key != "evidenceSha256"}
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def validate_candidate_contract(record, root):
    """Verify recorded local evidence, not a live read of private remote main."""
    proof = record.get("generateContractCheck")
    expected_mode = 'local-immutable-main-with-seedance-4k' if record.get('version') == 'v0.7.4' else 'local-immutable-main'
    if not isinstance(proof, dict) or proof.get("status") != "passed" or proof.get("mode") != expected_mode:
        raise ValueError("A passed immutable local Generate contract record is required")
    if proof.get("evidenceSha256") != evidence_digest(proof):
        raise ValueError("Generate contract evidence content changed; rerun the strict check")
    commit = proof.get("verifiedMainCommit")
    if not isinstance(commit, str) or re.fullmatch(r"[0-9a-f]{40}", commit) is None:
        raise ValueError("Generate evidence requires an immutable main commit")
    verified = datetime.fromisoformat(proof["verifiedAt"].replace("Z", "+00:00"))
    now = datetime.now(timezone.utc)
    if verified.tzinfo is None or verified > now + timedelta(minutes=5) or now - verified > timedelta(days=7):
        raise ValueError("Generate contract evidence is expired or future-dated; rerun within seven days")
    if proof.get("candidateSha256") != candidate_fingerprint(root) or record.get("candidateSha256") != proof["candidateSha256"]:
        raise ValueError("Generate evidence does not match this exact candidate")
    validator = Path(root) / "tools/validate_generate_contract.py"
    if proof.get("validatorSha256") != hashlib.sha256(validator.read_bytes()).hexdigest():
        raise ValueError("Generate validator changed since the recorded check")
    # Import only for the v0.6.0 contract path; legacy evidence keeps its historical rules.
    try:
        from tools.validate_generate_contract import MIGRATED_AUDIO15_DOC_TAGS, WEBSITE_AUDIO15_DOC, source_paths
    except ModuleNotFoundError:
        from validate_generate_contract import MIGRATED_AUDIO15_DOC_TAGS, WEBSITE_AUDIO15_DOC, source_paths
    migrated_audio15_doc = record.get("version") in MIGRATED_AUDIO15_DOC_TAGS
    if migrated_audio15_doc:
        website = proof.get("websiteAudio15")
        if (not isinstance(website, dict) or website.get("path") != WEBSITE_AUDIO15_DOC
                or re.fullmatch(r"[0-9a-f]{40}", str(website.get("commit", ""))) is None
                or re.fullmatch(r"[0-9a-f]{64}", str(website.get("sha256", ""))) is None):
            raise ValueError("Generate evidence requires the migrated public Audio 1.5 documentation")
    files = proof.get("sourceFiles")
    sources = set(source_paths(migrated_audio15_doc=migrated_audio15_doc, banana3=record.get("version") in {"v0.10.3", "v0.10.4", "v0.10.5"}))
    required = sources - {"client/user-front/src/utils/assetUploadValidation.ts"}
    if not isinstance(files, dict) or not required <= set(files) or set(files) - sources:
        raise ValueError("Generate evidence must identify every validated backend source")
    if any(not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None for value in files.values()):
        raise ValueError("Generate evidence has invalid source hashes")
    if record.get('version') == 'v0.7.4':
        try:
            from tools.validate_generate_contract import SEEDANCE_4K_FILES
        except ModuleNotFoundError:
            from validate_generate_contract import SEEDANCE_4K_FILES
        overlays = proof.get('overlays')
        if not isinstance(overlays, dict) or set(overlays) != {'seedance4k'}:
            raise ValueError('Seedance 4K evidence requires its separate source overlay')
        overlay = overlays['seedance4k']
        if not isinstance(overlay, dict) or re.fullmatch(r'[0-9a-f]{40}', str(overlay.get('commit', ''))) is None:
            raise ValueError('Seedance 4K evidence requires an immutable branch commit')
        hashes = overlay.get('sourceFiles')
        if not isinstance(hashes, dict) or set(hashes) != set(SEEDANCE_4K_FILES) or any(
                re.fullmatch(r'[0-9a-f]{64}', str(value)) is None for value in hashes.values()):
            raise ValueError('Seedance 4K evidence must identify exactly the scoped source files')

def candidate_fingerprint(root):
    """Bind acceptance to all shipped sources and the release/validation machinery."""
    root = Path(root)
    manifest = json.loads((root / "runtime-files.json").read_text())
    paths = {row["source"] for row in manifest["files"]}
    paths.update({".gitattributes", "runtime-files.json", "install.sh", "install.ps1", ".github/workflows/ci.yml",
                  "tools/validate_generate_contract.py", "tools/verify_release_acceptance.py",
                  "tools/refresh_installer_hashes.py"})
    # The acceptance must also become stale if its test runner or fixtures
    # change. Keep the acceptance record itself outside its own fingerprint.
    paths.update(path.relative_to(root).as_posix()
                 for folder in ("tools", "tests", ".github/workflows")
                 for path in (root / folder).rglob("*")
                 if path.is_file() and path.suffix in {".py", ".ps1", ".json", ".txt", ".yml", ".yaml"}
                 and "__pycache__" not in path.parts)
    package = {path.relative_to(root).as_posix() for path in (root / "holycrab/scripts/holycrab_runtime").glob("*.py")}
    if not package or not package.issubset(paths):
        raise ValueError("Candidate runtime inventory is incomplete")
    hashes = {}
    for name in sorted(paths):
        path = root / name
        if not path.resolve().is_relative_to(root.resolve()) or path.is_symlink():
            raise ValueError("Unsafe candidate file path")
        hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashlib.sha256(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def validate(record, tag, *, root=None, contract_only=False):
    if not isinstance(record, dict) or record.get("version") != tag:
        raise ValueError("Manual acceptance version must match the release tag")
    if tag in LOCAL_EVIDENCE_TAGS and root is not None:
        validate_contract(record, root)
    if tag in CANDIDATE_CONTRACT_TAGS and root is not None:
        validate_candidate_contract(record, root)
    if contract_only:
        if (tag not in LOCAL_EVIDENCE_TAGS and tag not in CANDIDATE_CONTRACT_TAGS) or root is None:
            raise ValueError("Local contract mode requires an explicitly authorized release version")
        return
    if tag not in LOCAL_EVIDENCE_TAGS:
        if root is None or json.loads((Path(root) / "runtime-files.json").read_text()).get("version") != tag.removeprefix("v"):
            raise ValueError("Candidate version does not match the acceptance tag")
        if root is None or record.get("candidateSha256") != candidate_fingerprint(root):
            raise ValueError("Fresh acceptance must match this exact candidate; historical waivers do not apply")
    flow = record.get("realHumanCoreFlow")
    if not isinstance(flow, dict):
        raise ValueError("Actual real-person authorization and upload acceptance is still pending; do not release")
    if tag == LOCAL_EVIDENCE_TAG and flow.get("status") == "previously-accepted" and flow.get("retestWaived") is True:
        if not all(isinstance(flow.get(k), str) and flow[k].strip() for k in ("operator", "confirmedAt", "notes")):
            raise ValueError("Reused acceptance requires explicit operator confirmation")
        datetime.fromisoformat(flow["confirmedAt"].replace("Z", "+00:00"))
        return
    if tag == REUSED_CORE_TAG and flow.get("status") == "previously-accepted" and flow.get("retestWaived") is True:
        if not all(isinstance(flow.get(k), str) and flow[k].strip() for k in ("operator", "confirmedAt", "notes")):
            raise ValueError("Reused acceptance requires explicit operator confirmation")
        datetime.fromisoformat(flow["confirmedAt"].replace("Z", "+00:00"))
        validate_unchanged_core(flow, root)
        return
    if tag == "v0.7.5" and flow.get("status") == "previously-accepted" and flow.get("retestWaived") is True:
        validate_v075_reused_core(flow, Path(root))
        return
    if tag == "v0.8.0" and flow.get("status") == "previously-accepted" and flow.get("retestWaived") is True:
        validate_v080_reused_core(flow, Path(root))
        return
    if tag == "v0.9.0" and flow.get("status") == "previously-accepted" and flow.get("retestWaived") is True:
        validate_v090_reused_core(flow, Path(root))
        return
    if tag == "v0.10.0" and flow.get("status") == "previously-accepted" and flow.get("retestWaived") is True:
        validate_pinned_runtime(flow, Path(root), baseline="v0.9.0", commit="c0f00ca911ecb6203c4ce40aabc40073e2f7b5e6",
                                record_hash="86ff90404bd04e7df1a4f1c7dfff30395932a022f6d105296c1d09be7f7a4d8b",
                                runtime_hash="4c27809857d7a8df6cb3caef2407843f6f49be7a8862c3349591f1ded750c563")
        return
    if tag == "v0.10.1" and flow.get("status") == "previously-accepted" and flow.get("retestWaived") is True:
        validate_pinned_runtime(flow, Path(root), baseline="v0.10.0", commit="dd860878d565ec8f4ff0d0aa61433cb6162d62ba",
                                record_hash="4a9b6b1320255f55930ea6fbb0326a66edb4578c2cfa038430ebbacb6dd6a3a7",
                                runtime_hash="830baa348456a4b953d83934e3acb1fa381e831eb6048584a3258c3f145eb29f")
        return
    if tag == "v0.10.2" and flow.get("status") == "previously-accepted" and flow.get("retestWaived") is True:
        validate_pinned_runtime(flow, Path(root), baseline="v0.10.1", commit="2c0ea0a21b826f422f76b1c756658ef261870432",
                                record_hash="20defd9fa7cc15cac4afba631ed9fb401f8f362fcc8c7fcbd14208c9f9c03584",
                                runtime_hash="028175afa10cfb7351f205501ddb50f1541ba4a76146047c30a34cc7698c6de9")
        return
    if tag == "v0.10.3" and flow.get("status") == "previously-accepted" and flow.get("retestWaived") is True:
        validate_pinned_runtime(flow, Path(root), baseline="v0.10.2", commit="3964636f747d2a3e1ff52a4a279b5ff433b8bcc2",
                                record_hash="09339c400420f22962bc077d9b42fe03e7544d06c2b4bc1fe4c83a0970661c97",
                                runtime_hash="a6f07cfd023b67243b4db3d1fe5de38f88212ae85bb4ddba89cb255e7915858a")
        return
    if tag == "v0.10.4" and flow.get("status") == "previously-accepted" and flow.get("retestWaived") is True:
        validate_pinned_runtime(flow, Path(root), baseline="v0.10.3", commit="ab0d65fe445acedb28a1e315d0b0c77189d5a80c",
                                record_hash="26a4fa69e3ed2c150f99d082ba6c253939a27e5a010742ddebb301b4ede9559b",
                                runtime_hash="874f07691fd5f52a68c4aa5c98b14d9d390f1bf42c8571d641f3f414956bf37e")
        return
    if tag == "v0.10.5" and flow.get("status") == "previously-accepted" and flow.get("retestWaived") is True:
        validate_pinned_runtime(flow, Path(root), baseline="v0.10.4", commit="92f37b019854e5ee26663ce41d4370b2550155b3",
                                record_hash="6e2c92e13d26c4bb0851cb9cba8b4d5eb0bf1eeea8724aa4f295a83b20be3fce",
                                runtime_hash="bb64909cd3ad4511db4ee2febe910964775e3791dcd54db0a98acbcc7ebd0e2d", extra_files=(f"{V075_RUNTIME}/library.py",))
        return
    if flow.get("status") != "passed":
        raise ValueError("Actual real-person authorization and upload acceptance is still pending; do not release")
    if not all(isinstance(flow.get(k), str) and flow[k].strip() for k in ("operator", "testedAt", "notes")):
        raise ValueError("Manual acceptance requires an operator, test time and non-sensitive outcome notes")
    datetime.fromisoformat(flow["testedAt"].replace("Z", "+00:00"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("--record", type=Path)
    parser.add_argument("--contract-only", action="store_true", help="Verify synchronized local main evidence for an explicitly authorized release")
    parser.add_argument("--fingerprint", action="store_true", help="Print the current candidate fingerprint; does not approve acceptance")
    args = parser.parse_args()
    if args.fingerprint:
        print(candidate_fingerprint(Path(__file__).resolve().parents[1]))
        return
    path = args.record or Path(__file__).resolve().parents[1] / f"docs/release-acceptance/{args.tag}.json"
    try:
        validate(json.loads(path.read_text(encoding="utf-8")), args.tag,
                 root=Path(__file__).resolve().parents[1], contract_only=args.contract_only)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.exit(1, str(error) + "\n")
    print(("Recorded local Generate contract verified for " if args.contract_only else "Release acceptance verified for ") + args.tag)


if __name__ == "__main__":
    main()
