"""Code that reads the user's own words. No model involved."""
import re

_AGREE = r"(?:yes|y|yeah|yep|sure|ok|okay|haan ji|ji haan|haan|ha|theek hai)"
_ACT = r"(?:go ahead|confirm(?: it| the order)?|place (?:it|order|the order)|(?:order )?kar do)"
# "yes", "place it", "yes please place the order". Nothing else may be in the message.
YES = re.compile(rf"(?:{_AGREE}(?: please)?(?: {_ACT})?|(?:please )?{_ACT})(?: please)?")


def is_yes(message: str) -> bool:
    # The whole message must be a yes. "yes but make it two" is not.
    words = re.sub(r"[^a-z ]", " ", message.lower()).split()
    return bool(YES.fullmatch(" ".join(words)))


_A = (r"(peanuts?|groundnuts?|mungfali|tree[ -]?nuts?|nuts?|dairy|milk|lactose|"
      r"gluten|wheat|soy|soya|eggs?|shellfish)")
_PATTERNS = [
    rf"(?:allergic to|allergy to|no|without)\s+{_A}(?:\s*(?:,|and|or)\s*{_A})?",
    rf"{_A}[ -](?:free|allergy|nahi)",
]


def mentioned_allergens(message: str) -> set[str]:
    """Allergens the user says to avoid. This can only make rules stricter."""
    found = set()
    for pattern in _PATTERNS:
        for match in re.finditer(rf"\b{pattern}\b", message.lower()):
            found.update(g for g in match.groups() if g)
    return {"peanut" if w == "mungfali" else w for w in found}
