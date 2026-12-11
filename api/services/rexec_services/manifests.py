"""
Kubernetes manifests for a user's Rexec server: its namespace, the ConfigMap with its
requirements, and the objects in data/rexec-server-deployment.yaml filled in for the user.
"""

from __future__ import annotations

from pathlib import Path
from typing import List

import yaml

from api.config.rexec_settings import RexecSettings

from .broker import broker_internal_address, server_routing_id
from .exceptions import RexecConfigurationError

DATA_DIR = Path(__file__).parent / "data"


def load_yaml_documents(file_path: Path) -> List[dict]:
    """Load one or more YAML documents from a path."""
    if not file_path.exists():
        raise RexecConfigurationError(f"Manifest file not found: {file_path}")

    with file_path.open("r", encoding="utf-8") as handle:
        return [doc for doc in yaml.safe_load_all(handle) if doc]


def namespace_manifest(namespace: str) -> dict:
    return {
        "apiVersion": "v1",
        "kind": "Namespace",
        "metadata": {"name": namespace},
    }


def requirements_configmap(namespace: str, name: str, requirements: List[str]) -> dict:
    """ConfigMap with the requirements.txt the server pod installs from."""
    return {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": {"name": name, "namespace": namespace},
        "data": {"requirements.txt": "\n".join(requirements) + "\n"},
    }


def server_manifests(
    namespace: str,
    digest: str,
    python_version: str,
    configmap_name: str,
    user_id: str,
    settings: RexecSettings,
) -> List[dict]:
    """
    Load the server's manifests and place them in the user's namespace, filling in
    the Deployment (see _prepare_deployment_manifest).
    """
    manifests = load_yaml_documents(DATA_DIR / settings.deployment_manifest_name)
    broker_addr = broker_internal_address(settings)

    for manifest in manifests:
        if manifest.get("kind") == "Deployment":
            _prepare_deployment_manifest(
                manifest,
                namespace,
                digest,
                python_version,
                broker_addr,
                user_id,
                configmap_name,
                settings,
            )
        else:
            manifest.setdefault("metadata", {})["namespace"] = namespace

    return manifests


def _prepare_deployment_manifest(
    manifest: dict,
    namespace: str,
    digest: str,
    python_version: str,
    broker_addr: str,
    user_id: str,
    configmap_name: str,
    settings: RexecSettings,
) -> dict:
    """
    Mutate a deployment manifest in-place with namespace, labels, image, and env vars
    """
    manifest.setdefault("metadata", {})
    manifest["metadata"]["namespace"] = namespace

    labels = manifest["metadata"].setdefault("labels", {})
    labels["digest"] = digest

    spec = manifest.setdefault("spec", {})
    template = spec.setdefault("template", {})
    template_metadata = template.setdefault("metadata", {})
    template_metadata.setdefault("labels", {})["digest"] = digest

    pod_spec = template.setdefault("spec", {})

    for volume in pod_spec.get("volumes", []):
        if volume.get("name") == "requirements":
            volume.setdefault("configMap", {})["name"] = configmap_name

    containers = pod_spec.setdefault("containers", [])

    for container in containers:
        if container.get("name") != settings.container_name:
            continue

        # Set the container image to the specified Python version
        container["image"] = f"python:{python_version}"

        # Set the id the server connects to the broker with (see server_routing_id)
        env = container.setdefault("env", [])
        if not any(item.get("name") == "REXEC_USER_ID" for item in env):
            env.append({"name": "REXEC_USER_ID", "value": server_routing_id(user_id, settings)})

        container["resources"] = {
            "requests": {
                "cpu": settings.container_cpu_request,
                "memory": settings.container_memory_request,
                "ephemeral-storage": settings.container_ephemeral_storage_request,
            },
            "limits": {
                "cpu": settings.container_cpu_limit,
                "memory": settings.container_memory_limit,
                "ephemeral-storage": settings.container_ephemeral_storage_limit,
            },
        }

        command = container.get("command")
        if command and isinstance(command, list) and command:
            command[-1] = (
                command[-1]
                .replace("${broker_addr}", broker_addr)
                .replace("${broker_port}", str(settings.broker_port))
            )

    return manifest
