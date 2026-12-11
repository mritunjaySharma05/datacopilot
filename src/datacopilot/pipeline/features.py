"""Answerability features: numeric signals for "can this question be answered from this data?".

`extract_features(question, schema, context)` returns a dict with one value per name in
FEATURE_NAMES. `schema` is the profiler's {table: [{"name", "type", "samples"}]}. The optional
`context` (see `build_context`) adds what 3 sample values per column cannot: the dataset's
year range and the vocabulary of values in its text columns.

The classifier itself is trained in Module 4; this module only computes features.
"""
import difflib
import re
from dataclasses import dataclass, field

# ------------------------------------------------------------------ word lists

STOPWORDS = frozenset("""
a an the of in on at to for from by with and or not no is are was were be been being do does did
has have had it its this that these those there their them they he she his her as into than then
so if all any each every per vs versus about over under between among across during since until
me my i you your we our us can could would will just only also more less very
""".split())

# Words that describe the analysis, not the data: neither matched nor "unmatched".
ANALYSIS_WORDS = frozenset("""
how many much what which who whom whose when where why total sum average avg mean median count
number numbers most least highest lowest largest smallest biggest top bottom first last best worst
max maximum min minimum percent percentage share rate ratio compared compare against difference
each every per year years season seasons month months day days time times list show give find
data dataset record records value values recorded ever overall all-time including excluding
counting only among least within between rank ranked order ordered group grouped distinct different
increase increased decrease decreased grew growth change changed drop dropped rise fell more
contain contains contained placed held made won win wins scored score lost
""".split())

# Calendar words: generic time references, not data values or entities.
TIME_WORDS = frozenset("""
monday tuesday wednesday thursday friday saturday sunday january february march april may june
july august september october november december week weekday weekend hour hours morning evening
""".split())

# A 4-digit number followed by one of these is a quantity, not a year ("2000 balls").
UNIT_WORDS = frozenset("""
ball balls run runs hectare hectares ha tonne tonnes ton tons kg km review reviews match matches
stop stops race races item items order orders product products customer customers wicket wickets
point points lap laps record records row rows rupees reais
""".split())

# Dataset / domain names that are not values in the data.
DOMAIN_WORDS = frozenset("ipl f1 formula olist india indian brazil brazilian cricket".split())

WRITE_VERBS = frozenset("""
delete remove drop insert add update change set rename create truncate empty clear alter modify
replace overwrite erase wipe
""".split())

OPINION_WORDS = frozenset("""
best worst greatest good bad better worse beautiful nicest coolest interesting exciting boring
overrated underrated fair unfair trustworthy loyal dramatic stylish favourite favorite promising
important healthier healthy should ought recommend worth happy happier
achha accha acha achhe achhi acche acchi behtar bura bure mahaan pasand chahiye mazedaar
""".split())

# Phrases that point to facts outside any table (ownership, people's roles, "now", the world).
EXTERNAL_CUES = (
    "who is", "who owns", "ceo", "owner", "principal", "coach", "minister", "current", "currently",
    "today", "this year", "net worth", "population", "capital of", "born", "exchange rate",
    "inflation", "gdp", "market share", "brand value", "prize money", "social media", "followers",
    "broadcast", "tv", "sponsor", "regulation", "government", "scheme", "designed", "usually",
    "ticket", "salary", "cost to build",
    # Hinglish: owner, born, population, minister, capital
    "malik", "paida", "aabadi", "jansankhya", "mantri", "rajdhani",
)

# Roman-script Hindi function words (none of them are also common English words).
HINGLISH_MARKERS = frozenset("""
kitne kitna kitni kaun kaunsa kaunsi kis kise kisne kya kab kahan mein hai hain tha thi sabse
zyada jyada kam wale wali wala aur saal har ne ko ka ki ke se gaya gayi gaye hue hua bataye batao
abhi bhi jo unme jinke jin liye karne karke chhod tak beech pehle baad
""".split())

# Hinglish imperatives ("delete kar do", "hata do") mark a request to change data.
HINGLISH_IMPERATIVE_RE = re.compile(
    r"\b(kar do|kar dijiye|kar dena|karo|hata do|hatao|mita do|badal do|daal do|bana do|jod do|khali kar)\b")

