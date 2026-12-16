"""Cue words for the matcher: negation, uncertainty and the words that stop either.

Written with Vietnamese tone marks; the matcher folds them for messages typed without tone marks.
Every list is data, so a reviewer can read and extend it without touching the matching code.

Design rule: a mistake that makes a symptom look ABSENT can hide a sick child, a mistake that makes it
look PRESENT only asks one more question. So every ambiguous case below resolves to "present":
the negation window is short, a comma ends it, "and" does not carry it ("no fever and cough" keeps
the cough), and words such as "still" or "vẫn" cancel it.
"""

# A cue makes the mention that follows it absent ("no fever", "không sốt").
NEGATION = {
    "en": [
        "no", "not", "without", "never", "nor", "neither", "denies", "denied", "negative for",
        "free of", "free from", "no longer",
        "doesn't", "does not", "doesnt", "didn't", "did not", "didnt", "don't", "do not", "dont",
        "isn't", "is not", "isnt", "wasn't", "was not", "wasnt", "hasn't", "has not", "hasnt",
        "haven't", "have not", "havent", "aren't", "are not", "arent", "can't", "cannot", "cant",
        "won't", "wont",
    ],
    "vi": [
        "không", "chẳng", "chả", "chưa", "ko", "không hề", "chẳng hề", "không còn", "hết", "đã hết",
        "đã khỏi",
    ],
}

# Cues that say a symptom is OVER, not that it never happened. For danger signs they are ignored: a child
# whose seizure "has stopped" or who "no longer" faints still had one, so it stays present.
RESOLUTION = {
    "en": ["no longer", "gone", "has gone", "have gone", "resolved", "has resolved", "went away", "has stopped",
           "cleared up", "is gone"],
    "vi": ["hết", "đã hết", "đã khỏi", "không còn", "hết rồi", "khỏi rồi", "đã dứt", "hết hẳn"],
}

# Said after the mention: "fever has gone", "sốt đã hết". Must follow within three words, same clause.
NEGATION_AFTER = {
    "en": ["gone", "has gone", "have gone", "resolved", "has resolved", "went away", "has stopped", "cleared up", "is gone"],
    "vi": ["đã hết", "hết rồi", "đã khỏi", "khỏi rồi", "đã dứt", "hết hẳn"],
}

# The mention is only suspected or unknown ("not sure if", "hình như").
UNCERTAIN = {
    "en": [
        "not sure", "unsure", "not certain", "don't know", "do not know", "dont know", "no idea",
        "maybe", "might", "may have", "may be", "possibly", "perhaps", "wondering if", "wondering whether",
        "could be", "could it be", "seems", "seem to", "looks like", "unclear", "i think", "i guess",
        "suspect", "suspected", "not sure if",
    ],
    "vi": [
        "không chắc", "không rõ", "không biết", "chưa rõ", "chưa biết", "chưa chắc", "có thể", "hình như",
        "có lẽ", "chắc là", "nghi", "nghi ngờ", "không biết có", "có vẻ", "dường như", "không rõ có",
    ],
}

# Hedges a parent uses while describing what they see ("seems lethargic", "có vẻ lờ đờ"). They stay in
# UNCERTAIN, but for a danger sign (PO:ds_*) they do not lower the status: unknown would make the engine
# ask instead of act, and a danger sign must lean toward "present" (owner decision 2026-12-16).
HEDGES = ["seems", "seems to", "seem to", "có vẻ", "dường như"]

# Words after which a cue no longer reaches the mention.
BREAKERS = {
    "en": ["but", "however", "although", "though", "except", "and", "with", "while", "whereas", "yet",
           "still", "stop", "stops", "stopped", "stopping", "even", "because", "since", "than", "only"],
    "vi": ["nhưng", "nhưng mà", "tuy", "tuy nhiên", "mặc dù", "dù", "và", "kèm", "kèm theo", "còn", "mà",
           "vẫn", "vẫn còn", "ngừng", "dừng", "vì"],
}

# "not only fever but also cough": these start with a negation word but do not negate.
NOT_NEGATION = {
    "en": ["not only", "not just", "not merely", "no sooner", "not to mention"],
    "vi": ["không chỉ", "không những", "chẳng những", "không chỉ có", "không riêng"],
}

# Joins items of one negated list: "no fever or cough" keeps both absent.
JOINERS = {
    "en": ["or", "nor", "or any", "or a", "or an"],
    "vi": ["hoặc", "hay", "hoặc là", "hay là"],
}

# A bare measuring word names no symptom when there is a number: "his temperature was 36.8" is not
# "fever". With a number the cut-off in the ontology decides; without one ("he has a temperature")
# the word still counts as fever. {concept: (measure key, words)}
MEASURE_WORDS = {"fd_fever": ("temperature", ["temperature", "temp", "nhiệt độ"])}

# After a negation cue these mean the problem has NOT gone away, so the symptom is still there:
# "không hết sốt" (fever has not gone), "not improving".
PERSISTENCE = {
    "en": ["improve", "improving", "improved", "better", "go away", "going away", "gone away", "subside",
           "subsiding", "settle", "settling", "resolve", "resolving", "come down", "coming down", "break",
           "breaking", "stop", "stopping"],
    "vi": ["hết", "đỡ", "giảm", "giảm bớt", "cắt", "cắt cơn", "dứt", "dịu", "hạ", "khỏi", "thuyên giảm"],
}

# A clause starting with one of these, or ending in "?", asks about a symptom instead of reporting it.
QUESTION_START = {
    "en": ["is", "are", "does", "do", "did", "can", "could", "should", "will", "would", "has", "have", "was"],
    "vi": ["có", "liệu", "không biết", "phải"],
}
QUESTION_END = {
    "vi": ["không", "chưa", "à", "ạ", "hả", "nhỉ", "chứ"],
    "en": [],
}
