"""Hindsight + Groq (llama-3.3-70b-versatile / openai/gpt-oss-120b) memory brain."""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

from sample_incidents import SAMPLE_INCIDENTS

try:
    from dotenv import load_dotenv

    load_dotenv(dotenv_path=Path(__file__).resolve().parent / ".env")
except Exception:
    pass


def _get_env_or_secret(name: str, default: str = "") -> str:
    """Read setting from environment first, falling back to st.secrets if present."""
    val = os.getenv(name)
    if val is not None and str(val).strip():
        return str(val).strip()
    try:
        import streamlit as st

        secrets_obj = getattr(st, "secrets", None)
        if secrets_obj is not None and name in secrets_obj:
            sec_val = secrets_obj[name]
            if sec_val is not None and str(sec_val).strip():
                return str(sec_val).strip()
    except Exception:
        pass
    return default

try:
    from hindsight_client import Hindsight
except ImportError:
    Hindsight = None  # type: ignore[assignment]

try:
    from groq import Groq
except ImportError:
    Groq = None  # type: ignore[assignment]


PRIMARY_GROQ_MODEL = "llama-3.3-70b-versatile"
FALLBACK_GROQ_MODEL = "openai/gpt-oss-120b"
GROQ_MODELS = (PRIMARY_GROQ_MODEL, FALLBACK_GROQ_MODEL)

DEFAULT_BANK_ID = "dejavu-log-incidents"
DEFAULT_HINDSIGHT_URL = "https://api.hindsight.vectorize.io"
LOCAL_STORE_PATH = Path(__file__).parent / "incident_memory_store.json"

STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "into", "while",
    "error", "warn", "info", "line", "file", "traceback", "most", "recent",
    "call", "last", "service", "app", "usr", "local", "lib", "python",
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _strip_think_tags(text: str) -> str:
    """Remove any <think> reasoning tags before displaying or parsing JSON."""
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
    return cleaned.strip()


def _extract_json_block(text: str) -> dict[str, Any] | None:
    """Extract a JSON object from model output, tolerating markdown fences."""
    cleaned = _strip_think_tags(text)
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    candidate = fence_match.group(1) if fence_match else cleaned
    if not candidate.startswith("{"):
        brace_match = re.search(r"(\{.*\})", candidate, flags=re.DOTALL)
        if brace_match:
            candidate = brace_match.group(1)
    try:
        parsed = json.loads(candidate)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def _tokenize(text: str) -> set[str]:
    raw_tokens = re.findall(r"[a-z0-9]{3,}", text.lower())
    return set(raw_tokens) - STOPWORDS


def _normalize_service_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _friendly_error(exc: Exception) -> str:
    """Summarize API/network errors without raw tracebacks or noisy payloads."""
    msg = str(exc).strip()
    if "401" in msg or "Unauthorized" in msg or "invalid_api_key" in msg:
        return "Authentication failed (check API key in .env)."
    if "404" in msg or "model_not_found" in msg:
        return "Requested model or endpoint was unavailable; used fallback."
    if "429" in msg or "rate_limit" in msg:
        return "Rate limit reached; used local fallback."
    if "Timeout" in msg or "timed out" in msg.lower():
        return "Remote request timed out; used local fallback."
    return "Remote service temporarily unavailable; used local fallback."


def _format_incident_document(inc: dict[str, Any]) -> str:
    """Render an incident dict into a clear Hindsight memory document."""
    failed_lines = "\n".join(f"- DO NOT REPEAT (Failed): {item}" for item in inc.get("failed_fixes", []))
    if not failed_lines:
        failed_lines = "- None recorded yet."
    tags = ", ".join(inc.get("tags", []))
    return (
        f"Incident ID: {inc['id']}\n"
        f"Timestamp: {inc.get('timestamp', _utc_now_iso())}\n"
        f"Service: {inc['service']}\n"
        f"Error Signature: {inc['error_signature']}\n"
        f"Root Cause: {inc['root_cause']}\n"
        f"Dead-End Fixes That Failed Earlier:\n{failed_lines}\n"
        f"Verified Fix Summary: {inc.get('verified_fix_summary', '')}\n"
        f"Verified Fix Commands:\n{inc.get('verified_fix_cmd', '')}\n"
        f"Outcome: {inc.get('outcome', 'resolved')}\n"
        f"Tags: {tags}"
    )


