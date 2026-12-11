"""
Create and delete a user's Rexec server on Kubernetes.

Each user gets one namespace (namespace_prefix + user id) holding the server's
Deployment and the ConfigMap with its requirements.
"""

from __future__ import annotations

from typing import Iterable

from api.config.rexec_settings import RexecSettings, rexec_settings

from .kube import (
    apply_manifest,
    delete_namespace,
    deployment_with_digest_exists,
    get_kubernetes_clients,
    namespace_exists,
    wait_for_namespace,
)
from .manifests import namespace_manifest, requirements_configmap, server_manifests
from .requirements import load_base_requirements, parse_requirements, requirements_digest


def _user_namespace(user_id: str, settings: RexecSettings) -> str:
    return f"{settings.namespace_prefix}{user_id}"


def create_rexec_server_resources(
    group_id: str,
    user_id: str,
    requirements: Iterable[str],
    *,
    force_reinstall: bool = False,
    settings: RexecSettings | None = None,
) -> str:
    """
    Create the Kubernetes resources required for a user's dedicated Rexec server.
    """
    resolved_settings = settings or rexec_settings
    clients = get_kubernetes_clients(resolved_settings)

    namespace = _user_namespace(user_id, resolved_settings)

    # Check if the namespace already exists
    # If not, create it
    namespace_present = namespace_exists(clients, namespace)
    if not namespace_present:
        apply_manifest(clients, namespace_manifest(namespace), namespace=namespace)
        wait_for_namespace(
            clients,
            namespace,
            resolved_settings.namespace_wait_timeout_seconds,
        )

    # Parse the user input requirements
    # to separate the Python version from other packages and validate them
    python_version, user_requirements = parse_requirements(requirements)
    digest = requirements_digest(python_version, user_requirements)

    # Check if a deployment with the same requirements already exists
    # If it does, return a message indicating that the server already exists
    if namespace_present and deployment_with_digest_exists(clients, namespace, digest):
        return (
            f"No changes: a Rexec server with these exact requirements is "
            f"already running for user {user_id}."
        )

    # Requirements are shipped to the pod as a mounted file
    # rather than interpolated into a shell command
    configmap_name = f"rexec-server-requirements-{digest[:12]}"
    configmap = requirements_configmap(
        namespace, configmap_name, [*load_base_requirements(), *user_requirements]
    )
    apply_manifest(clients, configmap, namespace=namespace)

    deployment_outcome: str | None = None
    for manifest in server_manifests(
        namespace, digest, python_version, configmap_name, user_id, resolved_settings
    ):
        if manifest.get("kind") == "Deployment":
            deployment_outcome = apply_manifest(
                clients, manifest, namespace=namespace, force_reinstall=force_reinstall,
            )
        else:
            apply_manifest(clients, manifest, namespace=namespace)

    if deployment_outcome == "replaced":
        return (
            f"Rexec server for user {user_id} was replaced with the new "
            f"requirements; the job it was previously running was interrupted."
        )
    return f"Remote Execution server created for user: {user_id}"


def delete_rexec_server_resources(
    user_id: str,
    *,
    settings: RexecSettings | None = None,
) -> str:
    """
    Delete the Kubernetes resources for a user's dedicated Rexec server.

    Removes the user's namespace, which cascades to the Deployment, Service,
    and any other resources created during provisioning. Idempotent: a missing
    namespace is reported as "no server found" rather than an error.
    """
    resolved_settings = settings or rexec_settings
    clients = get_kubernetes_clients(resolved_settings)

    namespace = _user_namespace(user_id, resolved_settings)

    if not namespace_exists(clients, namespace):
        return f"No remote execution server found for user: {user_id}"

    delete_namespace(clients, namespace)
    return f"Remote Execution server deleted for user: {user_id}"
