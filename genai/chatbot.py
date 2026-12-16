"""
GenAI layer: Gemini + LangChain + RAG (Retrieval-Augmented Generation).

HOW THE CHATBOT WORKS (explain this in the viva)
    1. KNOWLEDGE BASE  - hygiene / water-safety guidelines, split into small chunks
                         (one guideline = one chunk).
    2. EMBEDDINGS      - every chunk is converted to a vector by Gemini's embedding model
                         (gemini-embedding-001, which understands Hindi + English).
    3. VECTOR STORE    - the vectors are kept in a LangChain vector store.
    4. RETRIEVAL       - for each question, the 4 most similar chunks are fetched.
    5. GENERATION      - only those chunks are given to Gemini (gemini-2.5-flash) as context,
                         so the answer comes from the trusted knowledge base, not from memory.
    The whole flow is a LangChain chain:  prompt | Gemini | output parser.

    FREE-TIER SAFETY NET (so the chatbot does not break on rate limits)
      - Document embeddings are made once and kept in memory; query embeddings are cached.
      - A short retry is made when Google answers "busy" or "rate limit".
      - If retrieval (embedding) still fails, the full knowledge base is sent to Gemini instead
        of failing (the knowledge base is small, so this works well).
      - Answers to first-time questions are remembered, so a repeated question (for example the
        suggestion buttons) costs no API call.

Two features:
    hygiene_chatbot()  -> the RAG question-answering above (used by the floating chat widget)
    extract_report()   -> turns a free-text Hindi/Hinglish message into structured JSON
                          for the /health-report API

SETUP
    1. pip install -r requirements.txt
    2. Free API key: https://aistudio.google.com/app/apikey
    3. Create a file named ".env" in the PROJECT ROOT (next to the backend/ folder):
           GOOGLE_API_KEY=your-key-here
    4. Restart the backend after editing .env.

ADD YOUR OWN DOCUMENTS (optional)
    Put .txt or .md files in  genai/knowledge/  . Separate each paragraph with a blank line;
    every paragraph becomes one chunk. They are indexed together with the built-in guidelines.
"""

import os
import re
import json
import time
import threading

# Load the .env file from the project root (the folder above genai/)
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))
    load_dotenv()
except ImportError:
    pass

CHAT_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash")
EMBED_MODEL = os.environ.get("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
TOP_K = 4                                                       # chunks retrieved per question
RETRY_WAIT = 2.0                                                # seconds to wait before one retry
_REPLY_CACHE_MAX = 100
_reply_cache = {}                                               # (question, language) -> reply
KNOWLEDGE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "knowledge")


class ChatbotError(Exception):
    """An error whose message is safe to show to the user."""


class ChatbotNotConfigured(ChatbotError):
    """API key or packages are missing."""


# ----------------------------------------------------------------------------------
# KNOWLEDGE BASE (built-in). Please double-check against MoHFW / WHO guidance and extend.
# ----------------------------------------------------------------------------------
DEFAULT_KNOWLEDGE = """
WATER SAFETY
1. Boil drinking water at a rolling boil for at least 1 minute (3 minutes at high altitude), then let it cool in a clean, covered container. Do this especially after rain or floods.
2. If boiling is not possible, chlorine tablets can be used to make water safe. Follow the instructions on the pack.
3. Store drinking water in a clean, covered container. Do not dip hands or cups into it; use a clean ladle or a container with a tap.
4. If water looks cloudy, has a bad smell or colour, do not drink it. Report it to the ASHA worker or health centre.
5. Keep toilets and latrines away from drinking-water sources such as wells and handpumps. Do not defecate in the open.

HYGIENE
6. Wash hands with soap and water before eating, before cooking or feeding a child, and after using the toilet or cleaning a child.
7. Keep food covered and eat freshly cooked food. Wash fruits and vegetables with safe water.

DIARRHOEA (loose watery stools)
8. The main danger of diarrhoea is losing too much water from the body (dehydration).
9. Give ORS (oral rehydration solution) after every loose stool, in small frequent sips. Mix ORS in clean (boiled and cooled) water exactly as printed on the packet; most packets are mixed in 1 litre.
10. Keep feeding children during diarrhoea, and continue breastfeeding. Zinc tablets for children should be given as advised by a health worker or doctor.
11. Go to the nearest health centre or call the ASHA worker immediately if there is blood in the stool, high fever, repeated vomiting, the person cannot drink, is very sleepy or weak, has sunken eyes, passes very little urine, or the diarrhoea is not getting better.

DISEASES SPREAD BY CONTAMINATED WATER
12. Cholera: sudden, severe watery diarrhoea and vomiting with fast dehydration. It needs ORS and urgent medical care.
13. Typhoid: fever that lasts many days, weakness and stomach pain. A medical test is needed.
14. Jaundice (yellow eyes or skin, dark urine, tiredness, vomiting) can be caused by contaminated water. Go to the health centre.
"""