class DejaVuMemoryBrain:
    """Coordinates Hindsight (aretain/arecall/areflect) and Groq chat models."""

    def __init__(self, store_path: Path | None = None) -> None:
        self.store_path = store_path or LOCAL_STORE_PATH
        self.hindsight_api_key = _get_env_or_secret("HINDSIGHT_API_KEY")
        self.hindsight_base_url = _get_env_or_secret("HINDSIGHT_BASE_URL", DEFAULT_HINDSIGHT_URL)
        self.bank_id = _get_env_or_secret("HINDSIGHT_BANK_ID", DEFAULT_BANK_ID) or DEFAULT_BANK_ID
        self.groq_api_key = _get_env_or_secret("GROQ_API_KEY")
        self._feedback_events: int = 0

        self._groq_client: Any = None
        if Groq is not None and self.groq_api_key:
            try:
                self._groq_client = Groq(api_key=self.groq_api_key)
            except Exception:
                self._groq_client = None

        self.active_groq_model = PRIMARY_GROQ_MODEL

    @property
    def hindsight_live(self) -> bool:
        return Hindsight is not None and bool(self.hindsight_api_key)

    @property
    def groq_live(self) -> bool:
        return self._groq_client is not None

    def status_summary(self) -> dict[str, Any]:
        return {
            "hindsight_live": self.hindsight_live,
            "groq_live": self.groq_live,
            "bank_id": self.bank_id,
            "model": self.active_groq_model,
            "mode_label": (
                "Hindsight + Groq Live"
                if self.hindsight_live and self.groq_live
                else "Partial Live"
                if (self.hindsight_live or self.groq_live)
                else "Local Fallback Mode"
            ),
        }

    def feedback_count(self) -> int:
        return self._feedback_events

    def memory_item_count(self) -> int:
        return len(self.load_local_incidents()) + self._feedback_events

    def _run_hindsight(self, coro_factory: Callable[[Any], Awaitable[Any]]) -> Any:
        """
        Execute an async Hindsight operation inside a dedicated Task/event loop.

        Creates and closes a fresh Hindsight client within asyncio.run() on a
        worker thread when needed so aiohttp's timeout context manager always runs
        inside an active Task and never collides with Streamlit's event loop.
        """
        if not self.hindsight_live:
            raise RuntimeError("Hindsight API key is not configured.")

        async def _runner() -> Any:
            client = Hindsight(
                base_url=self.hindsight_base_url,
                api_key=self.hindsight_api_key,
            )
            try:
                return await coro_factory(client)
            finally:
                try:
                    await client.aclose()
                except Exception:
                    pass

        try:
            asyncio.get_running_loop()
            in_running_loop = True
        except RuntimeError:
            in_running_loop = False

        if not in_running_loop:
            return asyncio.run(_runner())

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, _runner()).result()

    async def _ensure_bank_async(self, client: Any) -> None:
        try:
            await client.acreate_bank(
                bank_id=self.bank_id,
                name="DejaVu Log Incident Memory",
            )
        except Exception:
            pass

    def _groq_chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
        max_tokens: int = 1400,
    ) -> tuple[str | None, str | None, str | None]:
        """Call Groq trying primary llama-3.3-70b-versatile, then openai/gpt-oss-120b."""
        if not self.groq_live:
            return None, None, None

        last_err: Exception | None = None
        for model_name in GROQ_MODELS:
            try:
                completion = self._groq_client.chat.completions.create(
                    model=model_name,
                    messages=messages,
                    temperature=temperature,
                    max_completion_tokens=max_tokens,
                    top_p=0.9,
                )
                content = completion.choices[0].message.content or ""
                self.active_groq_model = model_name
                return content, model_name, None
            except Exception as exc:
                last_err = exc
                continue

        return None, None, _friendly_error(last_err) if last_err else "Groq call failed."

    def load_local_incidents(self) -> list[dict[str, Any]]:
        if not self.store_path.exists():
            return []
        try:
            data = json.loads(self.store_path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save_local_incidents(self, incidents: list[dict[str, Any]]) -> None:
        self.store_path.write_text(json.dumps(incidents, indent=2), encoding="utf-8")

    def _upsert_local_incident(self, incident: dict[str, Any]) -> None:
        incidents = self.load_local_incidents()
        updated = False
        for idx, existing in enumerate(incidents):
            if existing.get("id") == incident.get("id"):
                incidents[idx] = incident
                updated = True
                break
        if not updated:
            incidents.insert(0, incident)
        self._save_local_incidents(incidents)

    def next_incident_id(self) -> str:
        incidents = self.load_local_incidents()
        numbers = []
        for inc in incidents:
            match = re.search(r"INC-(\d+)", str(inc.get("id", "")))
            if match:
                numbers.append(int(match.group(1)))
        next_num = max(numbers, default=2105) + 1
        return f"INC-{next_num}"

    def retain_incident(
        self,
        service: str,
        error_signature: str,
        root_cause: str,
        failed_fixes: list[str],
        verified_fix_cmd: str,
        verified_fix_summary: str = "",
        incident_id: str | None = None,
        timestamp: str | None = None,
        tags: list[str] | None = None,
        outcome: str = "resolved",
        source: str = "manual",
    ) -> dict[str, Any]:
        """Retain an incident in Hindsight and persist structured metadata locally."""
        clean_failed = [f.strip() for f in failed_fixes if f and f.strip()]
        inc_id = incident_id or self.next_incident_id()
        record: dict[str, Any] = {
            "id": inc_id,
            "timestamp": timestamp or _utc_now_iso(),
            "service": service.strip(),
            "error_signature": error_signature.strip(),
            "root_cause": root_cause.strip(),
            "failed_fixes": clean_failed,
            "verified_fix_summary": (verified_fix_summary or "Apply verified remediation command.").strip(),
            "verified_fix_cmd": verified_fix_cmd.strip(),
            "tags": tags or [service.strip().lower().replace(" ", "-")],
            "outcome": outcome,
            "source": source,
        }

        self._upsert_local_incident(record)

        hindsight_synced = False
        hindsight_error = None
        if self.hindsight_live:
            async def _retain_one(client: Any) -> None:
                await self._ensure_bank_async(client)
                await client.aretain(
                    bank_id=self.bank_id,
                    content=_format_incident_document(record),
                    context="it-incident-postmortem",
                    document_id=inc_id,
                    metadata={
                        "incident_id": inc_id,
                        "service": record["service"],
                        "outcome": outcome,
                    },
                    tags=record["tags"],
                )

            try:
                self._run_hindsight(_retain_one)
                hindsight_synced = True
            except Exception as exc:
                hindsight_error = _friendly_error(exc)

        return {
            "incident": record,
            "hindsight_synced": hindsight_synced,
            "hindsight_error": hindsight_error,
        }

    def seed_sample_incidents(self) -> dict[str, Any]:
        """Seed realistic multi-service incidents into local store and Hindsight."""
        existing_ids = {inc.get("id") for inc in self.load_local_incidents()}
        newly_added = 0
        records_to_sync: list[dict[str, Any]] = []

        for sample in SAMPLE_INCIDENTS:
            if sample["id"] not in existing_ids:
                newly_added += 1
            record = {
                "id": sample["id"],
                "timestamp": sample["timestamp"],
                "service": sample["service"],
                "error_signature": sample["error_signature"],
                "root_cause": sample["root_cause"],
                "failed_fixes": [f.strip() for f in sample["failed_fixes"] if f.strip()],
                "verified_fix_summary": sample["verified_fix_summary"],
                "verified_fix_cmd": sample["verified_fix_cmd"],
                "tags": sample["tags"],
                "outcome": sample["outcome"],
                "source": "seed",
            }
            self._upsert_local_incident(record)
            records_to_sync.append(record)

        hindsight_count = 0
        errors: list[str] = []
        if self.hindsight_live:
            async def _retain_all(client: Any) -> int:
                await self._ensure_bank_async(client)
                synced = 0
                for rec in records_to_sync:
                    await client.aretain(
                        bank_id=self.bank_id,
                        content=_format_incident_document(rec),
                        context="it-incident-postmortem",
                        document_id=rec["id"],
                        metadata={
                            "incident_id": rec["id"],
                            "service": rec["service"],
                            "outcome": rec["outcome"],
                        },
                        tags=rec["tags"],
                    )
                    synced += 1
                return synced

            try:
                hindsight_count = self._run_hindsight(_retain_all)
            except Exception as exc:
                errors.append(_friendly_error(exc))

        return {
            "total_samples": len(SAMPLE_INCIDENTS),
            "newly_added": newly_added,
            "hindsight_synced": hindsight_count,
            "errors": errors,
        }

    def _local_rank_incidents(self, crash_log: str, top_k: int = 3) -> list[tuple[float, dict[str, Any]]]:
        incidents = self.load_local_incidents()
        if not incidents:
            return []
        query_tokens = _tokenize(crash_log)
        normalized_log = _normalize_service_name(crash_log)
        scored: list[tuple[float, dict[str, Any]]] = []
        for inc in incidents:
            corpus = " ".join([
                inc.get("service", ""),
                inc.get("error_signature", ""),
                inc.get("root_cause", ""),
                " ".join(inc.get("tags", [])),
                " ".join(inc.get("failed_fixes", [])),
                inc.get("verified_fix_cmd", ""),
            ])
            doc_tokens = _tokenize(corpus)
            if not query_tokens or not doc_tokens:
                score = 0.0
            else:
                overlap = len(query_tokens & doc_tokens)
                cosine = overlap / max((len(query_tokens) * len(doc_tokens)) ** 0.5, 1.0)
                containment = overlap / max(min(len(query_tokens), len(doc_tokens)), 1)
                score = 0.5 * cosine + 0.5 * containment
                norm_service = _normalize_service_name(inc.get("service", ""))
                if norm_service and norm_service in normalized_log:
                    score += 0.35
            scored.append((round(min(score, 0.99), 2), inc))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return scored[:top_k]

    def _recall_from_hindsight(self, crash_log: str) -> tuple[list[str], str | None]:
        if not self.hindsight_live:
            return [], None

        async def _recall(client: Any) -> list[str]:
            await self._ensure_bank_async(client)
            query = (
                "Find matching past crash incidents, root causes, dead-end fixes that failed, "
                f"and verified fix commands for this crash log:\n{crash_log[:1800]}"
            )
            response = await client.arecall(
                bank_id=self.bank_id,
                query=query,
                budget="mid",
                max_tokens=2048,
            )
            results = getattr(response, "results", None) or []
            return [getattr(item, "text", str(item)) for item in results if getattr(item, "text", str(item))]

        try:
            snippets = self._run_hindsight(_recall)
            return snippets, None
        except Exception as exc:
            return [], _friendly_error(exc)

    def _groq_synthesize_triage(
        self,
        crash_log: str,
        recalled_snippets: list[str],
        local_matches: list[tuple[float, dict[str, Any]]],
    ) -> tuple[dict[str, Any] | None, str | None]:
        if not self.groq_live:
            return None, None

        local_context_blocks = [
            f"[Local Match score={score:.2f}]\n{_format_incident_document(inc)}"
            for score, inc in local_matches
        ]
        memory_context = "\n\n".join(
            [*recalled_snippets, *local_context_blocks]
        ).strip() or "No prior incidents found in memory."

        system_prompt = (
            "You are DejaVu Log, a concise SRE incident triage assistant. "
            "Given a new crash log and recalled historical incident memories, identify the closest past match, "
            "explicitly warn against dead-end fixes that failed earlier, and recommend the exact verified fix. "
            "Return ONLY valid JSON with this exact schema:\n"
            "{\n"
            '  "detected_service": "string",\n'
            '  "error_signature": "string",\n'
            '  "severity": "High | Medium | Low",\n'
            '  "closest_match": {\n'
            '    "incident_id": "string or None",\n'
            '    "service": "string",\n'
            '    "similarity_label": "Strong Match | Partial Match | Novel Incident",\n'
            '    "similarity_score": 0.0,\n'
            '    "why_it_matches": "concise 1-2 sentence explanation"\n'
            "  },\n"
            '  "do_not_repeat": [\n'
            '    {"action": "failed fix attempt", "why_it_failed": "concise reason"}\n'
            "  ],\n"
            '  "recommended_fix": {\n'
            '    "summary": "concise next step",\n'
            '    "commands": ["exact shell/kubectl/SQL command"],\n'
            '    "verification": "how to confirm recovery"\n'
            "  }\n"
            "}"
        )
        user_prompt = (
            f"### INCOMING CRASH LOG\n{crash_log[:3000]}\n\n"
            f"### RECALLED INCIDENT MEMORY\n{memory_context[:4500]}"
        )

        raw_content, _, groq_err = self._groq_chat(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            max_tokens=1400,
        )
        if raw_content is None:
            return None, groq_err
        parsed = _extract_json_block(raw_content)
        if parsed is None:
            return None, "Model returned an unformatted reply; used local matcher."
        return parsed, None

    def _fallback_triage(
        self,
        crash_log: str,
        local_matches: list[tuple[float, dict[str, Any]]],
    ) -> dict[str, Any]:
        """Deterministic offline triage when Groq/Hindsight keys are absent."""
        top_score, top_inc = local_matches[0] if local_matches else (0.0, None)
        first_error_line = next(
            (
                line.strip()
                for line in crash_log.splitlines()
                if any(k in line.upper() for k in ("ERROR", "EXCEPTION", "OOM", "DEADLOCK", "504", "TIMEOUT"))
            ),
            crash_log.splitlines()[0].strip() if crash_log.splitlines() else "Unknown crash signature",
        )

        if top_inc and top_score >= 0.25:
            label = "Strong Match" if top_score >= 0.5 else "Partial Match"
            do_not_repeat = []
            for item in top_inc.get("failed_fixes", []):
                if "(" in item and item.endswith(")"):
                    action, reason = item.split("(", 1)
                    do_not_repeat.append({
                        "action": action.strip(),
                        "why_it_failed": reason.rstrip(").").strip(),
                    })
                else:
                    do_not_repeat.append({"action": item, "why_it_failed": "Failed in prior outage."})

            cmds = [c.strip() for c in top_inc.get("verified_fix_cmd", "").splitlines() if c.strip()]
            return {
                "detected_service": top_inc["service"],
                "error_signature": top_inc["error_signature"],
                "severity": "High",
                "closest_match": {
                    "incident_id": top_inc["id"],
                    "service": top_inc["service"],
                    "similarity_label": label,
                    "similarity_score": top_score,
                    "why_it_matches": (
                        f"Shares error signature with {top_inc['id']} ({top_inc['timestamp']}). "
                        f"Root cause: {top_inc['root_cause']}"
                    ),
                },
                "do_not_repeat": do_not_repeat,
                "recommended_fix": {
                    "summary": top_inc.get("verified_fix_summary", "Apply previously verified fix."),
                    "commands": cmds or ["# Inspect service logs and apply rollback"],
                    "verification": f"Verify {top_inc['service']} error rate drops and pods remain Ready.",
                },
            }

        return {
            "detected_service": "Unclassified Service",
            "error_signature": first_error_line[:180],
            "severity": "Medium",
            "closest_match": {
                "incident_id": None,
                "service": "None",
                "similarity_label": "Novel Incident",
                "similarity_score": round(top_score, 2),
                "why_it_matches": (
                    "No matching outage found yet. Load sample past outages in Step 1 or save this incident once resolved."
                ),
            },
            "do_not_repeat": [],
            "recommended_fix": {
                "summary": "Inspect failing dependency and resource limits before restarting pods.",
                "commands": [
                    "kubectl get events --sort-by=.lastTimestamp | tail -n 25",
                    "kubectl top pods -A",
                ],
                "verification": "Confirm dependency latency and container exit codes stabilize.",
            },
        }

    def recall_and_triage(self, crash_log: str) -> dict[str, Any]:
        """Run Hindsight recall + Groq triage with clean fallback."""
        recalled_snippets, recall_err = self._recall_from_hindsight(crash_log)
        local_matches = self._local_rank_incidents(crash_log, top_k=3)

        triage_data, groq_err = self._groq_synthesize_triage(crash_log, recalled_snippets, local_matches)
        used_fallback = triage_data is None
        if triage_data is None:
            triage_data = self._fallback_triage(crash_log, local_matches)

        return {
            "triage": triage_data,
            "recalled_snippets": recalled_snippets,
            "local_matches": [
                {"score": score, "incident": inc} for score, inc in local_matches
            ],
            "used_fallback": used_fallback,
            "recall_error": recall_err,
            "groq_error": groq_err,
        }

    def record_fix_feedback(
        self,
        crash_log: str,
        triage: dict[str, Any],
        worked: bool,
        notes: str = "",
    ) -> dict[str, Any]:
        """Immediately retain live fix outcome feedback into Hindsight + local store."""
        closest = triage.get("closest_match", {})
        matched_id = closest.get("incident_id")
        service = triage.get("detected_service") or closest.get("service") or "UnknownService"
        signature = triage.get("error_signature") or "Runtime crash"
        rec_fix = triage.get("recommended_fix", {})
        commands_text = "\n".join(rec_fix.get("commands", []))
        outcome_label = "worked" if worked else "failed"

        incidents = self.load_local_incidents()
        target_inc = next((inc for inc in incidents if inc.get("id") == matched_id), None)

        if target_inc is not None:
            if not worked:
                failed_entry = f"{rec_fix.get('summary', 'Suggested fix')} ({notes.strip() or 'Failed during live triage'})"
                if failed_entry not in target_inc["failed_fixes"]:
                    target_inc["failed_fixes"].append(failed_entry)
            elif notes.strip():
                target_inc["verified_fix_summary"] = f"{target_inc['verified_fix_summary']} Verified: {notes.strip()}"
            self._upsert_local_incident(target_inc)
        elif worked:
            self.retain_incident(
                service=service,
                error_signature=signature,
                root_cause=notes.strip() or f"Resolved via triage ({rec_fix.get('summary', '')})",
                failed_fixes=[],
                verified_fix_cmd=commands_text,
                verified_fix_summary=rec_fix.get("summary", ""),
                source="live-triage",
            )

        self._feedback_events += 1
        feedback_doc_id = f"FEEDBACK-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
        feedback_content = (
            f"Live Triage Outcome Feedback ({outcome_label.upper()})\n"
            f"Service: {service}\n"
            f"Related Incident: {matched_id or 'Novel'}\n"
            f"Error Signature: {signature}\n"
            f"Attempted Fix Summary: {rec_fix.get('summary', '')}\n"
            f"Attempted Commands:\n{commands_text}\n"
            f"Engineer Notes: {notes.strip() or 'No extra notes provided.'}\n"
            f"Rule Update: {'Reinforce this fix as verified.' if worked else 'DO NOT REPEAT this fix — marked as dead-end in live triage.'}\n"
            f"Log Excerpt: {crash_log[:400]}"
        )

        hindsight_synced = False
        hindsight_error = None
        if self.hindsight_live:
            async def _retain_feedback(client: Any) -> None:
                await self._ensure_bank_async(client)
                await client.aretain(
                    bank_id=self.bank_id,
                    content=feedback_content,
                    context="live-triage-feedback",
                    document_id=feedback_doc_id,
                    metadata={
                        "service": service,
                        "related_incident_id": matched_id or "",
                        "worked": worked,
                    },
                    tags=[service.lower(), f"fix-{outcome_label}"],
                )

            try:
                self._run_hindsight(_retain_feedback)
                hindsight_synced = True
            except Exception as exc:
                hindsight_error = _friendly_error(exc)

        return {
            "worked": worked,
            "feedback_id": feedback_doc_id,
            "hindsight_synced": hindsight_synced,
            "hindsight_error": hindsight_error,
        }

    def reflect_patterns(self) -> dict[str, Any]:
        """Use Hindsight reflect + Groq to synthesize cross-incident patterns."""
        incidents = self.load_local_incidents()
        raw_reflection = ""
        reflect_error = None

        if self.hindsight_live:
            async def _reflect(client: Any) -> str:
                await self._ensure_bank_async(client)
                response = await client.areflect(
                    bank_id=self.bank_id,
                    query=(
                        "Synthesize the recurring failure patterns, shared root-cause triggers, "
                        "and dead-end fixes that engineers repeatedly try and fail with across all incidents."
                    ),
                    budget="mid",
                    max_tokens=2048,
                )
                return getattr(response, "text", str(response)) or ""

            try:
                raw_reflection = self._run_hindsight(_reflect)
            except Exception as exc:
                reflect_error = _friendly_error(exc)

        if self.groq_live and (raw_reflection or incidents):
            context_text = raw_reflection or "\n\n".join(_format_incident_document(i) for i in incidents[:10])
            prompt = (
                "Synthesize 3 to 5 concise, actionable cross-incident engineering rules from this memory data. "
                "Return ONLY valid JSON matching:\n"
                "{\n"
                '  "patterns": [\n'
                "    {\n"
                '      "title": "short rule title",\n'
                '      "trigger_rule": "when X happens, check Y",\n'
                '      "anti_pattern": "what engineers should stop doing",\n'
                '      "confidence": "High | Medium",\n'
                '      "reasoning": "concise evidence across incidents",\n'
                '      "incident_ids": ["INC-..."]\n'
                "    }\n"
                "  ]\n"
                "}"
            )
            raw_content, _, groq_err = self._groq_chat(
                messages=[
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": context_text[:5500]},
                ],
                temperature=0.2,
                max_tokens=1400,
            )
            if raw_content:
                parsed = _extract_json_block(raw_content)
                if parsed and isinstance(parsed.get("patterns"), list):
                    return {
                        "patterns": parsed["patterns"],
                        "raw_reflection": raw_reflection,
                        "reflect_error": reflect_error,
                        "used_fallback": False,
                    }
            elif groq_err:
                reflect_error = reflect_error or groq_err

        patterns = self._fallback_patterns(incidents)
        return {
            "patterns": patterns,
            "raw_reflection": raw_reflection,
            "reflect_error": reflect_error,
            "used_fallback": True,
        }

    def _fallback_patterns(self, incidents: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not incidents:
            return []

        ids = {inc["id"] for inc in incidents}
        patterns: list[dict[str, Any]] = []

        if "INC-2041" in ids or "INC-2089" in ids:
            patterns.append({
                "title": "Pool & Socket Exhaustion Under Traffic Bursts",
                "trigger_rule": (
                    "When 504s or TLS timeouts spike alongside burst traffic, inspect connection pool caps "
                    "and OS conntrack/TIME_WAIT limits before changing upstream timeouts."
                ),
                "anti_pattern": "Rolling pod restarts or raising retry/proxy timeouts (re-saturates the same pool).",
                "confidence": "High",
                "reasoning": "Seen across Redis pool saturation and outbound webhook conntrack exhaustion.",
                "incident_ids": [i for i in ("INC-2041", "INC-2089") if i in ids],
            })

        if "INC-2058" in ids or "INC-2103" in ids:
            patterns.append({
                "title": "Unbounded Batch Jobs Trigger Container & Group Eviction",
                "trigger_rule": (
                    "When workers hit Exit 137 (OOMKilled) or Kafka rebalance storms during sweeps, "
                    "bound batch/poll sizes with keyset pagination."
                ),
                "anti_pattern": "Increasing container RAM alone or resetting consumer offsets.",
                "confidence": "High",
                "reasoning": "Large unbounded payloads exceed both memory limits and poll heartbeat windows.",
                "incident_ids": [i for i in ("INC-2058", "INC-2103") if i in ids],
            })

        if "INC-2074" in ids:
            patterns.append({
                "title": "Horizontal Scaling Amplifies Row-Lock Deadlocks",
                "trigger_rule": (
                    "During flash promos with DB error 1213, enforce deterministic lock ordering and cap writer concurrency."
                ),
                "anti_pattern": "Scaling API replicas up during lock contention (multiplies competing transactions).",
                "confidence": "High",
                "reasoning": "Observed directly when CheckoutAPI replica scale-out tripled MySQL deadlock rate.",
                "incident_ids": ["INC-2074"],
            })

        if not patterns:
            for inc in incidents[:3]:
                patterns.append({
                    "title": f"{inc['service']} Recurring Mitigation",
                    "trigger_rule": inc["verified_fix_summary"],
                    "anti_pattern": inc["failed_fixes"][0] if inc.get("failed_fixes") else "Avoid unverified restarts.",
                    "confidence": "Medium",
                    "reasoning": inc["root_cause"],
                    "incident_ids": [inc["id"]],
                })

        return patterns