"""On-demand retrieval over saved Lura conversations.

Messages are graph nodes. Edges connect neighboring turns and messages that share
distinctive terms; retrieval returns a small, relevant neighborhood only when the
model calls the chat-history tool.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

_WORD = re.compile(r"[\w'-]{2,}", re.UNICODE)
_STOP = set("""а але без був була були бути в вам вас ваш ваша ваше ваші ви від він вона воно вони все всі де для до з за й і із її їх кожен коли ми мене мені мій моя моє мої на над не нема ні про це ця цей ці що щоб як так то та ти у це я the a an and or but if then is are was were be been to of for from in on at by with this that it its as we you your i me my our about can will would should could have has had not no do does did what when where who which how why into over under after before then them they he she his her their us any all""".split())


def _message_text(value: Any) -> str:
    if isinstance(value, str):
        text = value
    elif isinstance(value, list):
        text = " ".join(str(part.get("text", "")) for part in value if isinstance(part, dict) and part.get("type") == "text")
    else:
        text = str(value or "")
    text = re.sub(r"\[\[файл:.*?\]\]", " ", text, flags=re.S)
    text = re.sub(r"\[(?:attached_[^:]+_path):[^\]]+\]", " ", text, flags=re.I)
    return text[:12000].strip()


def _tokens(text: str) -> list[str]:
    return [token.casefold() for token in _WORD.findall(text) if token.casefold() not in _STOP]


def retrieve_chat_context(sessions: list[dict[str, Any]], current_id: str,
                          current_history: list[dict[str, Any]], query: str,
                          limit: int = 4, char_budget: int = 3200) -> str:
    """Rank message nodes, follow reply/related edges, and return compact excerpts."""
    terms = set(_tokens(query))
    if not terms:
        return "No searchable terms were found in the query."

    nodes: list[dict[str, Any]] = []
    seen_chats: set[str] = set()
    for session in sessions if isinstance(sessions, list) else []:
        if not isinstance(session, dict):
            continue
        sid = str(session.get("id", ""))
        history = current_history if sid == str(current_id) else session.get("messages", [])
        seen_chats.add(sid)
        title = str(session.get("title") or "Chat")[:80]
        for index, message in enumerate(history if isinstance(history, list) else []):
            if not isinstance(message, dict) or message.get("role") not in {"user", "assistant"}:
                continue
            text = _message_text(message.get("content"))
            words = _tokens(text)
            if text and words:
                nodes.append({"chat": sid, "title": title, "index": index,
                              "role": message.get("role"), "text": text,
                              "words": words, "counts": Counter(words)})
    if str(current_id) not in seen_chats:
        for index, message in enumerate(current_history if isinstance(current_history, list) else []):
            if isinstance(message, dict) and message.get("role") in {"user", "assistant"}:
                text = _message_text(message.get("content")); words = _tokens(text)
                if text and words:
                    nodes.append({"chat": str(current_id), "title": "Current chat", "index": index,
                                  "role": message.get("role"), "text": text,
                                  "words": words, "counts": Counter(words)})

    if not nodes:
        return "No saved chat messages are available."

    # Distinctive shared terms act as graph links; rare terms weigh more than common ones.
    document_frequency = Counter()
    for node in nodes:
        document_frequency.update(set(node["words"]))
    total_docs = len(nodes)
    idf = {term: math.log(1.0 + (total_docs - document_frequency[term] + .5) /
                              (document_frequency[term] + .5)) for term in terms}
    ranked = []
    for index, node in enumerate(nodes):
        score = 0.0
        for term in terms:
            tf = node["counts"].get(term, 0)
            if tf:
                score += idf[term] * (tf * 2.2) / (tf + 1.2)
        if score:
            ranked.append((score, index))
    ranked.sort(reverse=True)
    if not ranked:
        return "No relevant saved chat messages matched that query."

    selected: list[int] = []
    selected_chats: Counter[str] = Counter()
    for _score, index in ranked:
        chat = nodes[index]["chat"]
        if selected_chats[chat] >= 2:
            continue
        selected.append(index); selected_chats[chat] += 1
        if len(selected) >= max(1, min(int(limit), 6)):
            break

    # Follow a sequential edge to the answer/clarification paired with each hit.
    neighborhoods: list[int] = []
    for index in selected:
        node = nodes[index]
        neighborhoods.append(index)
        neighbor_index = index + 1 if node["role"] == "user" else index - 1
        if 0 <= neighbor_index < len(nodes):
            neighbor = nodes[neighbor_index]
            if neighbor["chat"] == node["chat"] and abs(neighbor["index"] - node["index"]) == 1:
                neighborhoods.append(neighbor_index)

    out: list[str] = []
    used: set[int] = set()
    remaining = max(500, int(char_budget))
    for index in neighborhoods:
        if index in used:
            continue
        used.add(index)
        node = nodes[index]
        excerpt = re.sub(r"\s+", " ", node["text"]).strip()
        cap = min(720, remaining)
        if cap < 100:
            break
        if len(excerpt) > cap:
            excerpt = excerpt[:cap - 1].rsplit(" ", 1)[0] + "…"
        out.append(f"[{node['title']} · {node['role']} message #{node['index'] + 1}] {excerpt}")
        remaining -= len(out[-1])
    return "\n".join(out) if out else "No relevant saved chat messages matched that query."
