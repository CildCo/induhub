#!/usr/bin/env python3
"""Render the InduHub Helm chart and assert the HA workload settings.

This is a cluster-free check. It runs ``helm template`` with representative
image values and verifies that:

- the API, web, worker and mqtt-worker Deployments render with the replica
  counts configured through ``replicas.*`` (overrides are checked too);
- the stateless API/web/worker Deployments use a zero-downtime rolling
  update strategy and pod anti-affinity;
- the API and worker Deployments set a 30 second termination grace period;
- PodDisruptionBudgets with ``minAvailable: 1`` exist for all multi-replica
  workloads and disappear when a workload is scaled down to one replica;
- backup objects (``induhub-backup`` PersistentVolumeClaim and CronJob) do not
  render by default and appear when ``backup.enabled=true``, with the expected
  schedule, retention command, secret wiring and non-root security context;
- the rendered manifests contain no unresolved or null values.

PyYAML is used when available; otherwise a minimal text assertion is used.
The check exits non-zero with a clear message on the first mismatch.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "charts" / "induhub"

BASE_SET_VALUES = (
    "image.api=example/api:test",
    "image.web=example/web:test",
    "image.worker=example/worker:test",
    "driverHost.enabled=false",
)

ROLLING_WORKLOADS = ("induhub-api", "induhub-web", "induhub-worker")
GRACE_WORKLOADS = ("induhub-api", "induhub-worker")
PDB_WORKLOADS = ("induhub-api", "induhub-web", "induhub-worker")
MQTT_WORKLOAD = "induhub-mqtt-worker"

DEFAULT_REPLICAS = {
    "induhub-api": 2,
    "induhub-web": 2,
    "induhub-worker": 2,
    MQTT_WORKLOAD: 1,
}

OVERRIDE_SET_VALUES = (
    "replicas.api=3",
    "replicas.web=4",
    "replicas.worker=5",
    "replicas.mqttWorker=1",
)
OVERRIDE_REPLICAS = {
    "induhub-api": 3,
    "induhub-web": 4,
    "induhub-worker": 5,
    MQTT_WORKLOAD: 1,
}

SINGLE_REPLICA_SET_VALUES = (
    "replicas.api=1",
    "replicas.web=1",
    "replicas.worker=1",
)
SINGLE_REPLICA_REPLICAS = {
    "induhub-api": 1,
    "induhub-web": 1,
    "induhub-worker": 1,
    MQTT_WORKLOAD: 1,
}

NULL_VALUE_RE = re.compile(r"(?m)^\s*(?:[-\w.\"/]+\s*:\s*|-\s*)null\s*$")
DOCUMENT_SEPARATOR_RE = re.compile(r"(?m)^---\s*$")
KIND_RE = re.compile(r"(?m)^kind:\s*(\S+)\s*$")
NAME_RE = re.compile(r"(?m)^\s+name:\s*[\"']?([^\s\"']+)[\"']?\s*$")
TEXT_REPLICAS_RE = re.compile(r"(?m)^  replicas:\s*(\d+)\s*$")
TEXT_ROLLING_TYPE_RE = re.compile(r"(?m)^\s+type:\s*RollingUpdate\s*$")
TEXT_RECREATE_TYPE_RE = re.compile(r"(?m)^  strategy:\s*\n\s+type:\s*Recreate\s*$")
TEXT_MAX_UNAVAILABLE_RE = re.compile(r"(?m)^\s+maxUnavailable:\s*0\s*$")
TEXT_MAX_SURGE_RE = re.compile(r"(?m)^\s+maxSurge:\s*1\s*$")
TEXT_POD_ANTI_AFFINITY_RE = re.compile(r"(?m)^\s+podAntiAffinity:\s*$")
TEXT_PREFERRED_RE = re.compile(
    r"(?m)^\s+preferredDuringSchedulingIgnoredDuringExecution:\s*$"
)
TEXT_TOPOLOGY_KEY_RE = re.compile(r"(?m)^\s+topologyKey:\s*kubernetes\.io/hostname\s*$")
TEXT_GRACE_RE = re.compile(r"(?m)^\s+terminationGracePeriodSeconds:\s*30\s*$")
TEXT_MIN_AVAILABLE_RE = re.compile(r"(?m)^\s+minAvailable:\s*1\s*$")

BACKUP_NAME = "induhub-backup"
BACKUP_SET_VALUES = ("backup.enabled=true",)
BACKUP_SCHEDULE = "17 2 * * *"
BACKUP_RETENTION_DAYS = 7
BACKUP_STORAGE = "20Gi"
BACKUP_DEFAULT_IMAGE = "timescale/timescaledb:2.17.2-pg16"
BACKUP_ENV_VALUES = {
    "PGHOST": "induhub-postgresql",
    "PGPORT": "5432",
    "PGUSER": "induhub",
    "PGDATABASE": "induhub",
}

TEXT_BACKUP_SCHEDULE_RE = re.compile(
    r'(?m)^\s+schedule:\s*["\']?' + re.escape(BACKUP_SCHEDULE) + r'["\']?\s*$'
)
TEXT_BACKUP_CONCURRENCY_RE = re.compile(r"(?m)^\s+concurrencyPolicy:\s*Forbid\s*$")
TEXT_BACKUP_BACKOFF_RE = re.compile(r"(?m)^\s+backoffLimit:\s*1\s*$")
TEXT_BACKUP_SUCCESS_HISTORY_RE = re.compile(
    r"(?m)^\s+successfulJobsHistoryLimit:\s*3\s*$"
)
TEXT_BACKUP_FAILED_HISTORY_RE = re.compile(
    r"(?m)^\s+failedJobsHistoryLimit:\s*3\s*$"
)
TEXT_BACKUP_AUTOMOUNT_FALSE_RE = re.compile(
    r"(?m)^\s+automountServiceAccountToken:\s*false\s*$"
)
TEXT_BACKUP_NON_ROOT_RE = re.compile(r"(?m)^\s+runAsNonRoot:\s*true\s*$")
TEXT_BACKUP_RUN_AS_USER_RE = re.compile(r"(?m)^\s+runAsUser:\s*[1-9]\d*\s*$")
TEXT_BACKUP_PG_DUMP_RE = re.compile(
    r'(?m)^\s+pg_dump -Fc -f "/backup/induhub-\$ts\.dump"\s*$'
)
TEXT_BACKUP_RETENTION_RE = re.compile(
    r"(?m)^\s+find /backup .*-mtime \+"
    + str(BACKUP_RETENTION_DAYS)
    + r" -delete\s*$"
)
TEXT_BACKUP_LS_RE = re.compile(r"(?m)^\s+ls -lh /backup \| tail\s*$")
TEXT_BACKUP_SECRET_RE = re.compile(
    r"(?m)^\s+name:\s*induhub-secrets\s*$"
)
TEXT_BACKUP_SECRET_KEY_RE = re.compile(r"(?m)^\s+key:\s*postgres-password\s*$")
TEXT_BACKUP_MOUNT_RE = re.compile(r"(?m)^\s+mountPath:\s*/backup\s*$")
TEXT_BACKUP_CLAIM_RE = re.compile(r"(?m)^\s+claimName:\s*induhub-backup\s*$")
TEXT_BACKUP_RWO_RE = re.compile(r"(?m)^\s+-\s*ReadWriteOnce\s*$")
TEXT_BACKUP_STORAGE_RE = re.compile(
    r"(?m)^\s+storage:\s*[\"']?" + re.escape(BACKUP_STORAGE) + r"[\"']?\s*$"
)


def fail(message: str) -> None:
    print(f"helm render check failed: {message}", file=sys.stderr)
    raise SystemExit(1)


def render_chart(extra_values: tuple[str, ...] = ()) -> str:
    helm = shutil.which("helm")
    if helm is None:
        fail("`helm` was not found on PATH; install Helm 3 to run this check")

    command = [helm, "template", "induhub", str(CHART), "-n", "induhub"]
    for value in BASE_SET_VALUES + extra_values:
        command.extend(["--set", value])

    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode != 0:
        fail(f"`helm template` exited {result.returncode}:\n{result.stderr.strip()}")
    return result.stdout


def check_unresolved_values(rendered: str) -> None:
    if "<no value>" in rendered:
        fail("rendered manifests contain an unresolved `<no value>` placeholder")

    match = NULL_VALUE_RE.search(rendered)
    if match:
        line = rendered.count("\n", 0, match.start()) + 1
        fail(f"rendered manifests contain a null value on line {line}: {match.group(0).strip()}")


def load_structured_documents(rendered: str) -> list[dict] | None:
    try:
        import yaml
    except ImportError:
        return None

    return [doc for doc in yaml.safe_load_all(rendered) if isinstance(doc, dict)]


def structured_objects(documents: list[dict], kind: str) -> dict[str, dict]:
    objects: dict[str, dict] = {}
    for document in documents:
        if document.get("kind") != kind:
            continue
        metadata = document.get("metadata") or {}
        name = metadata.get("name")
        if isinstance(name, str):
            objects[name] = document
    return objects


def text_documents(rendered: str) -> list[str]:
    return [doc for doc in DOCUMENT_SEPARATOR_RE.split(rendered) if doc.strip()]


def text_objects(documents: list[str], kind: str) -> dict[str, str]:
    objects: dict[str, str] = {}
    for document in documents:
        kind_match = KIND_RE.search(document)
        if kind_match is None or kind_match.group(1) != kind:
            continue
        name_match = NAME_RE.search(document)
        if name_match:
            objects[name_match.group(1)] = document
    return objects


def check_anti_affinity(name: str, spec: dict) -> None:
    template_spec = (spec.get("template") or {}).get("spec") or {}
    pod_anti_affinity = (template_spec.get("affinity") or {}).get("podAntiAffinity") or {}
    preferred = pod_anti_affinity.get("preferredDuringSchedulingIgnoredDuringExecution")
    if not isinstance(preferred, list) or not preferred:
        fail(
            f"{name} is missing "
            "podAntiAffinity.preferredDuringSchedulingIgnoredDuringExecution"
        )

    app = (spec.get("selector") or {}).get("matchLabels", {}).get("app")
    for term in preferred:
        if not isinstance(term, dict):
            continue
        pod_affinity_term = term.get("podAffinityTerm") or {}
        match_labels = (pod_affinity_term.get("labelSelector") or {}).get("matchLabels") or {}
        if match_labels.get("app") == app and pod_affinity_term.get("topologyKey"):
            return
    fail(f"{name} anti-affinity does not target its own app label on a topology key")


def check_deployments(deployments: dict[str, dict], expected: dict[str, int]) -> None:
    missing = [name for name in expected if name not in deployments]
    if missing:
        fail("rendered manifests are missing Deployment(s): " + ", ".join(missing))

    for name, want in expected.items():
        spec = deployments[name].get("spec") or {}
        got = spec.get("replicas")
        if got != want:
            fail(f"{name} renders replicas={got!r}; expected {want}")

        if name in ROLLING_WORKLOADS:
            strategy = spec.get("strategy") or {}
            if strategy.get("type") != "RollingUpdate":
                fail(
                    f"{name} strategy.type is {strategy.get('type')!r}; "
                    "expected RollingUpdate"
                )
            rolling = strategy.get("rollingUpdate") or {}
            if rolling.get("maxUnavailable") != 0 or rolling.get("maxSurge") != 1:
                fail(
                    f"{name} rolling update must set maxUnavailable=0 and maxSurge=1 "
                    f"(got {rolling!r})"
                )
            check_anti_affinity(name, spec)

        if name == MQTT_WORKLOAD:
            strategy = spec.get("strategy") or {}
            if strategy.get("type") != "Recreate":
                fail(f"{MQTT_WORKLOAD} strategy.type must stay Recreate")

        if name in GRACE_WORKLOADS:
            template_spec = (spec.get("template") or {}).get("spec") or {}
            grace = template_spec.get("terminationGracePeriodSeconds")
            if grace != 30:
                fail(
                    f"{name} terminationGracePeriodSeconds is {grace!r}; "
                    "expected 30"
                )


def check_deployments_text(deployments: dict[str, str], expected: dict[str, int]) -> None:
    missing = [name for name in expected if name not in deployments]
    if missing:
        fail("rendered manifests are missing Deployment(s): " + ", ".join(missing))

    for name, want in expected.items():
        document = deployments[name]
        match = TEXT_REPLICAS_RE.search(document)
        got = int(match.group(1)) if match else None
        if got != want:
            fail(f"{name} renders replicas={got!r}; expected {want}")

        if name in ROLLING_WORKLOADS:
            if not TEXT_ROLLING_TYPE_RE.search(document):
                fail(f"{name} strategy.type is not RollingUpdate")
            if not TEXT_MAX_UNAVAILABLE_RE.search(document):
                fail(f"{name} rolling update does not set maxUnavailable=0")
            if not TEXT_MAX_SURGE_RE.search(document):
                fail(f"{name} rolling update does not set maxSurge=1")
            if not (
                TEXT_POD_ANTI_AFFINITY_RE.search(document)
                and TEXT_PREFERRED_RE.search(document)
                and TEXT_TOPOLOGY_KEY_RE.search(document)
            ):
                fail(f"{name} is missing preferred pod anti-affinity")

        if name == MQTT_WORKLOAD and not TEXT_RECREATE_TYPE_RE.search(document):
            fail(f"{MQTT_WORKLOAD} strategy.type must stay Recreate")

        if name in GRACE_WORKLOADS and not TEXT_GRACE_RE.search(document):
            fail(f"{name} terminationGracePeriodSeconds must be 30")


def check_pdbs(pdbs: dict[str, dict], expect_present: bool) -> None:
    if not expect_present:
        if pdbs:
            fail(
                "PodDisruptionBudget(s) rendered for single-replica workloads: "
                + ", ".join(sorted(pdbs))
            )
        return

    missing = [name for name in PDB_WORKLOADS if name not in pdbs]
    if missing:
        fail("rendered manifests are missing PodDisruptionBudget(s): " + ", ".join(missing))

    for name in PDB_WORKLOADS:
        spec = pdbs[name].get("spec") or {}
        if spec.get("minAvailable") != 1:
            fail(
                f"PodDisruptionBudget {name} must set minAvailable: 1 "
                f"(got {spec.get('minAvailable')!r})"
            )
        selector_app = (spec.get("selector") or {}).get("matchLabels", {}).get("app")
        if selector_app != name:
            fail(f"PodDisruptionBudget {name} does not select its own app label")


def check_pdbs_text(pdbs: dict[str, str], expect_present: bool) -> None:
    if not expect_present:
        if pdbs:
            fail(
                "PodDisruptionBudget(s) rendered for single-replica workloads: "
                + ", ".join(sorted(pdbs))
            )
        return

    missing = [name for name in PDB_WORKLOADS if name not in pdbs]
    if missing:
        fail("rendered manifests are missing PodDisruptionBudget(s): " + ", ".join(missing))

    for name in PDB_WORKLOADS:
        if not TEXT_MIN_AVAILABLE_RE.search(pdbs[name]):
            fail(f"PodDisruptionBudget {name} must set minAvailable: 1")


def check_backup(
    pvcs: dict[str, dict],
    cronjobs: dict[str, dict],
    expect_present: bool,
) -> None:
    if not expect_present:
        rendered = []
        if BACKUP_NAME in pvcs:
            rendered.append(f"PersistentVolumeClaim/{BACKUP_NAME}")
        if BACKUP_NAME in cronjobs:
            rendered.append(f"CronJob/{BACKUP_NAME}")
        if rendered:
            fail(
                "backup objects rendered while backup.enabled is false: "
                + ", ".join(rendered)
            )
        return

    pvc = pvcs.get(BACKUP_NAME)
    if pvc is None:
        fail(f"rendered manifests are missing PersistentVolumeClaim {BACKUP_NAME}")
    pvc_spec = pvc.get("spec") or {}
    access_modes = pvc_spec.get("accessModes") or []
    if "ReadWriteOnce" not in access_modes:
        fail(
            f"PersistentVolumeClaim {BACKUP_NAME} must be ReadWriteOnce "
            f"(got {access_modes!r})"
        )
    storage = ((pvc_spec.get("resources") or {}).get("requests") or {}).get("storage")
    if storage != BACKUP_STORAGE:
        fail(
            f"PersistentVolumeClaim {BACKUP_NAME} requests {storage!r}; "
            f"expected {BACKUP_STORAGE}"
        )

    cronjob = cronjobs.get(BACKUP_NAME)
    if cronjob is None:
        fail(f"rendered manifests are missing CronJob {BACKUP_NAME}")
    cronjob_spec = cronjob.get("spec") or {}
    if cronjob_spec.get("schedule") != BACKUP_SCHEDULE:
        fail(
            f"CronJob {BACKUP_NAME} schedule is {cronjob_spec.get('schedule')!r}; "
            f"expected {BACKUP_SCHEDULE!r}"
        )
    if cronjob_spec.get("concurrencyPolicy") != "Forbid":
        fail(f"CronJob {BACKUP_NAME} must set concurrencyPolicy: Forbid")
    for field, expected in (
        ("successfulJobsHistoryLimit", 3),
        ("failedJobsHistoryLimit", 3),
    ):
        got = cronjob_spec.get(field)
        if got != expected:
            fail(f"CronJob {BACKUP_NAME} {field} is {got!r}; expected {expected}")

    job_spec = (cronjob_spec.get("jobTemplate") or {}).get("spec") or {}
    if job_spec.get("backoffLimit") != 1:
        fail(f"CronJob {BACKUP_NAME} backoffLimit must be 1")
    pod_spec = (job_spec.get("template") or {}).get("spec") or {}
    if pod_spec.get("automountServiceAccountToken") is not False:
        fail(f"CronJob {BACKUP_NAME} must set automountServiceAccountToken: false")
    pod_security = pod_spec.get("securityContext") or {}
    if pod_security.get("runAsNonRoot") is not True:
        fail(f"CronJob {BACKUP_NAME} must run as a non-root user")
    run_as_user = pod_security.get("runAsUser")
    if not isinstance(run_as_user, int) or run_as_user <= 0:
        fail(f"CronJob {BACKUP_NAME} must set a positive runAsUser")

    containers = pod_spec.get("containers") or []
    if not containers:
        fail(f"CronJob {BACKUP_NAME} has no container")
    container = containers[0]

    if container.get("image") != BACKUP_DEFAULT_IMAGE:
        fail(
            f"CronJob {BACKUP_NAME} image is {container.get('image')!r}; "
            f"empty backup.image must fall back to {BACKUP_DEFAULT_IMAGE!r}"
        )

    command = container.get("command") or []
    if isinstance(command, str):
        command = [command]
    script = "\n".join(str(part) for part in command)
    for needle in (
        "set -eu",
        'pg_dump -Fc -f "/backup/induhub-$ts.dump"',
        f"-mtime +{BACKUP_RETENTION_DAYS} -delete",
        "ls -lh /backup | tail",
    ):
        if needle not in script:
            fail(f"CronJob {BACKUP_NAME} command is missing {needle!r}")

    env = {
        entry.get("name"): entry
        for entry in container.get("env") or []
        if isinstance(entry, dict)
    }
    for name, expected in BACKUP_ENV_VALUES.items():
        entry = env.get(name) or {}
        if entry.get("value") != expected:
            fail(
                f"CronJob {BACKUP_NAME} env {name} is {entry.get('value')!r}; "
                f"expected {expected!r}"
            )
    password = env.get("PGPASSWORD") or {}
    secret_ref = ((password.get("valueFrom") or {}).get("secretKeyRef")) or {}
    if (
        secret_ref.get("name") != "induhub-secrets"
        or secret_ref.get("key") != "postgres-password"
    ):
        fail(
            f"CronJob {BACKUP_NAME} PGPASSWORD must come from "
            "Secret induhub-secrets key postgres-password"
        )

    mounts = container.get("volumeMounts") or []
    mount = next(
        (item for item in mounts if item.get("mountPath") == "/backup"), None
    )
    if mount is None:
        fail(f"CronJob {BACKUP_NAME} does not mount a volume at /backup")
    volumes = pod_spec.get("volumes") or []
    volume = next(
        (item for item in volumes if item.get("name") == mount.get("name")), None
    )
    claim = ((volume or {}).get("persistentVolumeClaim") or {}).get("claimName")
    if claim != BACKUP_NAME:
        fail(
            f"CronJob {BACKUP_NAME} /backup volume must claim "
            f"PersistentVolumeClaim {BACKUP_NAME} (got {claim!r})"
        )


def check_backup_text(
    pvcs: dict[str, str],
    cronjobs: dict[str, str],
    expect_present: bool,
) -> None:
    if not expect_present:
        rendered = []
        if BACKUP_NAME in pvcs:
            rendered.append(f"PersistentVolumeClaim/{BACKUP_NAME}")
        if BACKUP_NAME in cronjobs:
            rendered.append(f"CronJob/{BACKUP_NAME}")
        if rendered:
            fail(
                "backup objects rendered while backup.enabled is false: "
                + ", ".join(rendered)
            )
        return

    pvc = pvcs.get(BACKUP_NAME)
    if pvc is None:
        fail(f"rendered manifests are missing PersistentVolumeClaim {BACKUP_NAME}")
    if not TEXT_BACKUP_RWO_RE.search(pvc):
        fail(f"PersistentVolumeClaim {BACKUP_NAME} must be ReadWriteOnce")
    if not TEXT_BACKUP_STORAGE_RE.search(pvc):
        fail(f"PersistentVolumeClaim {BACKUP_NAME} must request {BACKUP_STORAGE}")

    cronjob = cronjobs.get(BACKUP_NAME)
    if cronjob is None:
        fail(f"rendered manifests are missing CronJob {BACKUP_NAME}")
    for pattern, message in (
        (TEXT_BACKUP_SCHEDULE_RE, f"CronJob {BACKUP_NAME} schedule must be {BACKUP_SCHEDULE!r}"),
        (TEXT_BACKUP_CONCURRENCY_RE, f"CronJob {BACKUP_NAME} must set concurrencyPolicy: Forbid"),
        (TEXT_BACKUP_BACKOFF_RE, f"CronJob {BACKUP_NAME} backoffLimit must be 1"),
        (TEXT_BACKUP_SUCCESS_HISTORY_RE, f"CronJob {BACKUP_NAME} successfulJobsHistoryLimit must be 3"),
        (TEXT_BACKUP_FAILED_HISTORY_RE, f"CronJob {BACKUP_NAME} failedJobsHistoryLimit must be 3"),
        (TEXT_BACKUP_AUTOMOUNT_FALSE_RE, f"CronJob {BACKUP_NAME} must set automountServiceAccountToken: false"),
        (TEXT_BACKUP_NON_ROOT_RE, f"CronJob {BACKUP_NAME} must run as a non-root user"),
        (TEXT_BACKUP_RUN_AS_USER_RE, f"CronJob {BACKUP_NAME} must set a positive runAsUser"),
        (TEXT_BACKUP_PG_DUMP_RE, f"CronJob {BACKUP_NAME} command must run pg_dump -Fc"),
        (TEXT_BACKUP_RETENTION_RE, f"CronJob {BACKUP_NAME} command must prune dumps older than {BACKUP_RETENTION_DAYS} days"),
        (TEXT_BACKUP_LS_RE, f"CronJob {BACKUP_NAME} command must list the backup directory"),
        (TEXT_BACKUP_SECRET_RE, f"CronJob {BACKUP_NAME} must reference Secret induhub-secrets"),
        (TEXT_BACKUP_SECRET_KEY_RE, f"CronJob {BACKUP_NAME} must read key postgres-password"),
        (TEXT_BACKUP_MOUNT_RE, f"CronJob {BACKUP_NAME} must mount /backup"),
        (TEXT_BACKUP_CLAIM_RE, f"CronJob {BACKUP_NAME} must claim PVC {BACKUP_NAME}"),
    ):
        if not pattern.search(cronjob):
            fail(message)
    for name, expected in BACKUP_ENV_VALUES.items():
        pattern = re.compile(
            r"(?m)^\s+- name: "
            + re.escape(name)
            + r"\s*\n\s+value:\s*[\"']?"
            + re.escape(expected)
            + r"[\"']?\s*$"
        )
        if not pattern.search(cronjob):
            fail(f"CronJob {BACKUP_NAME} env {name} must be {expected!r}")


def check_render(
    rendered: str,
    expected_replicas: dict[str, int],
    expect_pdbs: bool,
    expect_backup: bool,
) -> str:
    check_unresolved_values(rendered)

    structured = load_structured_documents(rendered)
    if structured is not None:
        check_deployments(structured_objects(structured, "Deployment"), expected_replicas)
        check_pdbs(structured_objects(structured, "PodDisruptionBudget"), expect_pdbs)
        check_backup(
            structured_objects(structured, "PersistentVolumeClaim"),
            structured_objects(structured, "CronJob"),
            expect_backup,
        )
        return "PyYAML"

    documents = text_documents(rendered)
    check_deployments_text(text_objects(documents, "Deployment"), expected_replicas)
    check_pdbs_text(text_objects(documents, "PodDisruptionBudget"), expect_pdbs)
    check_backup_text(
        text_objects(documents, "PersistentVolumeClaim"),
        text_objects(documents, "CronJob"),
        expect_backup,
    )
    return "text"


def main() -> None:
    parser = check_render(render_chart(), DEFAULT_REPLICAS, True, False)
    check_render(render_chart(OVERRIDE_SET_VALUES), OVERRIDE_REPLICAS, True, False)
    check_render(render_chart(SINGLE_REPLICA_SET_VALUES), SINGLE_REPLICA_REPLICAS, False, False)
    check_render(render_chart(BACKUP_SET_VALUES), DEFAULT_REPLICAS, True, True)

    print(
        "helm render check passed: api/web/worker replicas follow replicas.* "
        "(defaults and overrides), rolling updates and anti-affinity are set, "
        "api/worker terminate gracefully, PDBs render only for multi-replica "
        "workloads, and backup objects render only when backup.enabled is true "
        f"({parser} parsing)"
    )


if __name__ == "__main__":
    main()
