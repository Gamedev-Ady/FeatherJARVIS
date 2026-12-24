import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

MEMORY_DIR = Path.home() / ".local" / "share" / "jarvis"
MEMORY_FILE = MEMORY_DIR / "memory.json"

STOP_WORDS = {
    "about", "after", "again", "also", "and", "are", "been", "before",
    "being", "could", "does", "from", "have", "into", "just", "like",
    "more", "most", "much", "only", "please", "that", "them", "then",
    "there", "these", "they", "this", "those", "what", "when", "where",
    "which", "while", "with", "would", "your",
}


def _load():
    try:
        with MEMORY_FILE.open(encoding="utf-8") as file:
            data = json.load(file)
        return data if isinstance(data, list) else []
    except FileNotFoundError:
        return []
    except (OSError, json.JSONDecodeError):
        return None


def _save(memories):
    MEMORY_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(MEMORY_DIR, 0o700)

    fd, temporary = tempfile.mkstemp(
        prefix="memory-", suffix=".tmp", dir=MEMORY_DIR
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(memories, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())

        os.chmod(temporary, 0o600)
        os.replace(temporary, MEMORY_FILE)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _clean(text):
    return re.sub(r"\s+", " ", text).strip().strip(" .,!?")


def handle_memory_command(text):
    command = _clean(text)
    lowered = command.lower()

    if re.fullmatch(
        r"(?:what do you remember|what do you remember about me|"
        r"list memories|show memories|my memories|read my memories)",
        lowered,
    ):
        memories = _load()
        if memories is None:
            return "I couldn't read the memory file. I haven't changed anything."
        if not memories:
            return (
                "I don't have any saved memories yet. "
                "You can say, 'Remember that ...' to save one."
            )

        lines = [
            f"{index}. {item['text']}"
            for index, item in enumerate(memories, 1)
        ]
        return "Here are your saved memories:\n" + "\n".join(lines)

    match = re.match(
        r"^(?:remember that|remember|save to memory)\s+(.+)$",
        command,
        re.IGNORECASE,
    )
    if match:
        fact = _clean(match.group(1))

        if re.search(
            r"\b(password|passphrase|api[ _-]?key|secret key|"
            r"private key|recovery code)\b",
            fact,
            re.IGNORECASE,
        ):
            return "I can't save passwords, API keys, or other access secrets."

        memories = _load()
        if memories is None:
            return "I couldn't read the memory file, so I didn't save anything."

        if any(
            item.get("text", "").casefold() == fact.casefold()
            for item in memories
        ):
            return "I already have that saved."

        memories.append({
            "id": uuid4().hex[:8],
            "text": fact,
            "created_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            ),
        })

        try:
            _save(memories)
        except OSError:
            return "I couldn't save that memory. No change was made."

        return f"I'll remember: {fact}"

    match = re.match(
        r"^(?:forget|remove from memory|delete memory)\s*(.*)$",
        command,
        re.IGNORECASE,
    )
    if match:
        target = _clean(match.group(1))

        if not target or target.lower() in {
            "that", "it", "this", "everything", "all"
        }:
            return (
                "Tell me the specific saved memory you want me to forget. "
                "I won't clear everything from an ambiguous request."
            )

        memories = _load()
        if memories is None:
            return "I couldn't read the memory file. I haven't changed anything."

        target_words = set(re.findall(r"[a-z0-9]+", target.lower()))
        matches = [
            item for item in memories
            if target.lower() in item.get("text", "").lower()
        ]

        if not matches:
            matches = [
                item for item in memories
                if target_words and target_words.issubset(
                    set(re.findall(r"[a-z0-9]+", item.get("text", "").lower()))
                )
            ]

        if not matches:
            return "I couldn't find a saved memory matching that description."
        if len(matches) > 1:
            return "That matches more than one memory. Please be more specific."

        removed = matches[0]
        memories.remove(removed)

        try:
            _save(memories)
        except OSError:
            return "I couldn't update the memory file. Nothing was removed."

        return f"I've removed this saved memory: {removed['text']}"

    return None


def get_relevant_memories(query, limit=3):
    memories = _load()
    if not memories:
        return []

    words = {
        word for word in re.findall(r"[a-z0-9]+", query.lower())
        if len(word) > 2 and word not in STOP_WORDS
    }
    if not words:
        return []

    ranked = []
    for item in memories:
        fact = item.get("text", "")
        fact_words = {
            word for word in re.findall(r"[a-z0-9]+", fact.lower())
            if len(word) > 2 and word not in STOP_WORDS
        }
        overlap = words & fact_words

        if overlap:
            ranked.append((
                len(overlap),
                item.get("created_at", ""),
                fact,
            ))

    ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [item[2] for item in ranked[:limit]]
