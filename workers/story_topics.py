import logging
import re
from dataclasses import dataclass
from datetime import date
from textwrap import wrap

from celery.exceptions import SoftTimeLimitExceeded

logger = logging.getLogger(__name__)
WIKIPEDIA = "https://es.wikipedia.org/"
TOPICS = (
    "historia de la imprenta",
    "intitle:Goliat relato bíblico",
    "migración de la mariposa monarca",
    "exploración de la Antártida",
    "origen del cero matemáticas",
    "historia del telescopio",
    "fábula la liebre y la tortuga",
    "corales arrecifes",
    "tradición historia del chocolate",
)
ORIGINALS = (
    ("Una luz en la tormenta",
     "Nora encendía el faro todas las noches. Una tarde, una tormenta apagó la lámpara justo cuando un barco se acercaba.",
     "Entonces llevó al techo un espejo y lo inclinó hacia la luz de su cocina.",
     "Desde el barco vieron un pequeño destello repetirse. Siguieron aquella señal hasta encontrar un lugar seguro.",
     "Al amanecer, Nora entendió que una ayuda pequeña puede llegar muy lejos."),
    ("David frente a Goliat",
     "Según el relato bíblico, Goliat desafiaba al pueblo de Israel. David era un joven pastor y se ofreció a enfrentarlo.",
     "David dejó de lado la armadura que le ofrecieron. Llevó su honda y escogió piedras lisas.",
     "Cuando Goliat se acercó, David lanzó una piedra. El gigante cayó y terminó el desafío.",
     "La historia se recuerda por el contraste entre la fuerza del gigante y la destreza de David."),
    ("La semilla viajera",
     "Una semilla cayó al río y flotó durante días. Desde la orilla, parecía que solo se alejaba de su árbol.",
     "Una mañana quedó atrapada entre unas piedras húmedas. Allí encontró tierra, luz y espacio para crecer.",
     "Con el tiempo brotó junto a un sendero. Años después, alguien se sentó bajo su sombra.",
     "Aquel viaje que parecía una pérdida le había dado un lugar nuevo donde echar raíces."),
)


@dataclass(frozen=True)
class Story:
    title: str
    lines: tuple[str, ...]
    source: str | None = None


def caption_blocks(text):
    # Each caption appears with its own synthesized audio. Break long sentences
    # into readable pieces while preserving all words in the selected extract.
    compact = re.sub(r"\s+", " ", text).strip()
    return tuple(wrap(compact, width=96, break_long_words=False, break_on_hyphens=False))


def wikipedia_story(query, recent_titles):
    import httpx

    params = {
        "action": "query", "generator": "search", "gsrsearch": query, "gsrnamespace": 0,
        "gsrlimit": 5, "prop": "extracts", "exintro": 1, "explaintext": 1, "exsentences": 5,
        "format": "json", "formatversion": 2, "redirects": 1,
    }
    agent = {"User-Agent": "ClipFlowAI/0.3 (https://github.com/Anthony-cabral/clipflow-ai)"}
    response = httpx.get(WIKIPEDIA + "w/api.php", params=params, headers=agent, timeout=8)
    response.raise_for_status()
    pages = response.json().get("query", {}).get("pages", [])
    for page in sorted(pages, key=lambda entry: entry.get("index", 999)):
        title = page.get("title", "")
        page_id = page.get("pageid")
        if (not isinstance(page_id, int) or not 2 <= len(title) <= 80 or title in recent_titles
                or title.startswith(("Anexo:", "Lista de ", "Categoría:")) or "(desambiguación)" in title):
            continue
        extract = re.sub(r"\[[^\]]{0,45}\]", "", page.get("extract", "").replace("\u200b", ""))
        # Wikipedia leads often include pronunciations and alternate names.
        # Removing these asides makes the Spanish narration easier to follow.
        while (simplified := re.sub(r"\([^()]*\)", "", extract)) != extract:
            extract = simplified
        extract = re.sub(r"\s+([.,;:!?])", r"\1", extract)
        sentences = re.split(r"(?<=[.!?])\s+", extract.strip())
        script = []
        word_count = 0
        for sentence in sentences:
            words = len(sentence.split())
            if not 4 <= words <= 60:
                continue
            if word_count + words > 92:
                break
            script.append(sentence)
            word_count += words
        if word_count >= 36:
            subject = re.sub(r"\s+\([^()]*\)$", "", title)
            lines = (f"Hoy te cuento sobre {subject}.", *caption_blocks(" ".join(script)))
            return Story(title, lines, WIKIPEDIA + f"?curid={page_id}")
    return None


def choose_story(day, recent_titles):
    ordinal = date.fromisoformat(day).toordinal()
    query = TOPICS[ordinal % len(TOPICS)]
    try:
        story = wikipedia_story(query, recent_titles)
        if story:
            return story
    except SoftTimeLimitExceeded:
        raise
    except Exception:
        logger.warning("Wikipedia topic lookup unavailable.", exc_info=True)

    start = ordinal % len(ORIGINALS)
    ordered = ORIGINALS[start:] + ORIGINALS[:start]
    title, *paragraphs = next((entry for entry in ordered if entry[0] not in recent_titles), ordered[0])
    lines = [title + "."]
    for paragraph in paragraphs:
        lines.extend(caption_blocks(paragraph))
    return Story(title, tuple(lines))