# ----------------------------------------------------------------------------------
# Model factories (LangChain + Gemini). Imported lazily so the backend still starts
# even if the packages or the key are missing; the chat then shows a clear message.
# ----------------------------------------------------------------------------------
def _api_key():
    key = os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")
    if not key:
        raise ChatbotNotConfigured(
            "Chatbot is not set up yet: add GOOGLE_API_KEY to the .env file in the project "
            "root (free key: aistudio.google.com/app/apikey), then restart the backend."
        )
    return key


def _get_llm():
    key = _api_key()
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
    except ImportError:
        raise ChatbotNotConfigured("LangChain packages are not installed. Run: pip install -r requirements.txt")
    return ChatGoogleGenerativeAI(model=CHAT_MODEL, google_api_key=key, temperature=0.2)


def _get_embeddings():
    key = _api_key()
    try:
        from langchain_google_genai import GoogleGenerativeAIEmbeddings
    except ImportError:
        raise ChatbotNotConfigured("LangChain packages are not installed. Run: pip install -r requirements.txt")
    return GoogleGenerativeAIEmbeddings(model=EMBED_MODEL, google_api_key=key)


# ----------------------------------------------------------------------------------
# Steps 1-3: build the knowledge base, embed it and store the vectors (done once)
# ----------------------------------------------------------------------------------
def _load_documents():
    """Split the knowledge into chunks (one guideline / paragraph = one chunk)."""
    from langchain_core.documents import Document
    docs, topic = [], ""
    for line in DEFAULT_KNOWLEDGE.splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r"^\d+\.\s+(.*)", line)
        if m:                                           # a numbered guideline = one chunk
            docs.append(Document(page_content=f"{topic}: {m.group(1)}",
                                 metadata={"source": "built-in guidelines", "topic": topic}))
        else:                                           # a heading such as WATER SAFETY
            topic = line.title()

    if os.path.isdir(KNOWLEDGE_DIR):                    # optional extra documents
        for name in sorted(os.listdir(KNOWLEDGE_DIR)):
            if name.lower().endswith((".txt", ".md")):
                with open(os.path.join(KNOWLEDGE_DIR, name), encoding="utf-8") as f:
                    for para in re.split(r"\n\s*\n", f.read()):
                        if para.strip():
                            docs.append(Document(page_content=para.strip(), metadata={"source": name}))
    return docs


def _retry(fn):
    """Call fn(); if Google says 'rate limit' or 'busy', wait a moment and try once more."""
    try:
        return fn()
    except Exception as e:
        if _kind(e) in ("quota", "busy"):
            time.sleep(RETRY_WAIT)
            return fn()
        raise


def _cached(inner):
    """Wrap the Gemini embeddings: retry on rate limits and remember query vectors in memory."""
    from langchain_core.embeddings import Embeddings

    class CachedEmbeddings(Embeddings):
        def __init__(self):
            self.queries = {}

        def embed_documents(self, texts):
            return _retry(lambda: inner.embed_documents(texts))

        def embed_query(self, text):
            if text not in self.queries:
                self.queries[text] = _retry(lambda: inner.embed_query(text))
            return self.queries[text]

    return CachedEmbeddings()


_store = None
_store_lock = threading.Lock()


def _get_store():
    global _store
    with _store_lock:
        if _store is None:
            from langchain_core.vectorstores import InMemoryVectorStore
            store = InMemoryVectorStore(_cached(_get_embeddings()))
            store.add_documents(_load_documents())      # embeds every chunk (one batched call)
            _store = store                              # only kept if it succeeded
        return _store


# ----------------------------------------------------------------------------------
# Friendly error messages
# ----------------------------------------------------------------------------------
_KINDS = [
    ("key", ("api key not valid", "api_key_invalid", "invalid api key", "permission_denied", "unauthenticated")),
    ("quota", ("429", "resource_exhausted", "quota", "rate limit")),
    ("model", ("404", "not_found", "is not found", "not supported for")),
    ("busy", ("503", "unavailable", "overloaded")),
    ("conn", ("connection", "timed out", "timeout", "name resolution", "unreachable")),
]


def _kind(e):
    low = str(e).lower()
    for kind, tokens in _KINDS:
        if any(t in low for t in tokens):
            return kind
    return None


def _explain(e):
    kind = _kind(e)
    if kind == "key":
        return ChatbotError("Google rejected the API key. Check GOOGLE_API_KEY in the .env file.")
    if kind == "quota":
        return ChatbotError("Gemini free-tier limit reached. Wait a minute and try again.")
    if kind == "model":
        return ChatbotError(f"The model '{CHAT_MODEL}' is not available. Set GEMINI_MODEL in .env "
                            "to another Gemini model (for example gemini-2.5-flash-lite).")
    if kind == "busy":
        return ChatbotError("Gemini is busy right now. Please try again in a moment.")
    if kind == "conn":
        return ChatbotError("Could not reach Google. Check your internet connection.")
    return None