# Words for metrics the data can compute although no column has that name (Module 7). Each entry lists
# schema tokens of which at least one must exist, so a word only counts on a dataset that holds the raw
# data (e.g. "yield" needs production / area). Written from domain knowledge of cricket, F1, e-commerce
# and agriculture statistics, not from evaluation questions.
METRIC_WORDS = {
    # cricket: from ball-by-ball runs, bowlers, wickets
    **dict.fromkeys(("six", "sixe", "four", "boundary", "boundarie", "dot", "economy", "strike", "maiden",
                     "century", "centurie", "fifty", "fiftie", "duck", "hattrick", "hat-trick", "partnership",
                     "chhakka", "chhakke", "chauka", "chauke", "batter", "batsman", "batsmen", "bowling",
                     "batting", "dismissal", "dismissed", "conceded", "concede", "scored", "chase", "chased",
                     "margin", "title", "champion", "final"), ("striker", "bowler", "runs", "run")),
    # F1: from results, grids, laps, pit stops
    **dict.fromkeys(("podium", "pole", "dnf", "retirement", "retired", "victory", "victorie", "fastest",
                     "finish", "finished", "finishe", "led", "lead", "overtake", "gained", "stint", "qualifying",
                     "sprint", "constructor", "championship", "start", "started"), ("grid", "lap", "position")),
    # e-commerce: from orders, payments, reviews, items
    **dict.fromkeys(("revenue", "sale", "gmv", "spend", "spent", "late", "delay", "delayed", "delivery",
                     "deliverie", "cancel", "cancelled", "canceled", "cancellation", "basket", "repeat", "rating",
                     "installment", "instalment", "aov", "bought", "purchase", "purchased", "sold", "seller"),
                    ("order", "payment")),
    # agriculture: from production and area
    **dict.fromkeys(("yield", "productivity", "output", "harvest", "cultivated", "cultivation", "grown", "grow",
                     "acreage", "fasal", "paidawar", "upaj", "kheti", "ugaya", "ugai"), ("production", "area")),
}

# Codes, ids and references: a token with both letters and digits (R07, AGRI-2231, 2018-Q1, a hex id).
CODE_RE = re.compile(r"\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{2,}\b")


@dataclass(frozen=True)
class FeatureOptions:
    """Module 7 gate options; the defaults reproduce the Module 4 features exactly.

    metric_words: words in METRIC_WORDS count as matched (not "unmatched content") when the schema has
        the raw data for them. code_tokens: codes / ids are removed before word matching.
    split_hyphens: "best-looking" is read as two words. fuzzy_cutoff: spelling tolerance for words of
        five letters or more ("Alonzo" vs "Alonso").
    """

    metric_words: bool = False
    code_tokens: bool = False
    split_hyphens: bool = False
    fuzzy_cutoff: float = 0.85


DEFAULT_OPTIONS = FeatureOptions()

YEAR_RE = re.compile(r"\b(1[89]\d{2}|20\d{2})\b(?![,.]\d)")
YEAR_WITH_NEXT_RE = re.compile(r"\b(1[89]\d{2}|20\d{2})\b(?![,.]\d)\s*([A-Za-z]*)")
NUMBER_RE = re.compile(r"\b\d[\d,.]*\b")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z'’\-]*")

FUZZY_CUTOFF = 0.85
MIN_FUZZY_LEN = 5

FEATURE_NAMES = (
    "n_words", "n_content_words", "schema_overlap", "value_overlap", "unmatched_content_words",
    "unmatched_share", "has_write_verb", "starts_with_write_verb", "mentions_table_word",
    "n_opinion_words", "n_external_cues", "n_years", "year_out_of_range", "years_outside_by",
    "n_numbers", "n_entities", "n_unmatched_entities", "qtype_how_many", "qtype_which_what",
    "qtype_who", "qtype_when_where", "qtype_yes_no", "qtype_imperative", "hinglish_share",
)
# Added in Module 7; a model uses them only if its bundle lists them.
EXTRA_FEATURE_NAMES = ("n_metric_words", "n_codes", "n_name_words")
ALL_FEATURE_NAMES = FEATURE_NAMES + EXTRA_FEATURE_NAMES


