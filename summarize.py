import os
import sys
import textwrap
from dataclasses import dataclass
from typing import List
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()  # loads .env
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

SYSTEM = """You are a concise technical summarizer.
Return short, clear outputs that a busy engineering manager can scan.
If the input is very long, identify the main themes.
Always include:
- a 3–5 sentence summary
- 5–8 bullet points of key takeaways
- 3 suggested action items (if applicable)
Keep it objective and non-fluffy.
"""

USER_TEMPLATE = """Summarize the following content.

Constraints:
- Target length: ~150-250 words summary
- Bullets: crisp, one line each
- Preserve important numbers, names, and dates
- If content is opinionated, label it as such

Content:
---
{content}
---
"""

@dataclass
class SummaryResult:
    summary: str
    bullets: List[str]
    actions: List[str]

def chunk_text(s: str, max_chars: int = 12000) -> List[str]:
    # naive chunking to avoid token limits for very long text
    s = s.strip()
    if len(s) <= max_chars:
        return [s]
    chunks = []
    start = 0
    while start < len(s):
        end = min(start + max_chars, len(s))
        # try to cut on paragraph boundary
        cut = s.rfind("\n\n", start, end)
        if cut == -1 or cut <= start + 1000:
            cut = end
        chunks.append(s[start:cut])
        start = cut
    return chunks

def summarize_chunk(text: str) -> SummaryResult:
    user = USER_TEMPLATE.format(content=text)
    resp = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role":"system", "content": SYSTEM},
            {"role":"user", "content": user}
        ],
        temperature=0.3
    )
    raw = resp.choices[0].message.content.strip()

    # Very simple parsing heuristic:
    # expect sections separated by headers; if not present, fallback.
    summary = []
    bullets = []
    actions = []

    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    current = None
    for ln in lines:
        lower = ln.lower()
        if "summary" in lower and len(lower) <= 20:
            current = "summary"
            continue
        if "key takeaways" in lower and len(lower) <= 30:
            current = "bullets"
            continue
        if ("actions" in lower or "action items" in lower) and len(lower) <= 30:
            current = "actions"
            continue

        if current == "summary":
            summary.append(ln)
        elif current == "bullets":
            if ln.startswith(("-", "•", "*")):
                ln = ln.lstrip("-•* ").strip()
            bullets.append(ln)
        elif current == "actions":
            if ln.startswith(("-", "•", "*")):
                ln = ln.lstrip("-•* ").strip()
            actions.append(ln)
        else:
            # fallback before any header: treat as summary body
            summary.append(ln)

    if not summary:
        summary = [raw]

    # tidy
    summary_text = " ".join(summary)
    bullets = [b for b in bullets if b][:8]
    actions = [a for a in actions if a][:3]

    return SummaryResult(summary=summary_text, bullets=bullets, actions=actions)

def merge_results(results: List[SummaryResult]) -> SummaryResult:
    if len(results) == 1:
        return results[0]
    # Combine multiple chunk summaries into a single one
    combined_summary = " ".join([r.summary for r in results])[:2000]
    # de-duplicate bullets by text
    seen = set()
    combined_bullets = []
    for r in results:
        for b in r.bullets:
            key = b.lower()
            if key not in seen:
                seen.add(key)
                combined_bullets.append(b)
    combined_bullets = combined_bullets[:10]

    combined_actions = []
    seen_a = set()
    for r in results:
        for a in r.actions:
            key = a.lower()
            if key not in seen_a:
                seen_a.add(key)
                combined_actions.append(a)
    combined_actions = combined_actions[:5]

    return SummaryResult(combined_summary, combined_bullets, combined_actions)

def main():
    if len(sys.argv) < 2:
        print("Usage: python summarize.py \"Your text here\"")
        print("Tip: You can also pipe a file: python summarize.py \"$(cat myfile.txt)\"")
        sys.exit(1)

    content = sys.argv[1]
    chunks = chunk_text(content)
    results = [summarize_chunk(c) for c in chunks]
    final = merge_results(results)

    print("\n==== SUMMARY ====\n")
    print(textwrap.fill(final.summary, width=100))
    print("\n==== KEY TAKEAWAYS ====\n")
    for i, b in enumerate(final.bullets, 1):
        print(f"{i}. {b}")
    if final.actions:
        print("\n==== SUGGESTED ACTIONS ====\n")
        for i, a in enumerate(final.actions, 1):
            print(f"{i}. {a}")

if __name__ == "__main__":
    main()