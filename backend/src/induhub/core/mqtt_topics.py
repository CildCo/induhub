from dataclasses import dataclass

DEFAULT_TENANT_CODE = "default"
INBOUND_TYPES = {"telemetry", "event", "command", "command_reply"}
SHADOW_SUFFIXES = {"reported", "desired", "delta"}


@dataclass(frozen=True)
class TopicIdentity:
    tenant_code: str
    device_code: str
    message_type: str
    qualified: bool


def parse_topic(topic: str) -> TopicIdentity | None:
    """Parse an ``iot/v1`` topic into its tenant, device and message type.

    Two topic families are accepted. Legacy topics omit the tenant and resolve
    to the default tenant; qualified topics carry the tenant explicitly. There
    are four accepted shapes:

    - ``iot/v1/{device}/{type}`` (4 parts, legacy)
    - ``iot/v1/{device}/shadow/{suffix}`` (5 parts, legacy shadow)
    - ``iot/v1/{tenant}/{device}/{type}`` (5 parts, qualified)
    - ``iot/v1/{tenant}/{device}/shadow/{suffix}`` (6 parts, qualified shadow)

    Shadow suffixes are checked before the qualified shape so a legacy shadow
    topic is never mistaken for a tenant/device/type tuple. Anything else
    returns ``None``.
    """
    parts = topic.split("/")
    if len(parts) < 4 or parts[0] != "iot" or parts[1] != "v1":
        return None
    if len(parts) == 4:
        device_code, message_type = parts[2], parts[3]
        if message_type not in INBOUND_TYPES:
            return None
        return TopicIdentity(DEFAULT_TENANT_CODE, device_code, message_type, False)
    if len(parts) == 5:
        device_code = parts[2]
        if parts[3] == "shadow" and parts[4] in SHADOW_SUFFIXES:
            return TopicIdentity(
                DEFAULT_TENANT_CODE,
                device_code,
                f"shadow/{parts[4]}",
                False,
            )
        tenant_code, device_code, message_type = parts[2], parts[3], parts[4]
        if message_type not in INBOUND_TYPES:
            return None
        return TopicIdentity(tenant_code, device_code, message_type, True)
    if len(parts) == 6:
        tenant_code, device_code = parts[2], parts[3]
        if parts[4] == "shadow" and parts[5] in SHADOW_SUFFIXES:
            return TopicIdentity(
                tenant_code,
                device_code,
                f"shadow/{parts[5]}",
                True,
            )
    return None


def device_topic(tenant_code: str, device_code: str, suffix: str) -> str:
    """Build a device topic, keeping the legacy shape for the default tenant."""
    if tenant_code == DEFAULT_TENANT_CODE:
        return f"iot/v1/{device_code}/{suffix}"
    return f"iot/v1/{tenant_code}/{device_code}/{suffix}"