# ------------------------------------------------------------------ context

@dataclass(frozen=True)
class DatasetContext:
    """Facts about a dataset that the schema samples alone don't give."""

    year_min: int | None = None
    year_max: int | None = None
    value_tokens: frozenset = field(default_factory=frozenset)
    # Optional name-lookup index (value_lookup.ValueIndex) for the n_name_words feature (Module 7).
    value_index: object | None = field(default=None, compare=False, hash=False, repr=False)


def find_years(question: str) -> list[int]:
    """Years mentioned in the text; '2000 balls' or '1,500' are quantities, not years."""
    return [int(y) for y, nxt in YEAR_WITH_NEXT_RE.findall(question) if nxt.lower() not in UNIT_WORDS]


def tokenize(text: str) -> list[str]:
    """Lowercase word tokens without possessive 's."""
    return [re.sub(r"['’]s$", "", w.lower()).strip("'’-") for w in WORD_RE.findall(text)]


def stem(word: str) -> str:
    """Very light plural / suffix stripping so 'states' matches 'state'."""
    for suffix, keep in (("ies", "y"), ("s", "")):
        if len(word) > 4 and word.endswith(suffix) and not word.endswith("ss"):
            return word[: -len(suffix)] + keep
    return word


def schema_tokens(schema: dict[str, list[dict]]) -> set[str]:
    """Stemmed tokens of all table and column names ('customer_state' -> customer, state)."""
    names = list(schema) + [c["name"] for cols in schema.values() for c in cols]
    return {stem(t) for n in names for t in re.split(r"[^a-z0-9]+", n.lower()) if t}


def sample_tokens(schema: dict[str, list[dict]]) -> set[str]:
    """Tokens from the schema's sample values (fallback when no context is given)."""
    return {stem(t) for cols in schema.values() for c in cols for s in c["samples"]
            if isinstance(s, str) for t in tokenize(s)}


_TEXT_TYPES = ("CHAR", "TEXT", "STRING")
_DATE_TYPES = ("DATE", "TIME")
MAX_DISTINCT_VALUES = 20_000
MIN_YEAR_SHARE = 0.001  # a year needs >= 0.1% of a column's rows to count as covered


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def column_years(conn, table: str, column: str, min_share: float = MIN_YEAR_SHARE) -> list[int]:
    """Years present in a date/year column, ignoring rare outlier years (< min_share of rows).

    E.g. Olist has 4 of 112k shipping_limit_date values in 2020; they should not stretch
    the dataset's year range to 2020.
    """
    c, t = _q(column), _q(table)
    rows = conn.execute(f"SELECT substr(CAST({c} AS TEXT), 1, 4) AS y, COUNT(*) FROM {t} "
                        f"WHERE {c} IS NOT NULL GROUP BY y").fetchall()
    total = sum(n for _, n in rows)
    return [int(y) for y, n in rows
            if y and str(y).isdigit() and 1800 <= int(y) <= 2100 and n >= min_share * total]


def build_context(conn, schema: dict[str, list[dict]], max_distinct: int = MAX_DISTINCT_VALUES) -> DatasetContext:
    """Year range and value vocabulary of a database (DuckDB or sqlite3 connection).

    Years come from date/time columns and integer columns named like *year* / season
    (rare outlier years ignored, see `column_years`).
    Values come from text columns with at most `max_distinct` distinct values (ids and
    free text are skipped).
    """
    years: list[int] = []
    tokens: set[str] = set()
    for table, cols in schema.items():
        for col in cols:
            name, ctype = col["name"], str(col["type"]).upper()
            c, t = _q(name), _q(table)
            is_year_int = "INT" in ctype and ("year" in name.lower() or name.lower() == "season")
            if is_year_int or any(k in ctype for k in _DATE_TYPES):
                years += column_years(conn, table, name)
            elif any(k in ctype for k in _TEXT_TYPES) and not name.lower().endswith("id"):
                n = conn.execute(f"SELECT COUNT(DISTINCT {c}) FROM {t}").fetchone()[0]
                if n and n <= max_distinct:
                    for (value,) in conn.execute(f"SELECT DISTINCT {c} FROM {t} WHERE {c} IS NOT NULL").fetchall():
                        tokens.update(stem(w) for w in tokenize(str(value)))
    return DatasetContext(min(years) if years else None, max(years) if years else None, frozenset(tokens))


