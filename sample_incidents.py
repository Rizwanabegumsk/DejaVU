"""Realistic multi-service outage incidents and incoming crash log presets."""

from __future__ import annotations

from typing import Any

SAMPLE_INCIDENTS: list[dict[str, Any]] = [
    {
        "id": "INC-2041",
        "timestamp": "2026-11-18T14:22:09Z",
        "service": "PaymentService",
        "error_signature": "HTTP 504 Gateway Timeout / redis.exceptions.ConnectionError: Too many connections",
        "root_cause": (
            "Checkout retry burst exhausted the shared Redis connection pool (max_connections=50). "
            "Idle keepalive sockets lingered past worker recycle, blocking new payment intent locks."
        ),
        "failed_fixes": [
            "Rolling restart of payment-service pods (new pods immediately saturated the same 50-connection cap within 20s).",
            "Increasing upstream NGINX proxy_read_timeout from 15s to 60s (worsened thread queuing and spiked 504s).",
        ],
        "verified_fix_summary": (
            "Raise Redis client pool cap, enforce idle socket timeout, and purge stale normal clients on Redis."
        ),
        "verified_fix_cmd": (
            "kubectl set env deployment/payment-service REDIS_MAX_CONNECTIONS=200 REDIS_SOCKET_TIMEOUT=5\n"
            "redis-cli -h redis-prod.internal CLIENT KILL TYPE normal"
        ),
        "tags": ["payment-service", "redis", "504", "connection-pool"],
        "outcome": "resolved",
        "source": "seed",
    },
    {
        "id": "INC-2058",
        "timestamp": "2026-11-24T03:07:41Z",
        "service": "AuthWorker",
        "error_signature": "OOMKilled (Exit Code 137) during nightly JWT token batch revocation",
        "root_cause": (
            "AuthWorker loaded all active session rows (~1.4M tokens) into a single Python list before "
            "signing revocation records, crossing the 2Gi container memory limit."
        ),
        "failed_fixes": [
            "Bumping Kubernetes memory limit from 2Gi to 4Gi (delayed crash by 4 minutes; still OOMKilled on larger tenant cohorts).",
            "Manually deleting pending Celery queue items (dropped valid revocations and left stale refresh tokens active).",
        ],
        "verified_fix_summary": (
            "Switch batch job to keyset-paginated chunks of 250 tokens and restart deployment."
        ),
        "verified_fix_cmd": (
            "kubectl set env deployment/auth-worker AUTH_BATCH_SIZE=250 AUTH_STREAM_CURSORS=true\n"
            "kubectl rollout status deployment/auth-worker"
        ),
        "tags": ["auth-worker", "oomkilled", "exit-137", "jwt", "memory"],
        "outcome": "resolved",
        "source": "seed",
    },
    {
        "id": "INC-2074",
        "timestamp": "2026-12-02T19:45:12Z",
        "service": "CheckoutAPI",
        "error_signature": "pymysql.err.OperationalError: (1213, 'Deadlock found when trying to get lock')",
        "root_cause": (
            "Flash promo traffic caused concurrent transactions to lock inventory_sku rows in inconsistent "
            "cart order, creating circular InnoDB lock waits."
        ),
        "failed_fixes": [
            "Scaling CheckoutAPI replicas from 4 to 16 (amplified concurrent DB writers and tripled deadlock rate).",
            "Adding blind application-level retry loop with 0ms backoff (saturated MySQL connection slots).",
        ],
        "verified_fix_summary": (
            "Cap replica fan-out, lower InnoDB lock wait timeout, and enable sorted-SKU locking mode."
        ),
        "verified_fix_cmd": (
            "kubectl scale deployment/checkout-api --replicas=6\n"
            "kubectl set env deployment/checkout-api SORT_CART_SKUS_FOR_LOCK=true\n"
            "mysql -h db-primary.internal -e \"SET GLOBAL innodb_lock_wait_timeout = 5;\""
        ),
        "tags": ["checkout-api", "mysql", "deadlock", "1213", "flash-promo"],
        "outcome": "resolved",
        "source": "seed",
    },
    {
        "id": "INC-2089",
        "timestamp": "2026-12-06T11:13:55Z",
        "service": "WebhookDispatcher",
        "error_signature": "TLS handshake timeout / nf_conntrack: table full, dropping packet",
        "root_cause": (
            "Short-lived outbound HTTPS webhook calls without HTTP keep-alive exhausted the node "
            "nf_conntrack table during merchant webhook burst."
        ),
        "failed_fixes": [
            "Increasing webhook retry attempts from 3 to 10 (generated 3x more TIME_WAIT sockets on already full nodes).",
            "Restarting CoreDNS pods (DNS latency was a symptom of dropped UDP conntrack entries, not CoreDNS itself).",
        ],
        "verified_fix_summary": (
            "Increase nf_conntrack_max on worker nodes and enable persistent outbound HTTP session pooling."
        ),
        "verified_fix_cmd": (
            "sysctl -w net.netfilter.nf_conntrack_max=262144\n"
            "kubectl set env deployment/webhook-dispatcher HTTP_KEEPALIVE_POOL=100"
        ),
        "tags": ["webhook-dispatcher", "conntrack", "tls-timeout", "networking"],
        "outcome": "resolved",
        "source": "seed",
    },
    {
        "id": "INC-2103",
        "timestamp": "2026-12-10T08:51:04Z",
        "service": "SearchIndexer",
        "error_signature": "CommitFailedException: Kafka consumer group rebalance storm / lag > 450k",
        "root_cause": (
            "Bulk catalog updates took longer than max.poll.interval.ms (300s) to embed, causing Kafka "
            "to kick workers out of the consumer group in an endless rebalance loop."
        ),
        "failed_fixes": [
            "Resetting consumer group offsets to latest (silently skipped 40k product updates and broke search results).",
            "Restarting Kafka brokers one by one (triggered additional partition leadership elections and extended lag).",
        ],
        "verified_fix_summary": (
            "Reduce max.poll.records and extend max.poll.interval.ms so batches finish inside heartbeat window."
        ),
        "verified_fix_cmd": (
            "kubectl set env deployment/search-indexer KAFKA_MAX_POLL_RECORDS=100 KAFKA_MAX_POLL_INTERVAL_MS=600000"
        ),
        "tags": ["search-indexer", "kafka", "rebalance", "consumer-lag"],
        "outcome": "resolved",
        "source": "seed",
    },
]


