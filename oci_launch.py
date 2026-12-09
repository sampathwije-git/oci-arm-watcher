import os
import sys
import urllib.request
import oci

DISPLAY_NAME = "E2-Micro-VPS-2"
MICRO_SHAPE = "VM.Standard.E2.1.Micro"
MICRO_IMAGE_ID = "ocid1.image.oc1.ap-singapore-1.aaaaaaaateoujg2zwagvxdw6vhh5gh3s3gvcoi3poqtteuv4ygy47yzqgwnq"


def notify_iphone(title: str, message: str, priority: str = "urgent") -> None:
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        return
    req = urllib.request.Request(
        f"https://ntfy.sh/{topic}",
        data=message.encode("utf-8"),
        headers={
            "Title": title,
            "Priority": priority,
            "Tags": "rocket,white_check_mark",
        },
        method="POST",
    )
    try:
        urllib.request.urlopen(req, timeout=10)
    except Exception as exc:
        print(f"ntfy error: {exc}")


def disable_workflow() -> None:
    token = os.environ.get("GH_PAT", "").strip()
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if not token or not repo:
        print("Skipping auto-disable: missing GH_PAT or GITHUB_REPOSITORY")
        return
    url = f"https://api.github.com/repos/{repo}/actions/workflows/oci-watcher.yml/disable"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
        },
        method="PUT",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            print(f"Workflow disabled (HTTP {resp.status}).")
    except Exception as exc:
        print(f"Failed to disable workflow: {exc}")


def main() -> int:
    config = {
        "user": os.environ["OCI_USER"],
        "fingerprint": os.environ["OCI_FINGERPRINT"],
        "tenancy": os.environ["OCI_TENANCY"],
        "region": os.environ["OCI_REGION"],
        "key_content": os.environ["OCI_KEY_PEM"],
    }
    oci.config.validate_config(config)
    compute = oci.core.ComputeClient(
        config,
        retry_strategy=oci.retry.NoneRetryStrategy(),
    )

    tenancy = os.environ["OCI_TENANCY"]
    existing = compute.list_instances(
        compartment_id=tenancy,
        display_name=DISPLAY_NAME,
    ).data
    active = [
        i for i in existing if i.lifecycle_state not in ("TERMINATED", "TERMINATING")
    ]
    if active:
        print(f"{DISPLAY_NAME} already exists (state={active[0].lifecycle_state}). Disabling workflow.")
        disable_workflow()
        return 0

    details = oci.core.models.LaunchInstanceDetails(
        compartment_id=tenancy,
        availability_domain=os.environ["OCI_AD"],
        display_name=DISPLAY_NAME,
        shape=MICRO_SHAPE,
        source_details=oci.core.models.InstanceSourceViaImageDetails(
            source_type="image",
            image_id=MICRO_IMAGE_ID,
        ),
        create_vnic_details=oci.core.models.CreateVnicDetails(
            subnet_id=os.environ["OCI_SUBNET_ID"],
            assign_public_ip=True,
        ),
        metadata={"ssh_authorized_keys": os.environ["OCI_SSH_PUB_KEY"].strip()},
    )

    try:
        resp = compute.launch_instance(details)
        inst_id = resp.data.id
        print(f"SUCCESS! Created {DISPLAY_NAME}: {inst_id}")
        notify_iphone(
            "New Free E2.1.Micro VPS Created!",
            f"{DISPLAY_NAME} (Always Free, $0) created via GitHub Actions! Workflow auto-disabled.",
        )
        disable_workflow()
        return 0
    except oci.exceptions.ServiceError as err:
        print(f"OCI ServiceError [{err.status} {err.code}]: {err.message}")
        if err.status in (401, 404) or err.code in ("LimitExceeded", "NotAuthenticated", "NotAuthorized"):
            notify_iphone("OCI Micro Watcher Stopped", f"Stopped due to {err.code}: {err.message}", priority="high")
            disable_workflow()
            return 1
        if err.status == 429 or err.code == "TooManyRequests":
            notify_iphone("OCI Rate Limited (429)", "Hit 429 TooManyRequests. Will retry next schedule.", priority="default")
        # Out of host capacity (500) or 429 -> exit 0 so GitHub doesn't fail-spam
        return 0
    except Exception as exc:
        print(f"Network/Timeout Error: {exc}")
        notify_iphone("OCI Watcher Timeout/Error", f"Error: {exc}", priority="high")
        return 1


if __name__ == "__main__":
    sys.exit(main())