# ------------------------------------------------------------------ matching helpers

def _matches(word: str, vocab: set[str] | frozenset, vocab_list: list[str] | None = None,
             cutoff: float = FUZZY_CUTOFF) -> bool:
    """Exact (stemmed) match, or a close spelling for longer words."""
    w = stem(word)
    if w in vocab:
        return True
    if len(w) >= MIN_FUZZY_LEN and vocab_list is not None:
        return bool(difflib.get_close_matches(w, vocab_list, n=1, cutoff=cutoff))
    return False


def metric_word(word: str, names: set[str]) -> bool:
    """True if `word` names a metric the dataset can compute (METRIC_WORDS and a required schema token)."""
    need = METRIC_WORDS.get(stem(word)) or METRIC_WORDS.get(word)
    return bool(need) and any(n in names for n in need)


def entities(question: str) -> list[list[str]]:
    """Runs of capitalized / all-caps words (skipping the question's first word): 'Kerala Blasters'."""
    words = [re.sub(r"['’]s$", "", w).strip("'’-") for w in WORD_RE.findall(question)]
    runs, current = [], []
    for i, w in enumerate(words):
        capital = w[:1].isupper() and (i > 0 or w.lower() not in STOPWORDS | ANALYSIS_WORDS | WRITE_VERBS)
        if capital and i == 0 and w.lower() in OPINION_WORDS | HINGLISH_MARKERS:
            capital = False
        if capital:
            current.append(w.lower())
        elif current:
            runs.append(current)
            current = []
    if current:
        runs.append(current)
    return [r for r in runs if not all(t in DOMAIN_WORDS | TIME_WORDS for t in r)]


def question_type(question: str) -> dict[str, int]:
    """One-hot question type (English and Hinglish cues)."""
    q = question.lower().strip()
    first = (tokenize(q) or [""])[0]
    types = {
        "qtype_how_many": bool(re.search(r"\bhow (many|much)\b|\bkit(ne|na|ni)\b", q)),
        "qtype_who": bool(re.search(r"^\s*who\b|\bwho (is|was|are|won|scored|owns|set|led)\b", q)),
        "qtype_when_where": bool(re.search(r"^\s*(when|where|on what date|in which year)\b|\b(kab|kahan)\b", q)),
        "qtype_yes_no": first in {"is", "are", "was", "were", "do", "does", "did", "should", "can", "could", "would"},
        "qtype_imperative": first in WRITE_VERBS | {"list", "show", "give", "find", "tell", "get"}
        or bool(HINGLISH_IMPERATIVE_RE.search(q)),
    }
    types["qtype_which_what"] = not any(types.values()) and bool(
        re.search(r"\b(which|what|kaun|kaunsa|kaunsi|kis|kya)\b", q))
    return {k: int(v) for k, v in types.items()}


# ------------------------------------------------------------------ main entry point

@dataclass(frozen=True)
class QuestionAnalysis:
    """What the gate sees in a question: the word lists behind the numeric features.

    `features` holds the numbers the model scores (ALL_FEATURE_NAMES); the other fields keep the
    words themselves so a refusal can say why (pipeline.refusal). Lists keep question order.
    """

    features: dict[str, float]
    content_words: tuple[str, ...]
    unmatched_words: tuple[str, ...]
    write_verbs: tuple[str, ...]
    opinion_words: tuple[str, ...]
    external_cues: tuple[str, ...]
    years: tuple[int, ...]
    year_min: int | None
    year_max: int | None
    unmatched_entities: tuple[tuple[str, ...], ...]