SAMPLE_CRASH_PRESETS: dict[str, str] = {
    "PaymentService — 504 & Redis Pool Exhausted": """2026-12-16T13:41:08.412Z ERROR [payment-service-7d9c4b8f9-k2m8p] gunicorn.error: Error handling request /v2/payments/authorize
Traceback (most recent call last):
  File "/app/payments/cache_lock.py", line 84, in acquire_idempotency_lock
    return self.redis.set(key, tx_id, nx=True, ex=30)
  File "/usr/local/lib/python3.11/site-packages/redis/connection.py", line 1142, in get_connection
    raise ConnectionError("Too many connections")
redis.exceptions.ConnectionError: Too many connections (active=50, max_connections=50)
2026-12-16T13:41:09.003Z WARN  [ingress-nginx] upstream timed out (110: Connection timed out) while reading response header from upstream, status=504, service=payment-service""",

    "AuthWorker — OOMKilled During Token Batch": """2026-12-16T13:44:19.118Z INFO  [auth-worker-64b8d9c5f-x9v4q] jobs.token_cleanup: Starting scheduled JWT revocation sweep (tenant_scope=all)
2026-12-16T13:45:02.774Z WARN  [auth-worker-64b8d9c5f-x9v4q] memory_watcher: RSS reached 1988Mi / 2048Mi limit while building revocation payload
2026-12-16T13:45:05.009Z ERROR [kubelet] Pod default/auth-worker-64b8d9c5f-x9v4q container worker terminated: reason=OOMKilled exitCode=137
2026-12-16T13:45:06.102Z ERROR [celery.beat] Task auth.tasks.revoke_expired_tokens raised WorkerLostError: Worker exited prematurely: signal 9 (SIGKILL).""",

    "CheckoutAPI — Flash Promo MySQL Deadlock": """2026-12-16T13:48:51.904Z ERROR [checkout-api-5f8b7c6d4-p4n7z] sqlalchemy.engine.Engine: ROLLBACK on /v1/checkout/confirm (promo_code=WINTERFLASH)
pymysql.err.OperationalError: (1213, 'Deadlock found when trying to get lock; try restarting transaction')
  [SQL: UPDATE inventory_sku SET reserved = reserved + %s WHERE sku_id = %s AND available >= reserved + %s]
2026-12-16T13:48:52.140Z WARN  [checkout-api] p99 latency=4820ms active_replicas=12 db_lock_waits=318""",

    "WebhookDispatcher — Conntrack Full & TLS Timeout": """2026-12-16T13:52:10.221Z ERROR [webhook-dispatcher-9c4d7b2a1-m5k9r] urllib3.connectionpool: HTTPSConnectionPool(host='hooks.merchant.io', port=443): Read timed out. (read timeout=10)
2026-12-16T13:52:10.890Z WARN  [node-kernel] nf_conntrack: table full, dropping packet""",

    "SearchIndexer — Kafka Rebalance Storm": """2026-12-16T13:56:02.510Z ERROR [search-indexer-8b2f1c9e4-q7w3t] kafka.coordinator.consumer: CommitFailedException: Offset commit failed on partition catalog-updates-3: rebalance_in_progress
2026-12-16T13:56:04.119Z WARN  [search-indexer-lag-monitor] consumer_lag=468210 max_poll_interval_ms=300000 exceeded during embedding batch""",
}


def get_preset_service(preset_label: str) -> str:
    """Extract clean service name from a preset label like 'PaymentService — 504...'."""
    if "—" in preset_label:
        return preset_label.split("—", 1)[0].strip()
    return preset_label.strip()