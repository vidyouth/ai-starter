"""agent_runs access (DATA.md section 2.1): the trace store behind /api/runs."""

from typing import Any

from psycopg.types.json import Jsonb

from app.db.repos.base import BaseRepo

SUMMARY_COLS = (
    "id, created_at, question, mode, status, refused, confidence_band, critic_verdict,"
    " iterations, latency_ms, source"
)


class AgentRunsRepo(BaseRepo):
    async def create(
        self,
        *,
        run_id: str,
        source: str,
        question: str,
        mode: str,
        options: dict[str, Any],
        provider: str,
        model: str,
        model_cheap: str,
    ) -> None:
        await self.execute(
            "insert into agent_runs (id, source, question, mode, options, provider, model,"
            " model_cheap, status) values (%s, %s, %s, %s, %s, %s, %s, %s, 'running')",
            (run_id, source, question, mode, Jsonb(options), provider, model, model_cheap),
        )

    async def finish(
        self,
        run_id: str,
        *,
        status: str,
        answer: str | None,
        final: dict[str, Any] | None,
        events: list[dict[str, Any]],
        latency_ms: int,
        first_token_ms: int | None,
        usage: dict[str, Any] | None,
        demo_replay: bool,
        error: str | None,
        refused: bool = False,
        confidence: float | None = None,
        confidence_band: str | None = None,
        iterations: int = 0,
        critic_verdict: str | None = None,
    ) -> None:
        await self.execute(
            "update agent_runs set status = %s, answer = %s, final = %s, events = %s,"
            " latency_ms = %s, first_token_ms = %s, usage = %s, demo_replay = %s, error = %s,"
            " refused = %s, confidence = %s, confidence_band = %s, iterations = %s,"
            " critic_verdict = %s where id = %s",
            (
                status,
                answer,
                Jsonb(final) if final is not None else None,
                Jsonb(events),
                latency_ms,
                first_token_ms,
                Jsonb(usage) if usage is not None else None,
                demo_replay,
                error,
                refused,
                confidence,
                confidence_band,
                iterations,
                critic_verdict,
                run_id,
            ),
        )

    async def list_runs(self, *, limit: int, source: str) -> list[dict[str, Any]]:
        return await self.fetch_all(
            f"select {SUMMARY_COLS} from agent_runs where source = %s"
            " order by created_at desc limit %s",
            (source, limit),
        )

    async def get_run(self, run_id: str) -> dict[str, Any] | None:
        return await self.fetch_one(
            f"select {SUMMARY_COLS}, answer, final, events from agent_runs where id = %s",
            (run_id,),
        )