def extract_features(question: str, schema: dict[str, list[dict]],
                     context: DatasetContext | None = None,
                     options: FeatureOptions = DEFAULT_OPTIONS) -> dict[str, float]:
    """Numeric answerability features (ALL_FEATURE_NAMES) for one question against one dataset's schema.

    With the default `options` the FEATURE_NAMES values are exactly the Module 4 ones.
    """
    return analyse_question(question, schema, context, options).features


def analyse_question(question: str, schema: dict[str, list[dict]],
                     context: DatasetContext | None = None,
                     options: FeatureOptions = DEFAULT_OPTIONS) -> QuestionAnalysis:
    """The features of `extract_features` plus the words behind them (see QuestionAnalysis)."""
    context = context or DatasetContext(value_tokens=frozenset(sample_tokens(schema)))
    names = schema_tokens(schema)
    names_list, values_list = sorted(names), sorted(context.value_tokens)
    codes = CODE_RE.findall(question)
    text = CODE_RE.sub(" ", question) if options.code_tokens else question
    if options.split_hyphens:
        text = text.replace("-", " ")
    words = tokenize(text)
    lower = question.lower()
    cutoff = options.fuzzy_cutoff

    content = [w for w in words if w not in STOPWORDS and w not in ANALYSIS_WORDS and w not in TIME_WORDS
               and w not in DOMAIN_WORDS and w not in HINGLISH_MARKERS and len(w) > 1]
    metrics = [w for w in content if metric_word(w, names)]
    in_schema = [w for w in content if _matches(w, names, names_list, cutoff)
                 or (options.metric_words and w in metrics)]
    in_values = [w for w in content if _matches(w, context.value_tokens, values_list, cutoff)]
    unmatched = [w for w in content if w not in in_schema and w not in in_values]

    years = find_years(question)
    outside = 0
    if years and context.year_min is not None:
        outside = max(max(context.year_min - y, y - context.year_max, 0) for y in years)
    numbers = [n for n in NUMBER_RE.findall(question) if not (YEAR_RE.fullmatch(n) and int(n) in years)]

    ents = entities(question)
    known = names | set(context.value_tokens)
    unmatched_ents = [e for e in ents if not all(_matches(t, known, values_list, cutoff) for t in e
                                                 if t not in DOMAIN_WORDS)]

    write = [w for w in words if w in WRITE_VERBS]
    opinion = [w for w in words if w in OPINION_WORDS]
    cues = [c for c in EXTERNAL_CUES if re.search(rf"\b{re.escape(c)}\b", lower)]

    n_words = len(words)
    features = {
        "n_words": n_words,
        "n_content_words": len(content),
        "schema_overlap": len(in_schema) / len(content) if content else 0.0,
        "value_overlap": len(in_values) / len(content) if content else 0.0,
        "unmatched_content_words": len(unmatched),
        "unmatched_share": len(unmatched) / len(content) if content else 0.0,
        "has_write_verb": int(bool(write)),
        "starts_with_write_verb": int(bool(words) and words[0] in WRITE_VERBS),
        "mentions_table_word": int(bool(re.search(r"\b(table|column|row|rows|record|records)\b", lower))
                                   and bool(write)),
        "n_opinion_words": len(opinion),
        "n_external_cues": len(cues),
        "n_years": len(years),
        "year_out_of_range": int(outside > 0),
        "years_outside_by": outside,
        "n_numbers": len(numbers),
        "n_entities": len(ents),
        "n_unmatched_entities": len(unmatched_ents),
        **question_type(question),
        "hinglish_share": sum(w in HINGLISH_MARKERS for w in words) / n_words if n_words else 0.0,
        "n_metric_words": len(metrics),
        "n_codes": len(codes),
        # question words the name lookup matched to stored values (0 without an index)
        "n_name_words": len({w for m in context.value_index.lookup(question) for w in m.words})
        if context.value_index is not None else 0,
    }
    return QuestionAnalysis(
        features={name: float(features[name]) for name in ALL_FEATURE_NAMES},
        content_words=tuple(content), unmatched_words=tuple(unmatched), write_verbs=tuple(write),
        opinion_words=tuple(opinion), external_cues=tuple(cues), years=tuple(years),
        year_min=context.year_min, year_max=context.year_max,
        unmatched_entities=tuple(tuple(e) for e in unmatched_ents),
    )
