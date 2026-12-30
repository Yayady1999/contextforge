"""Context optimizer: deduplicates content, enforces token budgets, and explains selection."""

from __future__ import annotations

import hashlib

from contextforge.models import ContextPackage, RetrievedItem, TaskProfile
from contextforge.security import estimate_tokens


def optimize_context(
    task: str,
    task_profile: TaskProfile,
    candidates: list[RetrievedItem],
    token_budget: int = 12000,
) -> ContextPackage:
    """Rank, deduplicate, and pack retrieved items strictly within `token_budget`."""
    budget = max(100, token_budget)
    selected: list[RetrievedItem] = []
    seen_hashes: set[str] = set()
    used_tokens = 0
    deduplicated_count = 0
    excluded_count = 0
    explanation: list[str] = []

    ranked = sorted(candidates, key=lambda x: x.scores.combined, reverse=True)

    for item in ranked:
        digest = hashlib.sha256(item.content.strip().encode("utf-8")).hexdigest()
        if digest in seen_hashes:
            deduplicated_count += 1
            continue
        seen_hashes.add(digest)

        remaining = budget - used_tokens
        if remaining <= 0:
            excluded_count += 1
            continue

        if item.token_estimate <= remaining:
            selected.append(item)
            used_tokens += item.token_estimate
            explanation.append(
                f"Included {item.file_path} ({item.token_estimate} tok, score={item.scores.combined:.3f}: {item.reason})"
            )
        elif remaining >= 250:
            # Truncate cleanly on line boundary to fit remaining budget
            char_limit = remaining * 4
            truncated_lines: list[str] = []
            acc = 0
            for line in item.content.splitlines():
                if acc + len(line) + 1 > char_limit:
                    break
                truncated_lines.append(line)
                acc += len(line) + 1
            snippet = "\n".join(truncated_lines) + "\n# ... [truncated to fit token budget]"
            tok = estimate_tokens(snippet)
            if tok <= remaining and truncated_lines:
                clipped = item.model_copy(
                    update={
                        "content": snippet,
                        "token_estimate": tok,
                        "end_line": item.start_line + len(truncated_lines) - 1,
                        "reason": f"{item.reason} (truncated)",
                    }
                )
                selected.append(clipped)
                used_tokens += tok
                explanation.append(
                    f"Included truncated {item.file_path} ({tok} tok, score={item.scores.combined:.3f}: {item.reason})"
                )
            else:
                excluded_count += 1
        else:
            excluded_count += 1

    utilization = round(used_tokens / budget, 4) if budget > 0 else 0.0
    return ContextPackage(
        task=task,
        task_profile=task_profile,
        token_budget=budget,
        used_tokens=used_tokens,
        utilization=utilization,
        items=selected,
        excluded_count=excluded_count,
        deduplicated_count=deduplicated_count,
        explanation=explanation,
    )
