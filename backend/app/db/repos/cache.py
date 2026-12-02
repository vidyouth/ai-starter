"""llm_cache access (DATA.md section 2.1). The only place that writes SQL for this table."""

from typing import Any

from psycopg.types.json import Jsonb

from app.db.repos.base import BaseRepo


class CacheRepo(BaseRepo):
    async def get(self, key: str) -> dict[str, Any] | None:
        """Return the cached row and bump hit_count / last_hit_at in one statement
        (so a hit is one round trip)."""
        return await self.fetch_one(
            "update llm_cache set hit_count = hit_count + 1, last_hit_at = now() "
            "where key = %s returning response, usage, hit_count",
            (key,),
        )

    async def put(
        self,
        *,
        key: str,
        provider: str,
        model: str,
        purpose: str,
        prompt_version: str,
        response: dict[str, Any],
        usage: dict[str, Any] | None,
    ) -> None:
        # do nothing on conflict: two concurrent misses for one key store the same response.
        await self.execute(
            "insert into llm_cache (key, provider, model, purpose, prompt_version, response, usage)"
            " values (%s, %s, %s, %s, %s, %s, %s) on conflict (key) do nothing",
            (
                key,
                provider,
                model,
                purpose,
                prompt_version,
                Jsonb(response),
                Jsonb(usage) if usage is not None else None,
            ),
        )

    async def delete(self, key: str) -> int:
        return await self.execute("delete from llm_cache where key = %s", (key,))
