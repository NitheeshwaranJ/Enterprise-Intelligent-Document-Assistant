"""Repeatable local performance benchmarks for EIDA."""

import argparse
import json
import math
import platform
import statistics
import time
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select

from app.core.config import settings
from app.db.models import Document, User
from app.db.session import get_session_factory


def percentile(values: list[float], percent: float) -> float:
    if not values:
        raise ValueError("Cannot calculate a percentile without samples.")

    ordered = sorted(values)
    index = max(0, math.ceil((percent / 100) * len(ordered)) - 1)
    return round(ordered[index], 3)


def summarize(values: list[float]) -> dict:
    if not values:
        raise ValueError("Cannot summarize an empty sample.")

    return {
        "sample_count": len(values),
        "min_ms": round(min(values), 3),
        "mean_ms": round(statistics.mean(values), 3),
        "median_ms": round(statistics.median(values), 3),
        "p95_ms": percentile(values, 95),
        "max_ms": round(max(values), 3),
    }


def get_owner_id(factory):
    with factory() as db:
        user = db.scalar(
            select(User).where(
                User.email == settings.dev_user_email
            )
        )

        if user is None:
            raise RuntimeError(
                "Configured development user was not found. "
                "Use the application once in explicit development "
                "mode to initialize the development user."
            )

        return user.id


def ensure_ready_documents(factory, owner_id):
    with factory() as db:
        count = db.scalar(
            select(Document.id)
            .where(
                Document.owner_id == owner_id,
                Document.status == "ready",
                Document.current_version_id.is_not(None),
            )
            .limit(1)
        )

        if count is None:
            raise RuntimeError(
                "No ready documents were found for the configured "
                "development user. Upload a test document first."
            )


def benchmark_retrieval(
    service,
    factory,
    owner_id,
    query,
    repeats,
    warmups,
):
    methods = {
        "dense": service.search,
        "full_text": service.search_full_text,
        "hybrid": service.search_hybrid,
    }

    results = {}

    for name, method in methods.items():
        for _ in range(warmups):
            with factory() as db:
                method(
                    db=db,
                    owner_id=owner_id,
                    query=query,
                    top_k=5,
                )

        samples = []

        for _ in range(repeats):
            started = time.perf_counter()

            with factory() as db:
                rows = method(
                    db=db,
                    owner_id=owner_id,
                    query=query,
                    top_k=5,
                )

            samples.append(
                (time.perf_counter() - started) * 1000
            )

        results[name] = {
            **summarize(samples),
            "last_result_count": len(rows),
        }

    return results


def benchmark_concurrency(
    service,
    factory,
    owner_id,
    query,
    repeats,
    concurrency_levels,
):
    methods = {
        "dense": service.search,
        "full_text": service.search_full_text,
        "hybrid": service.search_hybrid,
    }

    results = {}

    def execute_one(method):
        started = time.perf_counter()

        with factory() as db:
            rows = method(
                db=db,
                owner_id=owner_id,
                query=query,
                top_k=5,
            )

        return {
            "latency_ms": (time.perf_counter() - started) * 1000,
            "result_count": len(rows),
        }

    for method_name, method in methods.items():
        results[method_name] = {}

        for workers in concurrency_levels:
            task_count = repeats * workers
            started_batch = time.perf_counter()

            with ThreadPoolExecutor(
                max_workers=workers
            ) as executor:
                futures = [
                    executor.submit(execute_one, method)
                    for _ in range(task_count)
                ]

                samples = []
                errors = []

                for future in futures:
                    try:
                        samples.append(future.result())
                    except Exception as exc:
                        # Do not record exception messages; they may
                        # contain sensitive infrastructure details.
                        errors.append(type(exc).__name__)

            elapsed_seconds = (
                time.perf_counter() - started_batch
            )

            latencies = [
                item["latency_ms"]
                for item in samples
            ]

            results[method_name][str(workers)] = {
                "workers": workers,
                "requested_operations": task_count,
                "successful_operations": len(samples),
                "failed_operations": len(errors),
                "error_types": sorted(set(errors)),
                "wall_time_seconds": round(elapsed_seconds, 3),
                "throughput_ops_per_second": round(
                    len(samples) / elapsed_seconds,
                    3,
                ) if elapsed_seconds else 0,
                "latency": summarize(latencies) if latencies else None,
            }

    return results


