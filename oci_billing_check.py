import datetime
import os
import sys
import urllib.request
import oci


def notify_iphone(title: str, message: str, priority: str = "urgent", tags: str = "warning,money_with_wings") -> None:
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        return
    req = urllib.request.Request(
        f"https://ntfy.sh/{topic}",
        data=message.encode("utf-8"),
        headers={"Title": title, "Priority": priority, "Tags": tags},
        method="POST",
    )
    urllib.request.urlopen(req, timeout=10)


def main() -> int:
    config = {
        "user": os.environ["OCI_USER"],
        "fingerprint": os.environ["OCI_FINGERPRINT"],
        "tenancy": os.environ["OCI_TENANCY"],
        "region": os.environ["OCI_REGION"],
        "key_content": os.environ["OCI_KEY_PEM"],
    }
    oci.config.validate_config(config)
    client = oci.usage_api.UsageapiClient(config)
    tenancy = os.environ["OCI_TENANCY"]

    now = datetime.datetime.now(datetime.timezone.utc)
    start = (now - datetime.timedelta(days=2)).replace(hour=0, minute=0, second=0, microsecond=0)
    end = (now + datetime.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)

    details = oci.usage_api.models.RequestSummarizedUsagesDetails(
        tenant_id=tenancy,
        time_usage_started=start,
        time_usage_ended=end,
        granularity="DAILY",
        query_type="COST",
        group_by=["service", "skuName"],
    )
    items = client.request_summarized_usages(details).data.items or []
    charges = [
        i for i in items
        if (i.computed_amount or 0) > 0 and i.time_usage_started.strftime("%Y-%m-%d") > "2026-12-09"
    ]

    if charges:
        lines = [
            f"{c.time_usage_started.strftime('%Y-%m-%d')} | {c.service} ({c.sku_name}): {c.computed_amount:.4f} {c.currency}"
            for c in charges
        ]
        total = sum(c.computed_amount for c in charges)
        curr = charges[0].currency or "SGD"
        msg = f"New OCI charge detected (Total: {total:.4f} {curr})!\n" + "\n".join(lines)
        print(msg)
        notify_iphone("OCI Billing Charge Alert!", msg)
    else:
        print(f"OK: $0.00 new charges between {start.strftime('%Y-%m-%d')} and {now.strftime('%Y-%m-%d')}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
