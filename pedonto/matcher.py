"""Deterministic concept matcher: free text (English or Vietnamese) -> PedOnto concepts with a status.

    from pedonto import Matcher
    result = Matcher.default().match("Bé sốt 39 độ, không co giật, thở 62 lần/phút")
    result.status("PO:fd_fever")            # "present"
    result.status("PO:ds_convulsions")      # "absent"
    result.measurements                     # {"temperature": 39.0, "respiratory_rate": 62.0}
    result.age_days                         # None (no age in the message)

What it does, in order:
 1. Splits the message into sentences and tokens (whole words only: "ho" never matches inside "hoi").
 2. Reads the label and every synonym of every finding, danger sign and medicine in the ontology.
    A sentence with Vietnamese tone marks is compared WITH them ("nôn" is vomiting, "non" is premature);
    a sentence without any tone marks is compared folded, because many parents type that way.
 3. Takes the longest phrases first, so "sốt cao" beats "sốt".
 4. Gives each mention a status from the words just before it: "không sốt" is absent, "not sure if
    fever" is unknown, a question ("bé có sốt không?") is unknown, anything else is present.
 5. Reads numbers (temperature, breathing rate, how many days...) with `pedonto.measure`.

Three states, as the rule engine needs them: present, absent, unknown. A concept that is not mentioned
at all is also unknown. When one message gives two statuses for a concept, the more worrying one wins:
present beats unknown beats absent. Every ambiguity inside this module resolves toward "present" (see
`lexicon.py`); the matcher helps the Intake agent and the rule engine, and never replaces Stage 0.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Iterable, Optional

from common.age_utils import extract_age_days_from_text
from common.text_normalize import fold, has_vietnamese_diacritics, nfc_lower
from ontology import load_ontology
from ontology.loader import Ontology

from . import lexicon, measure

PRESENT, ABSENT, UNKNOWN = "present", "absent", "unknown"
_SEVERITY = {PRESENT: 0, UNKNOWN: 1, ABSENT: 2}          # lower = more worrying
_TOKEN = re.compile(r"[^\W_]+(?:'[^\W_]+)?")
_CLAUSE_BREAK = re.compile(r"[,;:.!?()\[\]\n]|\s[-–—]\s")
_PARENS = re.compile(r"\(([^()]*)\)")
CONCEPT_TYPES = ("Finding", "DangerSign", "Medication")
ALL_FIELDS = ("label", "alt", "hidden")
PARENT_FIELDS = ("label", "alt")           # what Matcher.default() reads; never "hidden"

# measure -> concept whose presence lets its duration count
_DURATION_OF = {
    "fever_duration": "PO:fd_fever", "cough_duration": "PO:fd_cough", "diarrhoea_duration": "PO:fd_diarrhoea",
    "ear_discharge_duration": "PO:fd_ear_discharge", "jaundice_duration": "PO:fd_jaundice",
}


@dataclass(frozen=True)
class Mention:
    concept: str                   # "PO:fd_fever"
    status: str                    # present | absent | unknown
    text: str                      # the words matched (lower-cased, as typed)
    start: int                     # character offsets in the normalised message
    end: int
    lang: str                      # language of the synonym that matched: en | vi
    via: str                       # label | alt | hidden (hidden only with the tagger's fields)
    cue: Optional[str] = None      # the word that made it absent or unknown


@dataclass
class MatchResult:
    mentions: list[Mention] = field(default_factory=list)
    measurements: dict[str, float] = field(default_factory=dict)
    age_days: Optional[int] = None

    def statuses(self) -> dict[str, str]:
        """One status per concept (present beats unknown beats absent)."""
        out: dict[str, str] = {}
        for m in self.mentions:
            if m.concept not in out or _SEVERITY[m.status] < _SEVERITY[out[m.concept]]:
                out[m.concept] = m.status
        return out

    def status(self, concept: str) -> str:
        return self.statuses().get(concept, UNKNOWN)

    def concepts(self, status: str) -> set[str]:
        return {c for c, s in self.statuses().items() if s == status}

    @property
    def present(self) -> set[str]:
        return self.concepts(PRESENT)

    @property
    def absent(self) -> set[str]:
        return self.concepts(ABSENT)

    @property
    def unknown(self) -> set[str]:
        return self.concepts(UNKNOWN)


# --------------------------------------------------------------------------------------------------
# phrase index

def _variants(token: str) -> list[str]:
    """The token and the English endings it may carry (coughs, coughing, coughed, vomited ...)."""
    out = [token]
    if token.isascii() and token.isalpha() and len(token) >= 4:
        if token.endswith("ies"):
            out.append(token[:-3] + "y")
        elif token.endswith("es") and token[-3] in "sxz" or token.endswith(("ches", "shes")):
            out.append(token[:-2])
        elif token.endswith("s") and not token.endswith(("ss", "us", "is")):
            out.append(token[:-1])
        for suffix in ("ing", "ed"):
            if token.endswith(suffix) and len(token) - len(suffix) >= 3:
                stem = token[: -len(suffix)]
                out += [stem, stem + "e"]
                if len(stem) > 3 and stem[-1] == stem[-2]:
                    out.append(stem[:-1])
    return out


class _Trie:
    """Token trie; one node per token, `payload` lists what a phrase ending there means."""

    def __init__(self) -> None:
        self.root: dict = {}

    def add(self, tokens: tuple[str, ...], payload) -> None:
        node = self.root
        for t in tokens:
            node = node.setdefault(t, {})
        node.setdefault(None, []).append(payload)

    def find_all(self, tokens: list[str], start: int, max_len: int = 14):
        """Every phrase starting at `start`: yields (length, payloads)."""
        stack = [(self.root, start)]
        while stack:
            node, i = stack.pop()
            if None in node and i > start:
                yield i - start, node[None]
            if i >= len(tokens) or i - start >= max_len:
                continue
            for v in _variants(tokens[i]):
                nxt = node.get(v)
                if nxt is not None:
                    stack.append((nxt, i + 1))


def _base(token: str) -> str:
    """Plural / past-tense ending removed from a phrase word, so "vomits everything" also matches
    "vomited everything" ("-ing" stays as written: "fitting" must not become "fit")."""
    if token.isascii() and token.isalpha():
        if len(token) >= 5 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
            return token[:-1]
        if len(token) >= 6 and token.endswith("ed"):
            return token[:-2]
    return token


def _tokens(text: str) -> list[re.Match]:
    return list(_TOKEN.finditer(text))


def _phrase_forms(phrase: str, concept_type: str) -> list[str]:
    """The phrase, the phrase without its brackets, and a short bracketed synonym ("(acetaminophen)")."""
    forms = [phrase]
    if "(" in phrase:
        forms.append(re.sub(r"\s+", " ", _PARENS.sub(" ", phrase)).strip())
        for inner in _PARENS.findall(phrase):
            inner = re.sub(r"^(e\.g\.|ví dụ|in|trong)\s+", "", inner.strip(), flags=re.I)
            if inner and not re.search(r"\d", inner) and (concept_type == "Medication" or len(inner.split()) >= 2) \
                    and len(inner.split()) <= 3:
                forms.append(inner)
    return [f for f in forms if f]


class _Cues:
    """Cue phrases of one kind (negation, uncertainty ...) in a plain and a folded trie."""

    def __init__(self, groups: dict[str, list[str]]) -> None:
        self.exact, self.folded = _Trie(), _Trie()
        for lang, phrases in groups.items():
            for p in phrases:
                toks = tuple(m.group() for m in _tokens(nfc_lower(p)))
                self.exact.add(toks, p)
                self.folded.add(tuple(m.group() for m in _tokens(fold(p))), p)

    def occurrences(self, tokens: list[str], plain: bool) -> list[tuple[int, int, str]]:
        """(first token, last token + 1, cue text) for the longest cue at each position."""
        trie = self.folded if plain else self.exact
        out, i = [], 0
        while i < len(tokens):
            best = max(trie.find_all(tokens, i), key=lambda r: r[0], default=None)
            if best:
                out.append((i, i + best[0], best[1][0]))
                i += best[0]
            else:
                i += 1
        return out


# --------------------------------------------------------------------------------------------------

class Matcher:
    NEGATION_WINDOW = 6           # words between a cue and the mention it reaches
    UNCERTAIN_WINDOW = 4

    def __init__(self, onto: Ontology, fields: tuple[str, ...] = PARENT_FIELDS) -> None:
        """`fields` says which names of a concept are matched. The default, label and alt, is
        how parents talk. The knowledge-base tagger adds "hidden" (skos:hiddenLabel), the words
        of guidelines ("lethargy", "hypoxaemia"); triage never sees those (T2.4a)."""
        unknown = set(fields) - set(ALL_FIELDS)
        if unknown or "label" not in fields:
            raise ValueError(f"fields must include 'label' and come from {ALL_FIELDS}, got {fields}")
        self.onto = onto
        self.fields = tuple(fields)
        self.exact, self.folded = _Trie(), _Trie()
        self.n_phrases = 0
        for rec in onto.records.values():
            if rec.type not in CONCEPT_TYPES:
                continue
            for lang in ("en", "vi"):
                items = [("label", getattr(rec.label, lang))]
                if "alt" in fields:
                    items += [("alt", a) for a in getattr(rec.alt, lang)]
                if "hidden" in fields:
                    items += [("hidden", h) for h in getattr(rec.hidden, lang)]
                for via, phrase in items:
                    for form in _phrase_forms(phrase, rec.type):
                        payload = (rec.id, lang, via)
                        et = tuple(m.group() for m in _tokens(nfc_lower(form)))
                        ft = tuple(m.group() for m in _tokens(fold(form)))
                        if et:
                            self.exact.add(et, payload)
                            self.folded.add(ft, payload)
                            self.n_phrases += 1
                            for trie, toks in ((self.exact, et), (self.folded, ft)):
                                base = tuple(_base(t) for t in toks)
                                if base != toks:
                                    trie.add(base, payload)
        self.neg = _Cues(lexicon.NEGATION)
        self.not_neg = _Cues(lexicon.NOT_NEGATION)
        self.resolution = {fold(p) for ps in lexicon.RESOLUTION.values() for p in ps} | \
            {p for ps in lexicon.RESOLUTION.values() for p in ps}
        self.measure_words = {f"PO:{k}": (key, {fold(w) for w in ws}) for k, (key, ws) in lexicon.MEASURE_WORDS.items()}
        self.unc = _Cues(lexicon.UNCERTAIN)
        self.hedges = {fold(h) for h in lexicon.HEDGES} | {nfc_lower(h) for h in lexicon.HEDGES}
        self.brk = _Cues(lexicon.BREAKERS)
        self.join = _Cues(lexicon.JOINERS)
        self.persist = _Cues(lexicon.PERSISTENCE)
        self.neg_after = _Cues(lexicon.NEGATION_AFTER)
        self.q_start = _Cues(lexicon.QUESTION_START)
        self.q_end = _Cues(lexicon.QUESTION_END)

    @classmethod
    @lru_cache(maxsize=1)
    def default(cls) -> "Matcher":
        """The matcher for parents' messages: labels and synonyms only."""
        return cls(load_ontology())

    @classmethod
    @lru_cache(maxsize=1)
    def for_documents(cls) -> "Matcher":
        """The matcher for guideline text (knowledge-base tagging): also reads hidden labels."""
        return cls(load_ontology(), fields=ALL_FIELDS)

    # ---- public ----------------------------------------------------------------------------------

    def match(self, text: str) -> MatchResult:
        norm = nfc_lower(text or "")
        result = MatchResult()
        for seg_start, seg_end in _segments(norm):
            seg = norm[seg_start:seg_end]
            result.mentions += self._match_segment(seg, seg_start, plain=not has_vietnamese_diacritics(seg))
        result.mentions.sort(key=lambda m: (m.start, m.concept))
        result.age_days = extract_age_days_from_text(text or "")
        result.measurements = self._measurements(text or "", result)
        result.mentions = [m for m in result.mentions if not self._bare_measure_word(m, result.measurements)]
        return result

    def _bare_measure_word(self, m: Mention, measurements: dict[str, float]) -> bool:
        key, words = self.measure_words.get(m.concept, (None, ()))
        return key in measurements and fold(m.text) in words

    # ---- one sentence ----------------------------------------------------------------------------

    def _match_segment(self, seg: str, offset: int, plain: bool) -> list[Mention]:
        toks = _tokens(seg)
        words = [fold(t.group()) if plain else t.group() for t in toks]
        trie = self.folded if plain else self.exact

        candidates = []                          # (length, start, payloads)
        for i in range(len(words)):
            for length, payloads in trie.find_all(words, i):
                candidates.append((length, i, payloads))
        # A phrase that starts with a negation word ("không thở" = not breathing) must not swallow the
        # negation of a longer phrase ("không thở nhanh" = no fast breathing): rank it without that word.
        lead = {c[0]: c[1] - c[0] for c in self.neg.occurrences(words, plain)}
        candidates.sort(key=lambda c: (-(c[0] - (lead.get(c[1], 0) if lead.get(c[1], 0) < c[0] else 0)), -c[0], c[1]))
        taken = [False] * len(words)
        spans: list[tuple[int, int, list]] = []
        for length, i, payloads in candidates:
            if any(taken[i:i + length]):
                continue
            for j in range(i, i + length):
                taken[j] = True
            spans.append((i, i + length, payloads))
        spans.sort()

        not_neg = self.not_neg.occurrences(words, plain)
        neg = [c for c in self.neg.occurrences(words, plain) if not any(taken[c[0]:c[1]])
               and not any(n[0] <= c[0] < n[1] for n in not_neg)]
        unc = [c for c in self.unc.occurrences(words, plain) if not any(taken[c[0]:c[1]])]
        brk = [c for c in self.brk.occurrences(words, plain)] + \
              [(i, i + 1, w) for i, w in enumerate(words) if w.isdigit()]       # "no more than 3 days of fever"
        joiners = [c for c in self.join.occurrences(words, plain)]
        persist = [c for c in self.persist.occurrences(words, plain)]
        after = self.neg_after.occurrences(words, plain)
        # neg cues that sit inside an UNCERTAIN cue ("not sure") are part of it
        neg = [c for c in neg if not any(u[0] <= c[0] < u[1] for u in unc)]

        def boundary_between(a_tok: int, b_tok: int) -> bool:
            """Clause punctuation between the end of token a_tok-1 and the start of token b_tok."""
            if a_tok >= b_tok or a_tok < 0 or b_tok >= len(toks):
                return False
            return bool(_CLAUSE_BREAK.search(seg, toks[a_tok - 1].end() if a_tok > 0 else 0, toks[b_tok].start()))

        mentions: list[Mention] = []
        for (a, b, payloads) in spans:
            status, cue = PRESENT, None
            question = self._is_question(seg, toks, words, a, b, plain)
            c = self._nearest(neg, a, self.NEGATION_WINDOW, spans, brk, joiners, boundary_between)
            u = self._nearest(unc, a, self.UNCERTAIN_WINDOW, spans, brk, joiners, boundary_between)
            if c is not None and (u is None or c[1] > u[1]):
                chain = self._chain(neg, c, boundary_between)
                if len(chain) % 2 == 1 and not self._persists(persist, max(y for _x, y in chain), a):
                    status, cue = ABSENT, words[c[0]:c[1]]
            elif u is not None:
                status, cue = UNKNOWN, words[u[0]:u[1]]
            if status == PRESENT:
                for (x, y, _t) in after:
                    if b <= x and x - b <= 3 and not boundary_between(b, x) :
                        status, cue = ABSENT, words[x:y]
                        break
            if status == PRESENT and question:
                status, cue = UNKNOWN, "?"
            cue_text = " ".join(cue) if isinstance(cue, list) else cue
            resolution = status == ABSENT and cue_text in self.resolution
            start, end = offset + toks[a].start(), offset + toks[b - 1].end()
            seen: set[str] = set()
            for concept, lang, via in sorted(set(payloads), key=lambda p: (p[0], p[2] != "label", p[1])):
                if concept in seen:
                    continue
                seen.add(concept)
                # "the seizure has stopped" is still a seizure: resolution never clears a danger sign
                st, cu = (PRESENT, None) if resolution and concept.startswith("PO:ds_") else (status, cue_text)
                # "seems lethargic": a hedge on a danger sign keeps it present
                if st == UNKNOWN and cu in self.hedges and concept.startswith("PO:ds_"):
                    st, cu = PRESENT, None
                mentions.append(Mention(concept, st, seg[toks[a].start():toks[b - 1].end()], start, end, lang, via, cu))
        return mentions

    def _nearest(self, cues, mention_tok, window, spans, brk, joiners, boundary_between):
        """The closest cue before the mention that still reaches it, or None."""
        best = None
        for (x, y, _t) in cues:
            if y > mention_tok or mention_tok - y > window:
                continue
            if boundary_between(y, mention_tok):
                continue
            if any(y <= bx < mention_tok for bx, _by, _bt in brk):
                continue
            blocking = [s for s in spans if y <= s[0] and s[1] <= mention_tok]
            if blocking:
                # another mention sits between: only an "or" list carries the cue through it
                last_end = blocking[-1][1]
                if not any(last_end <= jx < mention_tok for jx, _jy, _jt in joiners):
                    continue
            if best is None or y > best[1]:
                best = (x, y)
        return best

    def _chain(self, neg, cue, boundary_between):
        """Negation cues stacked right before the mention ("không hết sốt"): an even count cancels out."""
        chain = [cue]
        for (x, y, _t) in sorted(neg, reverse=True):
            if y <= chain[-1][0] and chain[-1][0] - y <= 1 and not boundary_between(y, chain[-1][0]):
                chain.append((x, y))
        return chain

    def _persists(self, persist, chain_end: int, mention_tok: int) -> bool:
        """"không đỡ sốt", "not improving": a getting-better word after the cue means the symptom is still there."""
        return any(p[0] >= chain_end and p[1] <= mention_tok for p in persist)

    _HAVE = {"have", "has", "got", "having"}

    def _is_question(self, seg, toks, words, a, b, plain) -> bool:
        """The mention is what the clause asks about: "bé có sốt không?", "does he have a fever?".

        "Bé sốt 39 độ có sao không?" is NOT such a question: the fever is reported, the question is
        about something else.
        """
        lo = a
        while lo > 0 and not _CLAUSE_BREAK.search(seg, toks[lo - 1].end(), toks[lo].start()):
            lo -= 1
        hi = b
        while hi < len(toks) and not _CLAUSE_BREAK.search(seg, toks[hi - 1].end(), toks[hi].start()):
            hi += 1
        clause = words[lo:hi]
        asks = seg.rstrip().endswith("?") and hi >= len(toks)
        norm = (lambda w: fold(w)) if plain else (lambda w: w)
        ends = self.q_end.occurrences(clause, plain)
        particle = bool(ends) and ends[-1][1] == len(clause) and b - lo < len(clause)
        # Vietnamese: "có (bị|hay|đang) <mention> ... (không|chưa|?)"
        prev = [words[i] for i in range(max(lo, a - 2), a)]
        co = norm("có")
        if prev and (prev[-1] == co or (len(prev) == 2 and prev[0] == co and prev[1] in {norm("bị"), norm("hay"), norm("đang")})):
            return particle or asks
        # English: "(does|is|has|can ...) <subject> have/has/got ... <mention> ?"
        starts = self.q_start.occurrences(clause, plain)
        if asks and starts and starts[0][0] == 0 and any(w in self._HAVE for w in clause[:a - lo]):
            return True
        return False

    # ---- numbers -----------------------------------------------------------------------------------

    def _kinds(self, concept: str) -> set[str]:
        """The concept and every finding that is a kind of it."""
        if not hasattr(self, "_kind_cache"):
            self._kind_cache: dict[str, set[str]] = {}
        if concept not in self._kind_cache:
            self._kind_cache[concept] = {concept} | {f.id for f in self.onto.by_type("Finding", "DangerSign")
                                                      if concept in self.onto.ancestors(f.id)}
        return self._kind_cache[concept]

    def _measurements(self, text: str, result: MatchResult) -> dict[str, float]:
        values = measure.extract(text)
        present = result.present
        out = {}
        for key, value in values.items():
            trigger = _DURATION_OF.get(key)
            if trigger is not None:
                # a duration counts only when the symptom itself is present (or one of its kinds)
                if not (self._kinds(trigger) & present):
                    continue
            out[key] = value
        return out


def _segments(norm: str) -> Iterable[tuple[int, int]]:
    """(start, end) of each sentence; a full stop inside a number ("38.5") does not end one."""
    start = 0
    for m in re.finditer(r"[!?;\n]+|\.(?=\s|$)", norm):
        if m.end() > start:
            yield start, m.end()
        start = m.end()
    if start < len(norm):
        yield start, len(norm)


def match(text: str) -> MatchResult:
    """Shortcut for `Matcher.default().match(text)`."""
    return Matcher.default().match(text)
