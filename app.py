import json
import os
import random
import hashlib
from datetime import datetime, date
from zoneinfo import ZoneInfo
from typing import List, Dict, Any
import html

import streamlit as st
import streamlit.components.v1 as components

# -----------------------------
# Config
# -----------------------------
APP_TITLE = "Semantic Sequence"
JSON_PATH = "semantic_sequence_sets.json"
TZ = "America/New_York"
DAILY_VERSION = "v4a"        # bump when changing logic/appearance
START_DATE = date(2025, 1, 1)

# UI
st.set_page_config(page_title=APP_TITLE, page_icon="🎯", layout="centered")
st.markdown("""
<style>
  .block-container { max-width: 780px; padding-top: 1rem; padding-bottom: 3rem; }

  /* Mobile-friendly buttons */
  .stButton > button {
    width: 100%;
    padding: 0.85rem 1rem;
    border-radius: 10px;
    font-size: 1.05rem;
  }

  .target-chip {
    display: inline-block; padding: .55rem .9rem; margin: .25rem 0 .35rem 0;
    border-radius: 999px; background: #e8f7ee; border: 1px solid #b8e6c8;
    font-weight: 800; color: #0b5137;
  }
  .word-chip {
    display: inline-block; padding: .40rem .75rem; margin: .15rem 0;
    border-radius: 999px; background: #fff; border: 1px solid #cfd6e1;
    font-weight: 600; color: #111;
  }

  /* Prominent "Next word" banner */
  .next-chip {
    display: block;
    width: 100%;
    padding: .9rem 1rem;
    margin: .25rem 0 .5rem 0;
    border-radius: 14px;
    background: #fff7e6;
    border: 1px solid #f5c46b;
    color: #1a1a1a;
    box-shadow: 0 1px 0 rgba(0,0,0,0.03) inset;
  }
  .next-chip .label {
    font-size: .9rem; color: #7a5a00; font-weight: 700; letter-spacing: .02em; text-transform: uppercase;
    display: inline-block; margin-right: .5rem;
  }
  .next-chip .next-word {
    font-size: 1.25rem; font-weight: 800; color: #1a1a1a;
  }

  .spacer-8 { height: 8px; }
  .spacer-12 { height: 12px; }
  .spacer-16 { height: 16px; }

  .panel {
    padding: .75rem .9rem; border: 1px solid #e3e6eb; border-radius: 8px;
    background: #f6f8fa; color: #111;  /* high contrast for mobile */
    margin-top: .5rem;
  }
</style>
""", unsafe_allow_html=True)

