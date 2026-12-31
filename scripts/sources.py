"""Local adapters. Emit transient records in traversal order, never print conversations."""
from datetime import datetime, timezone
import json


def chatgpt(path):
    """Walk only the selected branch of a conversations.json mapping."""
    with open(path, encoding="utf-8-sig") as stream:
        conversations = json.load(stream)
    if not isinstance(conversations, list):
        raise ValueError
    for ordinal, chat in enumerate(conversations):
        thread = chat.get("id") or chat.get("conversation_id") or f"ordinal-{ordinal}"
        mapping = chat["mapping"]
        node = chat["current_node"]
        if node is None and mapping:
            raise ValueError
        branch, seen = [], set()
        while node is not None:
            if node in seen:
                raise ValueError
            seen.add(node)
            item = mapping[node]
            if item.get("message"):
                branch.append((node, item["message"]))
            node = item.get("parent")
        for node, msg in reversed(branch):
            if msg["author"]["role"] != "user":
                continue
            if (msg.get("metadata") or {}).get("is_visually_hidden_from_conversation"):
                continue
            parts = msg["content"].get("parts") or []
            if not isinstance(parts, list):
                raise ValueError
            text = "\n".join(p for p in parts if isinstance(p, str)).strip()
            if not text:  # Only visible user-authored text is eligible here.
                continue
            when = msg["create_time"]
            if type(when) not in (int, float):
                raise ValueError
            at = datetime.fromtimestamp(when, timezone.utc).isoformat()
            yield dict(role="user", thread=thread, at=at, id=msg.get("id") or node, text=text)


def codex(path):
    """Read one rollout. Do not double-count response_item mirrors or inherited forks."""
    thread = None
    with open(path, encoding="utf-8-sig") as stream:
        for line in stream:
            if not line.strip():
                continue
            record = json.loads(line)
            if record["type"] == "session_meta":
                if thread is not None:
                    raise ValueError
                meta = record["payload"]
                source = meta.get("source")
                if (meta.get("forked_from_id") or source in ("subagent", "automation")
                        or isinstance(source, dict) and "subagent" in source):
                    return
                thread = meta["id"]
            elif record["type"] == "event_msg" and record["payload"]["type"] == "user_message":
                payload = record["payload"]
                text = payload["message"].strip()
                if not thread:
                    raise ValueError
                if not text or text.startswith(("<heartbeat>", "<automation", "Automation:",
                                                "<subagent_", "<codex_delegation>")):
                    continue
                yield dict(role="user", thread=thread, at=record["timestamp"],
                           id=payload.get("message_id"), text=text)
        if thread is None:
            raise ValueError


def records(kind, paths):
    if kind == "jsonl":
        if len(paths) != 1:
            raise ValueError
        with open(paths[0], "rb") as source:
            yield from source
    else:
        parse = chatgpt if kind == "chatgpt" else codex
        for path in dict.fromkeys(paths):
            for item in parse(path):
                yield json.dumps(item).encode("utf-8")
