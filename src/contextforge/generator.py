"""Context generator exporting optimized ContextPackage in Markdown, JSON, or plain text."""

from __future__ import annotations

from contextforge.models import ContextPackage, ExportFormat


def export_context(package: ContextPackage, fmt: ExportFormat = ExportFormat.markdown) -> str:
    if fmt == ExportFormat.json:
        return package.model_dump_json(indent=2)

    if fmt == ExportFormat.text:
        lines = [
            f"TASK: {package.task}",
            f"INTENT: {package.task_profile.intent}",
            f"GENERATED_AT: {package.generated_at}",
            f"TOKENS: {package.used_tokens} / {package.token_budget} ({package.utilization * 100:.1f}%)",
            f"FILES: {len(package.items)} (excluded={package.excluded_count}, deduplicated={package.deduplicated_count})",
            "",
        ]
        for item in package.items:
            lines.append(f"=== {item.file_path} (lines {item.start_line}-{item.end_line}, ~{item.token_estimate} tok) ===")
            lines.append(f"Reason: {item.reason}")
            lines.append(item.content)
            lines.append("")
        return "\n".join(lines)

    # Default: Markdown
    lines = [
        f"# Context Package: {package.task}",
        "",
        f"- **Intent:** `{package.task_profile.intent}`",
        f"- **Tokens:** `{package.used_tokens}` / `{package.token_budget}` (`{package.utilization * 100:.1f}%`)",
        f"- **Selected Files:** `{len(package.items)}` (excluded: `{package.excluded_count}`, deduplicated: `{package.deduplicated_count}`)",
        "",
        "## Selection Rationale",
        "",
    ]
    for exp in package.explanation:
        lines.append(f"- {exp}")
    lines.append("")
    lines.append("## Code Context")
    lines.append("")
    for item in package.items:
        ext = item.file_path.rsplit(".", 1)[-1] if "." in item.file_path else ""
        lines.append(f"### `{item.file_path}` (L{item.start_line}–L{item.end_line}, ~{item.token_estimate} tokens)")
        lines.append(f"> {item.reason}")
        lines.append("")
        lines.append(f"```{ext}")
        lines.append(item.content)
        lines.append("```")
        lines.append("")
    return "\n".join(lines)
