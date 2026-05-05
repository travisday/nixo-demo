import logging
import os

from openai import AsyncOpenAI

from models import MatchResult, NewGroupResult, RelevanceResult

_client = AsyncOpenAI()


def _llm_model() -> str:
    return os.environ.get("LLM_MODEL", "gpt-4o-mini")


logger = logging.getLogger(__name__)


async def check_relevance(text: str) -> RelevanceResult:
    model = _llm_model()
    logger.debug(
        "Calling LLM for relevance", extra={"text_preview": text[:80], "model": model}
    )
    resp = await _client.beta.chat.completions.parse(
        model=model,
        messages=[
            {
                "role": "system",
                "content": (
                    "You decide whether a Slack message requires attention from a Forward-Deployed Engineer. "
                    "Mark it RELEVANT if the message brings value: it reports a problem, asks a question, "
                    "raises confusion, requests a feature, communicates a decision, or otherwise carries "
                    "new information an engineer would need to read and potentially act on. "
                    "Short fragments, location qualifiers, or apparent continuations of a prior thought are "
                    "RELEVANT — they narrow down a problem even if incomplete on their own. "
                    "Mark it NOT RELEVANT only for unambiguous social noise: emoji-only reactions, "
                    "simple acknowledgements ('ok', 'thanks!', 'got it'), or pure off-topic chatter. "
                    "When in doubt, mark RELEVANT."
                ),
            },
            {"role": "user", "content": f"Message: {text}"},
        ],
        response_format=RelevanceResult,
    )
    result = resp.choices[0].message.parsed or RelevanceResult(relevant=True)
    logger.debug("Relevance result", extra={"relevant": result.relevant})
    return result


async def judge_match(
    message_text: str,
    candidates: list[dict],
) -> MatchResult:
    """
    Given the new message and a list of candidate tickets, decide which (if any)
    it belongs to. The model returns the chosen group_key, or null for none.

    Each candidate dict carries:
        group_key, title, recent_messages (list[str]),
        seconds_since_update (int), same_channel (bool), similarity (float).

    The prompt describes the heuristic the model should apply (recency in the
    same channel as a strong signal when topics align, semantic similarity as
    the long-range signal, reject if topic clearly differs even within the
    recency window). No examples are hard-coded.
    """
    if not candidates:
        return MatchResult(group_key=None)

    logger.debug(
        "Calling LLM for match judgment",
        extra={"candidate_count": len(candidates)},
    )

    blocks = []
    for i, c in enumerate(candidates, start=1):
        recent = (
            "\n".join(f"    - {m}" for m in c.get("recent_messages", []))
            or "    (no prior messages)"
        )
        blocks.append(
            f"Candidate {i}:\n"
            f"  group_key: {c['group_key']}\n"
            f"  title: {c['title']}\n"
            f"  same_channel_as_new_message: {c['same_channel']}\n"
            f"  seconds_since_last_update: {c['seconds_since_update']}\n"
            f"  semantic_similarity: {c['similarity']:.3f}\n"
            f"  recent_messages:\n{recent}"
        )
    candidates_block = "\n\n".join(blocks)

    resp = await _client.beta.chat.completions.parse(
        model=_llm_model(),
        messages=[
            {
                "role": "system",
                "content": (
                    "You decide whether a new Slack message belongs to one of the existing tickets "
                    "listed below, or whether it should start a new ticket.\n\n"
                    "Apply this reasoning:\n"
                    "1. Recency in the same channel is the strongest grouping signal. The shorter the time "
                    "since the last update and the less standalone meaning the new message carries on its "
                    "own, the more weight recency should get — a message that cannot be understood without "
                    "prior context almost certainly belongs to the most recent same-channel ticket.\n"
                    "2. Reject a same-channel recency match only when the topic clearly contradicts the "
                    "candidate. Ambiguity or incompleteness is not a reason to reject — default toward "
                    "grouping.\n"
                    "3. High semantic similarity across time or channels signals the same underlying issue "
                    "even without recency.\n"
                    "4. If multiple candidates plausibly fit, pick the best one. If none fit, return "
                    "group_key=null so a new ticket is created.\n\n"
                    "Return the group_key of the chosen candidate, or null."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"New message: {message_text}\n\n"
                    f"Existing candidate tickets:\n\n{candidates_block}"
                ),
            },
        ],
        response_format=MatchResult,
    )
    result = resp.choices[0].message.parsed or MatchResult(group_key=None)

    if result.group_key and result.group_key not in {
        c["group_key"] for c in candidates
    }:
        logger.warning(
            "LLM returned group_key not in candidate set; treating as no match",
            extra={"returned": result.group_key},
        )
        return MatchResult(group_key=None)

    logger.debug("Match result", extra={"group_key": result.group_key})
    return result


async def classify_new_group(text: str) -> NewGroupResult:
    logger.debug(
        "Calling LLM for new group classification", extra={"text_preview": text[:80]}
    )
    resp = await _client.beta.chat.completions.parse(
        model=_llm_model(),
        messages=[
            {
                "role": "system",
                "content": (
                    "You classify customer Slack messages for a Forward-Deployed Engineer. "
                    "Return:\n"
                    "- category: bug | feature_request | support_question | general_question\n"
                    "- group_key: a short kebab-case slug summarizing the issue\n"
                    "- title: a concise one-line summary (≤10 words)"
                ),
            },
            {"role": "user", "content": f"Message: {text}"},
        ],
        response_format=NewGroupResult,
    )
    result = resp.choices[0].message.parsed or NewGroupResult(
        category="general_question",
        group_key="unclassified",
        title="Unclassified message",
    )
    logger.debug(
        "New group classification result",
        extra={"group_key": result.group_key, "category": result.category},
    )
    return result