# -----------------------------
# Data loading
# -----------------------------
@st.cache_data(show_spinner=True)
def load_daily_sets(path: str):
    if not os.path.exists(path):
        raise FileNotFoundError(f"JSON file not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list) or not data:
        raise ValueError("JSON must be a non-empty list of daily sets.")
    req = {"seed", "choices", "similarities"}
    for i, item in enumerate(data[:3]):
        if not req.issubset(item.keys()):
            raise ValueError(f"Daily set missing keys in record {i}: required {req}")
    return data

def file_fingerprint(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()[:16]

@st.cache_data(show_spinner=False)
def build_permutation(n: int, seed_str: str) -> List[int]:
    rng = random.Random(seed_str)
    idxs = list(range(n))
    rng.shuffle(idxs)
    return idxs

try:
    DAILY_SETS = load_daily_sets(JSON_PATH)
except Exception as e:
    st.error(f"Error loading daily sets: {e}")
    st.stop()

# -----------------------------
# Daily selection (no-repeat cycle)
# -----------------------------
today_et = datetime.now(ZoneInfo(TZ)).date()
fingerprint = file_fingerprint(JSON_PATH)
perm_seed = f"{DAILY_VERSION}:{fingerprint}:{len(DAILY_SETS)}"
PERM = build_permutation(len(DAILY_SETS), perm_seed)

def pick_daily_index_no_repeat(n: int) -> int:
    days_since = max(0, (today_et - START_DATE).days)
    return PERM[days_since % n]

daily_index = pick_daily_index_no_repeat(len(DAILY_SETS))
SET_TODAY = DAILY_SETS[daily_index]

TARGET = SET_TODAY["seed"]
CHOICES: List[str] = SET_TODAY["choices"]   # 10 choices
SIMS: Dict[str, float] = SET_TODAY.get("similarities", {})
EXPL: Dict[str, str] = SET_TODAY.get("explanations", {})
ANSWER_ORDER: List[int] = SET_TODAY.get("answer_order", [])

PLAYED_LOCK_KEY = f"semseq_played_et_{today_et.isoformat()}"

def reveal_order_for_choices(choices: List[str], idx: int) -> List[str]:
    rng = random.Random(f"{DAILY_VERSION}:reveal:{idx}")
    order = choices.copy()
    rng.shuffle(order)
    return order

# -----------------------------
# Similarity helpers
# -----------------------------
def sim_value(w: str) -> float:
    if w == TARGET:
        return 1.0
    return float(SIMS.get(w, 0.0))

# -----------------------------
# Ordering helpers (DESC: top = closest, bottom = farthest)
# -----------------------------
def correct_index_for_new_descending(placed: List[str], new_word: str) -> int:
    subset = placed + [new_word]
    subset_sorted = sorted(subset, key=sim_value, reverse=True)  # closest->farthest
    return subset_sorted.index(new_word)

# -----------------------------
# Vertical board (combined view)
# -----------------------------
def render_vertical_board(placed: List[str], next_word: str, revealed_words: List[str]) -> int:
    """
    Single vertical column:
      [TARGET chip at top]
      [Drop slot 1: below target]
      [Chip for placed[1]]
      [Drop slot 2]
      ...
      [Chip for last placed]
      [Drop slot N: bottom/farthest]
    Returns clicked slot index (1..len(placed)) or -1 if none.
    """
    clicked = -1
    n = len(placed)

    st.markdown("Your sequence (top is closest, bottom is farthest). The 🎯 target is anchored at the top.", unsafe_allow_html=True)
    st.markdown('<div class="spacer-8"></div>', unsafe_allow_html=True)

    for i in range(n):
        w = placed[i]
        s = sim_value(w)
        if w == TARGET:
            st.markdown(f'<div class="target-chip">🎯 {html.escape(w)} ({s:.3f})</div>', unsafe_allow_html=True)
            if n >= 1:
                label = f'⬇️ Drop “{next_word}” below 🎯 target'
                if st.button(label, key="slot_1", use_container_width=True):
                    clicked = 1
        else:
            if w in revealed_words:
                st.markdown(f'<div class="word-chip">{html.escape(w)} ({s:.3f})</div>', unsafe_allow_html=True)
            else:
                st.markdown(f'<div class="word-chip">{html.escape(w)}</div>', unsafe_allow_html=True)

            slot_idx = i + 1
            if slot_idx < n:
                label = f'⬇️ Drop between {placed[i]} · {placed[i + 1]}'
            else:
                label = f'⬇️ Drop here (farthest / bottom)'
            if st.button(label, key=f"slot_{slot_idx}", use_container_width=True):
                clicked = slot_idx

    return clicked

def share_emojis_from_sequence(words_in_order: List[str], first_try_ok: Dict[str, bool]) -> List[str]:
    """
    Build emoji list ordered left->right as farthest ... closest, excluding the target.
    Since our vertical list is top->bottom = closest->farthest, iterate bottom->top.
    """
    emojis: List[str] = []
    for w in reversed(words_in_order):
        if w == TARGET:
            continue
        emojis.append("🟩" if first_try_ok.get(w, False) else "🟥")
    return emojis

def build_share_text(score: int, emojis: List[str], target: str, total: int) -> str:
    lines = [
        f"{APP_TITLE} — {today_et.isoformat()}",
        f"Target: {target}",
        "".join(emojis) + "🎯",
        f"Score: {score}/{total}",
    ]
    return "\n".join(lines)

# -----------------------------
# Session state init
# -----------------------------
DAILY_KEY = f"semantic-sequence-{today_et.isoformat()}-{DAILY_VERSION}"

if "semseq_state_key" not in st.session_state:
    st.session_state["semseq_state_key"] = DAILY_KEY

if st.session_state["semseq_state_key"] != DAILY_KEY:
    for k in [
        "placed", "reveal_order", "step", "first_try_ok",
        "finished", "just_finished", "revealed_words",
        "last_feedback", "last_feedback_type",
        "final_emojis", "final_score", "share_text"
    ]:
        st.session_state.pop(k, None)
    st.session_state["semseq_state_key"] = DAILY_KEY

# placed starts with TARGET anchored at top (closest)
if "placed" not in st.session_state:
    st.session_state["placed"] = [TARGET]
if "reveal_order" not in st.session_state:
    st.session_state["reveal_order"] = reveal_order_for_choices(CHOICES, daily_index)
if "step" not in st.session_state:
    st.session_state["step"] = 0
if "first_try_ok" not in st.session_state:
    st.session_state["first_try_ok"] = {}   # word -> bool
if "finished" not in st.session_state:
    st.session_state["finished"] = False
if "just_finished" not in st.session_state:
    st.session_state["just_finished"] = False
if "revealed_words" not in st.session_state:
    st.session_state["revealed_words"] = []
if "last_feedback" not in st.session_state:
    st.session_state["last_feedback"] = ""
if "last_feedback_type" not in st.session_state:
    st.session_state["last_feedback_type"] = ""  # "correct" | "incorrect"
if "final_emojis" not in st.session_state:
    st.session_state["final_emojis"] = []
if "final_score" not in st.session_state:
    st.session_state["final_score"] = 0
if "share_text" not in st.session_state:
    st.session_state["share_text"] = ""

# -----------------------------
# Header
# -----------------------------
st.title(APP_TITLE)
st.caption("Insert each word so the vertical sequence goes from closest (top) to farthest (bottom).")
st.write(f"Daily date: {today_et.isoformat()}")
st.markdown(f'<div class="target-chip">🎯 {html.escape(TARGET)}</div>', unsafe_allow_html=True)

with st.expander("How to play"):
    st.markdown(
        "- You will be shown 10 words one by one.\n"
        "- Your job is to rank the words by semantic similarity to the 🎯 target word.\n"
        "- Place each new word by tapping the slot where it belongs.\n"
        "- The sequence is vertical: top = closest, bottom = farthest. The 🎯 target is anchored at the top.\n"
        "- You earn 1 point for each correct first placement (max 10).\n"
        "- If a placement is wrong, your tile moves to the correct spot.\n"
        "- Similarity values and explanations appear immediately after each placement."
    )

# -----------------------------
# Already played banner logic (only on reload)
# -----------------------------
already_played = st.session_state.get(PLAYED_LOCK_KEY, False)
just_finished = st.session_state.get("just_finished", False)
if already_played and not just_finished and not st.session_state.get("finished", False):
    st.info("You’ve already played today. Come back tomorrow!")
    st.stop()

# -----------------------------
# Finished view (admire in-session)
# -----------------------------
if st.session_state.get("finished", False):
    score = st.session_state.get("final_score", 0)
    emojis = st.session_state.get("final_emojis", [])
    share_txt = st.session_state.get("share_text", "")

    # Show last feedback ABOVE the score/emojis
    if st.session_state.get("last_feedback"):
        if st.session_state.get("last_feedback_type") == "correct":
            st.success(st.session_state["last_feedback"])
        else:
            st.error(st.session_state["last_feedback"])

    st.subheader("Final sequence")
    for w in st.session_state["placed"]:
        s = sim_value(w)
        if w == TARGET:
            st.markdown(f'<div class="target-chip">🎯 {html.escape(w)} ({s:.3f})</div>', unsafe_allow_html=True)
        else:
            st.markdown(f'<div class="word-chip">{html.escape(w)} ({s:.3f})</div>', unsafe_allow_html=True)

    st.markdown('<div class="spacer-12"></div>', unsafe_allow_html=True)
    st.subheader(f"Score: {score}/{len(CHOICES)}")
    st.write("".join(emojis) + "🎯")

    st.markdown("### Share your Score")
    escaped = html.escape(share_txt)
    components.html(
        f"""
        <div>
          <button id="copy_share" style="padding:0.9rem 1rem; border-radius:12px; border:1px solid #ccc; background:#fff; cursor:pointer; width:100%; margin-bottom:8px; font-size:1.05rem;">
            Copy score
          </button>
          <textarea id="payload" style="position:absolute; left:-9999px; top:-9999px;">{escaped}</textarea>
        </div>
        <script>
          async function copyText(idBtn, idTa, defaultLabel) {{
            const btn = document.getElementById(idBtn);
            try {{
              const text = document.getElementById(idTa).value;
              if (navigator.clipboard && navigator.clipboard.writeText) {{
                await navigator.clipboard.writeText(text);
              }} else {{
                const ta = document.getElementById(idTa);
                ta.style.position='fixed'; ta.style.left='-9999px';
                ta.select(); document.execCommand('copy');
                ta.style.position='absolute';
              }}
              btn.innerText = 'Copied!';
              setTimeout(() => btn.innerText = defaultLabel, 2000);
            }} catch (e) {{
              btn.innerText = 'Copy failed';
              setTimeout(() => btn.innerText = defaultLabel, 2000);
            }}
          }}
          document.getElementById('copy_share').addEventListener('click', () => copyText('copy_share','payload','Copy score'));
        </script>
        """,
        height=90,
    )

    st.markdown("### Explanations")
    for w in st.session_state["placed"]:
        if w == TARGET:
            continue
        st.markdown(
            f'<div class="panel"><b>{html.escape(w)}</b> — similarity {sim_value(w):.3f}<br/>{html.escape(EXPL.get(w, "No explanation available."))}</div>',
            unsafe_allow_html=True,
        )

    if just_finished:
        st.session_state["just_finished"] = False
    st.stop()

# -----------------------------
# Game in progress
# -----------------------------
placed = st.session_state["placed"]                 # includes TARGET at top
reveal_order = st.session_state["reveal_order"]
step = st.session_state["step"]
first_try_ok: Dict[str, bool] = st.session_state["first_try_ok"]
revealed_words = st.session_state["revealed_words"]

# Next word to place
if step >= len(CHOICES):
    # Safety finalization
    st.session_state["finished"] = True
    st.session_state["just_finished"] = True
    st.session_state[PLAYED_LOCK_KEY] = True
    final_order = placed[:]  # top->bottom = closest->farthest
    emojis = share_emojis_from_sequence(final_order, first_try_ok)
    score = sum(1 for w, ok in first_try_ok.items() if ok)
    st.session_state["final_emojis"] = emojis
    st.session_state["final_score"] = score
    st.session_state["share_text"] = build_share_text(score, emojis, TARGET, len(CHOICES))
    st.rerun()

next_word = reveal_order[step]

# Show per-guess feedback ABOVE the sequence
if st.session_state.get("last_feedback"):
    if st.session_state.get("last_feedback_type") == "correct":
        st.success(st.session_state["last_feedback"])
    else:
        st.error(st.session_state["last_feedback"])

# PROMINENT current word banner (NEW)
st.markdown(
    f'<div class="next-chip"><span class="label">Place this word:</span> '
    f'<span class="next-word">{html.escape(next_word)}</span></div>',
    unsafe_allow_html=True
)

st.subheader("Your sequence and next move")
clicked_index = render_vertical_board(placed, next_word, revealed_words)

# Handle placement action
if clicked_index >= 1:  # we don't present slot 0 (above target)
    correct_idx = correct_index_for_new_descending(placed, next_word)
    is_correct = (clicked_index == correct_idx)

    new_placed = placed.copy()
    new_placed.insert(correct_idx, next_word)

    st.session_state["placed"] = new_placed
    st.session_state["first_try_ok"][next_word] = is_correct
    st.session_state["revealed_words"] = revealed_words + [next_word]
    st.session_state["step"] = step + 1

    # Store feedback + type so it renders at the TOP on rerun
    if is_correct:
        st.session_state["last_feedback"] = f"✅ Correct! {next_word} placed at position {correct_idx + 1}."
        st.session_state["last_feedback_type"] = "correct"
    else:
        st.session_state["last_feedback"] = f"❌ Incorrect — {next_word} moved to the correct spot."
        st.session_state["last_feedback_type"] = "incorrect"

    # Finalize when all 10 placed
    if st.session_state["step"] >= len(CHOICES):
        final_order = new_placed[:]  # top->bottom = closest->farthest
        emojis = share_emojis_from_sequence(final_order, st.session_state["first_try_ok"])
        score = sum(1 for w, ok in st.session_state["first_try_ok"].items() if ok)
        st.session_state["final_emojis"] = emojis
        st.session_state["final_score"] = score
        st.session_state["share_text"] = build_share_text(score, emojis, TARGET, len(CHOICES))
        st.session_state["finished"] = True
        st.session_state["just_finished"] = True
        st.session_state[PLAYED_LOCK_KEY] = True

    st.rerun()

# Inline explanations for placed words so far (in current top->bottom order)
st.markdown("### Revealed so far")
for w in placed:
    if w == TARGET:
        continue
    if w in revealed_words:
        st.markdown(
            f'<div class="panel"><b>{html.escape(w)}</b> — similarity {sim_value(w):.3f}<br/>{html.escape(EXPL.get(w, "No explanation available."))}</div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(f'<div class="panel"><b>{html.escape(w)}</b> — (hidden until placed)</div>', unsafe_allow_html=True)