def benchmark_ingestion(provider, repeats, warmups, target_bytes):
    from app.services.ingestion_service import DocumentIngestionService

    service = DocumentIngestionService(
        embedding_provider=provider,
    )

    sentence = (
        "Enterprise document assistant performance benchmark. "
        "This synthetic text contains policies, procedures, "
        "document retrieval, access control and annual leave details. "
    )

    content = (
        sentence * (target_bytes // len(sentence.encode("utf-8")) + 1)
    ).encode("utf-8")[:target_bytes]

    for _ in range(warmups):
        service.prepare(
            filename="phase58_benchmark.txt",
            content=content,
        )

    samples = []
    chunk_count = 0
    page_count = 0

    for _ in range(repeats):
        started = time.perf_counter()

        prepared = service.prepare(
            filename="phase58_benchmark.txt",
            content=content,
        )

        samples.append(
            (time.perf_counter() - started) * 1000
        )

        chunk_count = len(prepared.chunks)
        page_count = prepared.page_count

    return {
        **summarize(samples),
        "input_file_size_bytes": len(content),
        "page_count": page_count,
        "chunk_count": chunk_count,
        "pipeline_scope": (
            "validation + extraction + chunking + embeddings; "
            "database persistence and file storage excluded"
        ),
    }


def write_reports(report):
    timestamp = datetime.now(timezone.utc).strftime(
        "%Y%m%dT%H%M%SZ"
    )

    output_dir = Path("reports/performance")
    output_dir.mkdir(parents=True, exist_ok=True)

    json_path = output_dir / f"phase58_{timestamp}.json"
    markdown_path = output_dir / f"phase58_{timestamp}.md"

    json_path.write_text(
        json.dumps(report, indent=2, allow_nan=False),
        encoding="utf-8",
    )

    lines = [
        "# EIDA Phase 5.8 — Performance Benchmark",
        "",
        f"- Timestamp (UTC): {report['timestamp_utc']}",
        f"- Python: {report['environment']['python']}",
        f"- Platform: {report['environment']['platform']}",
        f"- Query length: {report['query_length']} characters",
        "",
        "## Sequential retrieval",
        "",
        "| Method | Samples | Mean ms | Median ms | P95 ms | Max ms |",
        "|---|---:|---:|---:|---:|---:|",
    ]

    for name, item in report["retrieval"].items():
        lines.append(
            f"| {name} | {item['sample_count']} "
            f"| {item['mean_ms']} | {item['median_ms']} "
            f"| {item['p95_ms']} | {item['max_ms']} |"
        )

    ingestion = report["ingestion"]

    lines.extend([
        "",
        "## Ingestion preparation",
        "",
        f"- Mean: {ingestion['mean_ms']} ms",
        f"- Median: {ingestion['median_ms']} ms",
        f"- P95: {ingestion['p95_ms']} ms",
        f"- Input size: {ingestion['input_file_size_bytes']} bytes",
        f"- Pages: {ingestion['page_count']}",
        f"- Chunks: {ingestion['chunk_count']}",
        f"- Scope: {ingestion['pipeline_scope']}",
        "",
        "## Concurrent retrieval",
        "",
        "Latency is measured per operation. Throughput is successful "
        "operations divided by total batch wall time.",
        "",
    ])

    for method, levels in report["concurrency"].items():
        lines.extend([
            f"### {method}",
            "",
            "| Workers | Requested | Success | Errors | Throughput ops/s | Mean ms | P95 ms |",
            "|---:|---:|---:|---:|---:|---:|---:|",
        ])

        for _, item in levels.items():
            latency = item["latency"] or {}
            lines.append(
                f"| {item['workers']} "
                f"| {item['requested_operations']} "
                f"| {item['successful_operations']} "
                f"| {item['failed_operations']} "
                f"| {item['throughput_ops_per_second']} "
                f"| {latency.get('mean_ms', 'N/A')} "
                f"| {latency.get('p95_ms', 'N/A')} |"
            )

        lines.append("")

    lines.extend([
        "## Runtime measurements",
        "",
        f"- Model initialization: {report['model_load_ms']} ms",
        f"- Python traced peak memory: "
        f"{report['runtime']['python_peak_allocated_mb']} MB",
        f"- Process CPU time: "
        f"{report['runtime']['process_cpu_seconds']} seconds",
        "",
        "## Limitations",
        "",
        "- Local single-machine benchmark; not a production capacity test.",
        "- Retrieval uses the configured development user's ready documents.",
        "- Concurrent measurements call service methods directly; HTTP, "
        "network and reverse-proxy overhead are excluded.",
        "- Ingestion preparation excludes database persistence and file storage.",
        "- Python traced memory does not represent total process or model RSS.",
        "- Results depend on document count, hardware, database state and cache.",
        "",
    ])

    markdown_path.write_text(
        "\n".join(lines),
        encoding="utf-8",
    )

    return json_path, markdown_path


def main():
    parser = argparse.ArgumentParser(
        description="Run EIDA Phase 5.8 performance benchmarks."
    )

    parser.add_argument("--query", required=True)
    parser.add_argument("--repeats", type=int, default=20)
    parser.add_argument("--warmups", type=int, default=3)
    parser.add_argument(
        "--concurrency",
        default="1,2,4,8",
        help="Comma-separated worker counts.",
    )
    parser.add_argument(
        "--ingestion-repeats",
        type=int,
        default=3,
    )
    parser.add_argument(
        "--ingestion-bytes",
        type=int,
        default=128 * 1024,
    )

    args = parser.parse_args()

    if not args.query.strip():
        parser.error("--query cannot be empty.")

    if args.repeats < 1 or args.warmups < 0:
        parser.error("Invalid repeats or warmups.")

    if args.ingestion_repeats < 1:
        parser.error("--ingestion-repeats must be positive.")

    if not 1024 <= args.ingestion_bytes <= 2 * 1024 * 1024:
        parser.error("--ingestion-bytes must be between 1 KB and 2 MB.")

    try:
        concurrency_levels = sorted({
            int(value.strip())
            for value in args.concurrency.split(",")
        })
    except ValueError:
        parser.error("--concurrency must contain integers.")

    if (
        not concurrency_levels
        or any(value < 1 or value > 8 for value in concurrency_levels)
    ):
        parser.error("Concurrency levels must be between 1 and 8.")

    factory = get_session_factory()
    owner_id = get_owner_id(factory)
    ensure_ready_documents(factory, owner_id)

    from app.embeddings.local import LocalEmbeddingProvider
    from app.services.retrieval_service import RetrievalService

    tracemalloc.start()
    cpu_started = time.process_time()

    model_started = time.perf_counter()
    provider = LocalEmbeddingProvider()
    model_load_ms = round(
        (time.perf_counter() - model_started) * 1000,
        3,
    )

    # Initialize the model before timing retrieval operations.
    provider.embed_texts([args.query])

    service = RetrievalService(
        embedding_provider=provider,
    )

    retrieval = benchmark_retrieval(
        service=service,
        factory=factory,
        owner_id=owner_id,
        query=args.query,
        repeats=args.repeats,
        warmups=args.warmups,
    )

    concurrency = benchmark_concurrency(
        service=service,
        factory=factory,
        owner_id=owner_id,
        query=args.query,
        repeats=args.repeats,
        concurrency_levels=concurrency_levels,
    )

    ingestion = benchmark_ingestion(
        provider=provider,
        repeats=args.ingestion_repeats,
        warmups=args.warmups,
        target_bytes=args.ingestion_bytes,
    )

    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    report = {
        "phase": "5.8",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
        },
        "query_length": len(args.query),
        "settings": {
            "repeats": args.repeats,
            "warmups": args.warmups,
            "concurrency_levels": concurrency_levels,
            "ingestion_repeats": args.ingestion_repeats,
            "ingestion_bytes": args.ingestion_bytes,
        },
        "model_load_ms": model_load_ms,
        "retrieval": retrieval,
        "concurrency": concurrency,
        "ingestion": ingestion,
        "runtime": {
            "python_peak_allocated_mb": round(
                peak_bytes / (1024 * 1024),
                3,
            ),
            "process_cpu_seconds": round(
                time.process_time() - cpu_started,
                3,
            ),
        },
        "notes": [
            "Synthetic ingestion input; no database writes.",
            "Existing ready documents used for retrieval.",
            "Concurrent calls use independent SQLAlchemy sessions.",
            "Direct service calls exclude HTTP/network overhead.",
            "Python traced memory is not total process RSS.",
        ],
    }

    json_path, markdown_path = write_reports(report)

    print("\n========== PHASE 5.8 RESULTS ==========")
    print(json.dumps(report, indent=2))
    print("\nReports created:")
    print(json_path)
    print(markdown_path)


if __name__ == "__main__":
    main()
