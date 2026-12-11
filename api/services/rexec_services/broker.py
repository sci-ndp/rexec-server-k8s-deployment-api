"""
How servers and clients reach the Rexec broker: the in-cluster address servers
connect to, the id each server connects with, and the external endpoint for clients.
"""

from __future__ import annotations

import hashlib
import hmac

from api.config.rexec_settings import RexecSettings, rexec_settings

from .kube import get_kubernetes_clients, get_nodeport_endpoint


def broker_internal_address(settings: RexecSettings) -> str:
    """In-cluster DNS name of the broker Service that Rexec servers connect to."""
    return (
        f"{settings.broker_service_name}"
        f".{settings.broker_namespace}"
        f".svc.cluster.local"
    )


def server_routing_id(user_id: str, settings: RexecSettings) -> str:
    """
    Id the server uses to connect to the broker: HMAC-SHA256(REXEC_ROUTING_KEY, user_id)
    in hex, so only this user's server knows it. Must match the broker's _server_id.
    Without a key it is the plain user id (old behavior).
    """
    if not settings.routing_key:
        return user_id
    return hmac.new(
        settings.routing_key.encode("utf-8"), user_id.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def get_rexec_broker_config(
    *,
    settings: RexecSettings | None = None,
) -> dict:
    """
    Retrieve broker connection details for an externally reachable broker endpoint.
    """
    resolved_settings = settings or rexec_settings
    clients = get_kubernetes_clients(resolved_settings)

    external_host: str | None = resolved_settings.broker_external_host
    external_port: int | None = resolved_settings.broker_external_port

    if not external_host or not external_port:
        svc_name = resolved_settings.broker_external_service_name
        if svc_name:
            host, node_port = get_nodeport_endpoint(
                clients,
                svc_name,
                resolved_settings.broker_namespace,
            )
            external_host = external_host or host
            external_port = external_port or node_port

    external_url = None
    if external_host and external_port:
        external_url = f"{external_host}:{external_port}"

    return {
        "broker_external_host": external_host,
        "broker_external_port": external_port,
        "broker_external_url": external_url,
    }