# ----------------------------------------------------------------------------------
# Steps 4-5: retrieve + generate (the LangChain chain)
# ----------------------------------------------------------------------------------
SYSTEM_TEMPLATE = """You are a friendly community health assistant for villages in India.
Answer using ONLY the CONTEXT below, which was retrieved from a trusted health knowledge base.
If the context does not contain the answer, say briefly that you are not sure about this topic,
mention that you can help with safe drinking water, hygiene, diarrhoea, cholera, typhoid and jaundice,
and tell the person to contact their local ASHA worker or the nearest health centre.
Do not use outside knowledge.
You are not a doctor: do not diagnose, and do not give medicine names or doses (ORS and zinc as
described in the context are fine). If someone describes a serious or worsening condition, tell
them to go to the nearest health centre or call the ASHA worker immediately.
{language_rule}
Use simple words and short sentences. Plain text only (no markdown, no bullet symbols, no bold).
Keep the answer under 120 words.

CONTEXT:
{context}"""


def _language_rule(language):
    if not language or language.lower() == "auto":
        return ("Reply in the same language and script as the user's latest message "
                "(Hindi in Devanagari, Hinglish in Roman letters, or English).")
    return f"Reply in {language}."


def hygiene_chatbot(user_question: str, language: str = "Auto", history=None) -> str:
    """RAG: retrieve the most relevant guidelines, then let Gemini answer from them."""
    history = (history or [])[-6:]

    # A repeated first-time question (e.g. a suggestion button) is answered from memory.
    cache_key = None
    if not history:
        cache_key = (user_question.strip().lower(), (language or "Auto").lower())
        if cache_key in _reply_cache:
            return _reply_cache[cache_key]

    try:
        from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
        from langchain_core.output_parsers import StrOutputParser
        from langchain_core.messages import HumanMessage, AIMessage

        # Retrieval query: for a short follow-up ("and for children?") also use the previous
        # question, so the right chunks are still found.
        previous = [t["content"] for t in history if t["role"] == "user"]
        query = f"{previous[-1]} {user_question}" if previous else user_question
        try:
            docs = _get_store().similarity_search(query, k=TOP_K)
        except ChatbotError:
            raise
        except Exception as e:
            if _kind(e) in ("quota", "busy", "model", "conn"):
                # The embedding service is unavailable (e.g. free-tier limit). The knowledge base
                # is small, so give all of it to Gemini instead of failing.
                print(f"Retrieval unavailable ({_kind(e)}): using the full knowledge base instead")
                docs = _load_documents()[:40]
            else:
                raise
        context = "\n".join(f"- {d.page_content}" for d in docs)

        prompt = ChatPromptTemplate.from_messages([
            ("system", SYSTEM_TEMPLATE),
            MessagesPlaceholder("history"),
            ("human", "{question}"),
        ])
        chain = prompt | _get_llm() | StrOutputParser()
        past = [HumanMessage(t["content"]) if t["role"] == "user" else AIMessage(t["content"])
                for t in history]
        reply = _retry(lambda: chain.invoke({
            "context": context,
            "language_rule": _language_rule(language),
            "history": past,
            "question": user_question,
        })).strip()
    except ChatbotError:
        raise
    except Exception as e:
        raise (_explain(e) or e)

    if cache_key:
        if len(_reply_cache) >= _REPLY_CACHE_MAX:
            _reply_cache.pop(next(iter(_reply_cache)))
        _reply_cache[cache_key] = reply
    return reply


def extract_report(raw_text: str) -> dict:
    """
    Convert a free-text message (voice-to-text or SMS, any language) into structured JSON
    for the /health-report API.
    Example: "Mere gaon Rampur mein 5 logo ko dast aur ulti ho rahi hai"
    """
    system_prompt = """Extract structured health report data from the user's message.
Respond with ONLY a JSON object (no markdown, no explanation) in exactly this format:
{"village_name": "<string or null>", "symptom": "<diarrhoea|vomiting|fever|jaundice|other>", "num_cases": <integer or null>}
If information is missing, use null for that field."""
    try:
        from langchain_core.messages import SystemMessage, HumanMessage
        from langchain_core.output_parsers import StrOutputParser
        chain = _get_llm() | StrOutputParser()
        text = _retry(lambda: chain.invoke([SystemMessage(system_prompt), HumanMessage(raw_text)])).strip()
    except ChatbotError:
        raise
    except Exception as e:
        raise (_explain(e) or e)
    text = text.replace("```json", "").replace("```", "").strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"error": "Could not parse", "raw_response": text}


if __name__ == "__main__":
    # Quick test from the project root:  python genai/chatbot.py
    try:
        print(extract_report("Mere gaon Rampur mein 5 logo ko dast aur ulti ho rahi hai"))
        print(hygiene_chatbot("Paani saaf kaise karein?"))
    except ChatbotError as e:
        print("ERROR:", e)
