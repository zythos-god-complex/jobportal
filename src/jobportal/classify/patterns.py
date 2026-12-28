"""Pre-compiled regular expressions and word tables for the rules-based description reader.

Every pattern here is built to run in linear time: no nested unbounded quantifiers, and every
"gap" between two anchor words is a bounded count of whole tokens or characters.
All patterns except where noted are matched against LOWER-CASED sentences (or are case-insensitive).
"""
from __future__ import annotations

import re

from jobportal.models import EMPLOYMENT_TYPES, WORKPLACES

_I = re.IGNORECASE

# --------------------------------------------------------------------------------------
# Text normalisation and sentence segmentation
# --------------------------------------------------------------------------------------

TRANSLATE: dict[int, str | None] = {
    0x2018: "'", 0x2019: "'", 0x201B: "'", 0x201C: '"', 0x201D: '"',
    0x00A0: " ", 0x2007: " ", 0x202F: " ", 0x2009: " ",
    0x200B: None, 0x200C: None, 0x200D: None, 0xFEFF: None,
    0x2010: "-", 0x2011: "-",
    0x2212: "-",
}
BULLET_CHARS = re.compile("[\u2022\u25cf\u25aa\u25e6\u25a0\u25a1\u25b6\u25ba\u2713\u2714\u00b7]")
WHITESPACE = re.compile(r"\s+")
BULLET_PREFIX = re.compile(r"(?:[\u2022\-*+\u2013\u2014]|\d{1,2}[.)])(?:\s+|$)")
SENTENCE_BOUNDARY = re.compile(r"[.!?](?=\s+[A-Z\"'(\d])|;(?=\s)")
ABBREVIATIONS = frozenset({
    "u.s.", "u.s.a.", "e.g.", "i.e.", "etc.", "inc.", "sr.", "jr.", "vs.", "no.", "st.", "ph.d.",
    "b.s.", "m.s.", "b.a.", "m.a.", "approx.", "dr.", "mr.", "ms.", "mrs.", "co.", "corp.", "ltd.",
})

SMALL_WORDS = frozenset({
    "and", "or", "of", "the", "to", "for", "a", "an", "in", "with", "&", "you", "we", "your", "our",
    "what", "who", "at", "on", "be", "are", "is",
})

# Section headings. Preferred is checked first so "Preferred Qualifications" is preferred.
PREF_HEADING = re.compile(
    r"\b(?:preferred|nice[\s-]to[\s-]haves?|bonus|desired|desirable|a\s+plus|plus(?:es)?|extra\s+credit|"
    r"good\s+to\s+have|wish\s+list)\b", _I)
REQ_HEADING = re.compile(
    r"\b(?:requirements?|qualifications?|must[\s-]haves?|what\s+you(?:'ll|\s+will)?\s+(?:bring|need|have)|"
    r"what\s+we(?:'re|\s+are)\s+looking\s+for|you\s+(?:have|bring)|you(?:'ll|\s+will)\s+need|who\s+you\s+are|"
    r"about\s+you|basic|minimum|required|skills|ideal\s+candidate|your\s+profile|candidate\s+profile)\b", _I)

# Wording that makes a sentence "preferred" rather than required.
PREF_RE = re.compile(
    r"\b(?:preferred|prefer|nice[\s-]to[\s-]have|bonus|a\s+plus|(?:is|are)\s+(?:also\s+)?(?:a\s+)?plus|"
    r"desirable|desired|advantageous|an\s+advantage|beneficial|helpful|extra\s+credit|"
    r"good\s+to\s+have)\b", _I)

# "ideally" only softens what follows it; "ideal candidate" introduces requirements, so neither is in PREF_RE.
IDEALLY_RE = re.compile(r"\bideally\b", _I)

# --------------------------------------------------------------------------------------
# Numbers
# --------------------------------------------------------------------------------------

NUMBER_WORDS: dict[str, int] = {
    w: i for i, w in enumerate((
        "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
        "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
        "nineteen", "twenty",
    ))
}
_NUM_WORD_ALT = "|".join(sorted(NUMBER_WORDS, key=len, reverse=True))
NUM = r"(?:\d{1,2}(?!\d)|(?:" + _NUM_WORD_ALT + r")\b)"
NUMBER_TOKEN = re.compile(r"\b" + NUM, _I)

# --------------------------------------------------------------------------------------
# Years of experience
# --------------------------------------------------------------------------------------

YEARS_RE = re.compile(
    r"(?<![\w$.,/])(?P<a>" + NUM + r")(?:\s*\(\s*\d{1,2}\s*\+?\s*\))?"
    r"(?:(?:\s*\+)?(?:\s*[-\u2013\u2014]\s*|\s+(?:to|or|and)\s+)(?P<b>" + NUM + r")(?:\s*\(\s*\d{1,2}\s*\))?)?"
    r"(?P<plus1>\s*\+|\s+plus\b)?(?P<more1>\s+(?:or|and)\s+(?:more|above|greater|higher))?"
    r"(?:\s*\(\s*" + NUM + r"\s*\+?\s*\)|\s*\))?"                     # "5+ (five) years", "a minimum of (5) years"
    r"\s*-?\s*(?P<unit>years?|yrs?|yoe)\b(?P<plus2>\s*\+)?(?P<more2>\s+(?:or|and)\s+(?:more|above|greater|higher))?",
    _I)
# The figure behind the words: "Years of experience: 5+", "YOE: 3-5". Used only when YEARS_RE finds nothing in the line.
YEARS_LABEL_RE = re.compile(
    r"\b(?:years?\s+(?:of\s+)?(?:[\w/&'-]+\s+){0,4}?experience|yoe)(?:\s+(?:required|needed|requirement))?\s*[:=]\s*"
    r"(?:(?:minimum|min|at\s+least|over)\.?\s+(?:of\s+)?)?(?P<a>" + NUM + r")"
    r"(?:(?:\s*\+)?(?:\s*[-\u2013\u2014]\s*|\s+to\s+)(?P<b>" + NUM + r"))?(?:\s*\+)?(?![\w%])", _I)
# The same over two lines, as in a form: "Minimum Years of Work Experience:" and below it only "5".
YEARS_LABEL_END = re.compile(
    r"\b(?:years?\s+(?:of\s+)?(?:[\w/&'-]+\s+){0,4}?experience|yoe)(?:\s+(?:required|needed|requirement))?\s*[:=]?\s*$", _I)
YEARS_BARE = re.compile(
    r"^(?:(?:minimum|min|at\s+least|over)\.?\s+(?:of\s+)?)?" + NUM + r"(?:\s*\+)?"
    r"(?:(?:\s*[-\u2013\u2014]\s*|\s+to\s+)" + NUM + r"(?:\s*\+)?)?(?:\s*(?:years?|yrs?)\b)?"
    r"(?:\s+(?:or|and)\s+(?:more|above|greater|higher))?\s*\.?$", _I)

# Wording right before the number that makes it something other than required experience.
YEARS_LEAD_EXCL = re.compile(
    r"(?:less\s+than|fewer\s+than|up\s+to|under|within|past|last|previous|next|every|each|per|first|after)\s*$",
    _I)
YEARS_AGE_AFTER = re.compile(
    r"^\s*(?:of\s+age|old\b|ago\b|in\s+a\s+row\b|or\s+(?:older|over|above)\b|and\s+(?:older|over|above)\b|of\s+service|"
    r"(?:(?:college|university|undergraduate|bachelor'?s?|technical)\s+)?(?:degree|college|university|diploma)\b|"
    r"of\s+employment|with\s+(?:the\s+)?company|(?:contract|term|commitment|assignment|internship|lease)\b)", _I)
YEARS_AGE_SENTENCE = re.compile(
    r"\b(?:minimum\s+age|legal\s+(?:working\s+)?age|age\s+of\s+\d|years?\s+of\s+age|years?\s+old)\b", _I)
# Number directly attached to experience wording.
_EXP_TOK = r"(?:[\w/&+#.,:()'-]+\s+)"
EXP_AFTER = re.compile(
    r"^\s*'?\s*(?:(?:of|in)\s+" + _EXP_TOK + r"{0,12}?|(?:as\s+an?\s+)?" + _EXP_TOK + r"{0,6}?)"
    r"\(?(?:experience|exp|expertise)\b", _I)
EXP_BEFORE = re.compile(r"(?:experience|exp)\b[^.;]{0,40}$", _I)
# Not attached to experience: reject when the sentence is about the company, benefits or tenure.
YEARS_SOFT_EXCL = re.compile(
    r"\b(?:founded|established|since\s+(?:19|20)\d\d|in\s+business(?=\s*(?:[.,;!)]|$|and\b|with\b|as\b))|"
    r"our\s+history|years\s+ago|decades|vest\w*|"
    r"401\s*\(?k\)?|pto|vacation|paid\s+time\s+off|tuition|retirement|pension|sabbatical|anniversary|"
    r"tenure|average|stay(?:ed)?|retention|warranty|guarantee\w*|rsus?|stock|equity|"
    r"we(?:'ve|\s+have)\s+been|(?:company|firm|team|business)\s+(?:has|have)\s+(?:been|over|more)|"
    r"for\s+(?:(?:over|more\s+than|nearly|almost|the\s+past|the\s+last)\s+)?\d)", _I)
YEARS_BOAST_LEAD = re.compile(r"(?:with|for|having)\s+(?:over\s+|more\s+than\s+|nearly\s+|almost\s+)?$", _I)
YEARS_COMPANY_VOICE = re.compile(r"\b(?:we|our|us|we're|we've)\b", _I)
YEARS_CANDIDATE_VOICE = re.compile(
    r"\b(?:you|you've|candidate|candidates|applicant|applicants|ideal|must|should|require\w*|looking\s+for|"
    r"seeking|need|needs|minimum|qualified|proven)\b", _I)
# Work wording right after a figure that names no "experience": "5+ years building data products".
YEARS_WORK_AFTER = re.compile(
    r"^\s*'?\s*(?:(?:of|in|as|with|doing)\s+)?" + _EXP_TOK + r"{0,3}?"
    r"(?:building|developing|designing|working|managing|leading|writing|shipping|operating|delivering|creating|"
    r"implementing|supporting|testing|owning|driving|coding|programming|engineering|engineer|developer|development|"
    r"manager|management|analyst|analysis|analytics|consulting|consultant|architect|architecture|security|"
    r"cybersecurity|software|product|project|program|data\s+(?:science|engineering|analy\w+)|machine\s+learning|"
    r"professional|relevant|related)\b", _I)
# Headings, for years only: what stands below is about the candidate, or about the company and its benefits.
# (REQ_HEADING is not widened instead, because it also decides about clearance.)
YEARS_HEADING = re.compile(
    r"\b(?:experience|background|education|expertise|credentials|prerequisites?|criteria|eligibility|knowledge|"
    r"abilities|competenc\w+|we\s+(?:need|require|want|expect|value|look\s+for)|looking\s+for|"
    r"(?:good|great|right|strong)\s+(?:fit|match)|you\s+(?:might|may|should|could|are|need)|you'(?:re|ve|d)|"
    r"ideal|(?:successful|the)\s+candidate|must)\b", _I)
YEARS_HEADING_OTHER = re.compile(
    r"\b(?:benefits?|perks?|compensation|salary|pay|rewards?|equity|we\s+offer|what\s+you(?:'ll|\s+will)?\s+get|"
    r"about\s+(?:us|our|the\s+company)|our\s+(?:story|company|mission|history|team|values|culture)|"
    r"why\s+(?:us|join|work|you'll\s+love)|who\s+we\s+are|equal\s+opportunity)\b", _I)

# Degree-dependent alternatives ("BS with 5 years or MS with 3").
DEGREE_LEVELS: dict[str, re.Pattern[str]] = {
    "bachelor": re.compile(r"\b(?:bs|ba|b\.s\.?|b\.a\.?|bachelor'?s?|undergraduate)\b", _I),
    "master": re.compile(
        r"\b(?:m\.s\.?|msc|master'?s?|ms(?!\s+(?:office|excel|word|sql|teams|project|access|azure|dynamics|"
        r"powerpoint|outlook)))\b", _I),
    "doctorate": re.compile(r"\b(?:ph\.?d\.?|doctorate|doctoral)\b", _I),
}
OR_WORD = re.compile(r"\bor\b", _I)

# --------------------------------------------------------------------------------------
# Hedging, screening questions, equal-opportunity boilerplate
# --------------------------------------------------------------------------------------

HEDGE_RE = re.compile(
    r"\b(?:may|might|could|potentially|possibly|sometimes|occasionally|depending\s+on|in\s+some\s+cases|"
    r"for\s+some\s+(?:roles|positions)|certain\s+(?:roles|positions)|some\s+(?:roles|positions))\b", _I)
SCREENING_RE = re.compile(
    r"\?|\byes\s*/\s*no\b|^(?:will|do|does|are|have|would|can|is)\s+you\b|\banswer\s+the\s+following\b", _I)
EEO_RE = re.compile(
    r"\b(?:regardless\s+of|without\s+regard|discriminat\w*|equal\s+(?:employment\s+)?opportunity|"
    r"protected\s+(?:class|status|veteran)|irrespective|national\s+origin|eeo|affirmative\s+action|"
    r"citizenship\s+status)\b", _I)
NEG_REQ_RE = re.compile(
    r"(?:\b(?:not|no)|n't)\s+(?:be\s+)?(?:(?:a|an|the)\s+)?(?:required|requirement|necessary|needed|mandatory)\b|"
    r"\b(?:does|do)(?:\s+not|n't)\s+(?:require|need)\b|\bneed\s+not\b|\bnot\s+(?:a\s+)?(?:requirement|prerequisite)\b|"
    r"\b(?:no|without)\s+(?:[\w.]+\s+){0,3}(?:citizenship|clearance)\b|"
    r"(?:\bnot|\bnon[\s-]|n't)\s*(?:an?\s+)?(?:(?:u\.?s\.?a?\.?|united\s+states|american)\s+)?citizens?\b",
    _I)
LEGAL_CUE_RE = re.compile(
    r"\b(?:must|required|requires?|requirement|mandatory|only|needs?|shall|eligib\w*|restricted|limited|"
    r"subject\s+to|access|open\s+to|ability|able\s+to|authori[sz]ed|licen[sc]e)\b", _I)

# --------------------------------------------------------------------------------------
# Sponsorship
# --------------------------------------------------------------------------------------

# One whole token that may sit between an anchor word and "sponsor"; never crosses a clause word.
_TOK = r"(?:(?!(?:and|but|however|although|while|though|whereas|we|will|can|do|does)\b)[\w'-]+\s+)"
_TOK_O = r"(?:(?!(?:but|however|although|while|though|whereas|not|no|never|cannot)\b)[\w'-]+\s+)"
_SPONSOR = r"[\w-]*sponsor\w*"

NOT_OFFERED_RE = re.compile("|".join((
    r"\b(?:will|would|can|could|do|does|is|are|am|shall)\s*(?:not|n't)\s+" + _TOK + r"{0,6}?" + _SPONSOR,
    r"\b(?:cannot|can't|can\s+not|won't|unable\s+to|not\s+able\s+to|not\s+in\s+a\s+position\s+to|refuse\s+to|"
    r"not\s+willing\s+to|unwilling\s+to|not\s+(?:currently\s+)?eligible\s+(?:for|to)|ineligible\s+(?:for|to))\s+"
    + _TOK + r"{0,6}?" + _SPONSOR,
    r"\bno\s+" + _TOK + r"{0,3}?" + _SPONSOR,
    r"\b(?:without|w/o)\s+" + _TOK + r"{0,7}?" + _SPONSOR,
    r"\bsponsor\w*\s+(?:(?:is|are|will|would|can|could)\s*)?(?:not|n't)\s+(?:be\s+)?"
    r"(?:available|offered|provided|possible|supported|considered|an\s+option)\b",
    r"\bsponsor\w*\s+(?:is\s+|are\s+)?unavailable\b",
    r"\b(?:must|should|shall|need\s+to|will\s+need\s+to)\s+not\s+" + _TOK + r"{0,8}?" + _SPONSOR,
    r"\bnot\s+(?:currently\s+)?(?:(?:offering|providing|accepting|considering|supporting)\s+" + _TOK + r"{0,3}?)?"
    + _SPONSOR,
    r"\b(?:require|requires|requiring|need|needs|needing)\s+" + _TOK + r"{0,6}?" + _SPONSOR
    + r"[^.;]{0,80}?\b(?:not\s+(?:be\s+)?(?:considered|eligible|accepted|able|a\s+fit|supported)|will\s+not|"
    r"cannot|can't|ineligible|unable|won't)\b",
    r"\bsponsorship\s*[:\-\u2013]\s*(?:no\b|not\b|none\b|unavailable)",
)), _I)

OFFERED_RE = re.compile("|".join((
    r"\bsponsor\w*\s+(?:is\s+|are\s+|will\s+be\s+|can\s+be\s+)?"
    r"(?:available|offered|provided|possible|supported|an\s+option|included)\b",
    r"\b(?:we|will|can|do|does|able\s+to|willing\s+to|happy\s+to|ready\s+to|open\s+to|offers?|offering|"
    r"provides?|providing|supports?|supporting|eligible\s+for|include[sd]?|including)\s+" + _TOK_O + r"{0,3}?"
    + _SPONSOR,
    r"\bsponsors\s+(?:h-?1-?b|visas?|green\s*cards?|work\s+(?:visas?|permits?)|employment|immigration)",
)), _I)

_VISA_TRIGGER = (
    r"\bh-?1-?b\b|\b(?:work|employment|immigration|no|require|need|valid)\s+visas?\b|"
    r"\bvisa\s+(?:sponsorship|status|support|requirements?|transfer|holders?)\b|\bwork\s+permits?\b"
)
VISA_WORDS = re.compile(_VISA_TRIGGER, _I)
SPONSOR_TRIGGER = re.compile(r"sponsor|" + _VISA_TRIGGER, _I)
# "sponsor" alone is ambiguous (events, executive sponsors); require work-authorisation context nearby.
WORKAUTH_CTX = re.compile(
    r"visa|immigration|work\s+authori|authori[sz]ed\s+to\s+work|authori[sz]ation|h-?1-?b|\bopt\b|green\s*card|"
    r"permanent\s+resident|\bcitizen|work\s+permit|legally|eligible\s+to\s+work|right\s+to\s+work|"
    r"employment\s+eligibility|relocat|foreign", _I)

# --------------------------------------------------------------------------------------
# Citizenship, US person
# --------------------------------------------------------------------------------------

US_CITIZEN_RE = re.compile(
    r"(?:(?<!non-)(?<!non )\bu\.?s\.?a?\.?|\bunited\s+states(?:\s+of\s+america)?|\bamerican)\s+(?:citizens?|citizenship)\b|"
    r"\bcitizens?\s+of\s+(?:the\s+)?(?:u\.?s\.?a?|united\s+states|america)\b", _I)
BARE_CITIZEN_RE = re.compile(r"\bcitizens?\b|\bcitizenship\b", _I)
US_PERSON_ALT_RE = re.compile(
    r"\b(?:citizens?|citizenship)\b[^.;]{0,40}?\b(?:permanent\s+resident|green\s*card|lpr\b|protected\s+individual|"
    r"asylee|refugee)|"
    r"\b(?:permanent\s+resident|green\s*card\s+holder|lawful\s+permanent)\w*[^.;]{0,40}?\bcitizen", _I)
US_PERSON_TERM_RE = re.compile(
    r"\bu\.?s\.?\s+persons?\b|\bitar\b|\bexport[\s-]control\w*|\bexport\s+administration\b|"
    r"\binternational\s+traffic\s+in\s+arms\b|\bexport[\s-]restricted\b", _I)
EAR_RE = re.compile(r"\bEAR\b")  # case-sensitive on purpose
# After "US citizen": "or authorized to work", "or green card" ... means it is not citizen-only.
CITIZEN_OR_TAIL = re.compile(
    r"^\W*(?:or|and/or|/)\s+(?:an?\s+)?(?:lawful|legal|authori[sz]ed|eligible|have|holder|green|permanent|national|"
    r"asylee|refugee|us\b|u\.s\.|work|valid|current|security|clearance)", _I)
CITIZEN_ANY = re.compile(
    r"\bcitizen|\bu\.?s\.?\s+persons?\b|\bitar\b|\bexport[\s-]control|\bexport\s+administration\b|"
    r"\binternational\s+traffic\s+in\s+arms\b|\bexport[\s-]restricted\b|green\s*card|permanent\s+resident|"
    r"protected\s+individual|(?-i:\bEAR\b)", _I)

# --------------------------------------------------------------------------------------
# Security clearance
# --------------------------------------------------------------------------------------

CLEARANCE_TRIGGER = re.compile(
    r"\bclearances?\b|\bts\s*/\s*sci\b|\bts-sci\b|\btop[\s-]secret\b|"
    r"\b(?:active|current|interim|valid|existing|dod)\s+secret\b(?!\s+(?:key|keys|manag\w*|store|stores|sauce|"
    r"rotation|scanning|vault|detection|token|tokens|material))|"
    r"\bsecret\s+(?:level|security|facility)|\bpublic\s+trust\b|\bpolygraph\b|\bsci\s+(?:eligib\w*|access|clearance)",
    _I)
CLEARANCE_NON_SECURITY = re.compile(
    r"\b(?:customs|cargo|credit|inventory|site|ground|code|legal|visa|medical|ethics|regulatory|compliance)\s+"
    r"clearances?\b|\bclearance\s+(?:sale|rack|items?)\b", _I)
CLEARANCE_NEG = re.compile(
    r"\b(?:no|without)\s+(?:an?\s+|the\s+)?(?:active\s+|current\s+)?(?:security\s+)?clearance|"
    r"\bclearances?\s+(?:(?:is|are)\s+)?(?:(?:not|n't)\s+(?:strictly\s+)?(?:a\s+|an\s+)?(?:required|requirement|needed|"
    r"necessary|mandatory)|unnecessary)|\bclearances?(?:\s+(?:is|are))?n't\s+(?:a\s+)?(?:required|requirement|needed|"
    r"necessary|mandatory)|"
    r"(?:does\s+not|doesn't|do\s+not|don't|not)\s+(?:require|need)\s+(?:an?\s+|any\s+)?(?:\w+\s+){0,2}?clearance",
    _I)
CLEARANCE_REQ_CUE = re.compile(
    r"\b(?:requires?|required|requirement|must|mandatory|need(?:s|ed)?|obtain\w*|eligib\w*|ability\s+to|"
    r"able\s+to|active|current|interim|valid|existing|hold(?:s|ing)?|possess\w*|maintain\w*|"
    r"in\s+good\s+standing|dod)\b", _I)
CLEARANCE_MUST = re.compile(r"\b(?:must|mandatory|requires?|required)\b", _I)
NOT_REQUIRED = re.compile(
    r"(?:\b(?:not|never)|n't)\s+(?:strictly\s+)?(?:an?\s+)?(?:required|requirement|necessary|mandatory|needed)\b", _I)
# A "no/without clearance" sentence that goes on to make it a condition ("without clearance will not be considered").
CLEARANCE_NEG_BUT = re.compile(
    r"\b(?:will\s+not|won't|cannot|can't|can\s+not|not\s+be\s+(?:considered|eligible|hired)|not\s+eligible|"
    r"ineligible|unable|unqualified|disqualif\w*|rejected)\b", _I)

# --------------------------------------------------------------------------------------
# Job type and workplace
# --------------------------------------------------------------------------------------

TYPE_TERMS: dict[str, str] = {
    "contract_to_hire": r"contract[\s-]to[\s-](?:hire|perm\w*|permanent)|c2h|temp[\s-]to[\s-](?:hire|perm\w*|permanent)",
    "internship": r"internship|intern|co-?op",
    "part_time": r"part[\s-]?time",
    "full_time": r"full[\s-]?time",
    "contract": r"contract(?:or|ual)?|fixed[\s-]term(?:\s+contract)?|1099|w-?2\s+contract|"
                r"(?:\d+|one|two|three|six|nine|twelve)[\s-]months?\s+contract",
    "temporary": r"temporary|temp|seasonal",
}
WORKPLACE_TERMS: dict[str, str] = {
    "hybrid": r"hybrid(?!\s+(?:cloud|multi|infrastructure|environments?|app|search|retrieval|models?|vehicles?|"
              r"deployments?|networks?|identity|ai|quantum|integration|ci|systems?|architectures?|data|storage|"
              r"clusters?))(?:\s+(?:work|working|schedule|model|role|position|arrangement|setup|set-up|policy))?",
    "remote": r"(?:fully\s+|100\s*%\s+|completely\s+|entirely\s+)?remote(?:-first|-friendly)?(?:\s+work)?|"
              r"work\s+remotely|work\s+from\s+home|wfh|telecommut\w*",
    "onsite": r"on[\s-]?site|in[\s-]?office|in[\s-]person|office[\s-]based|on[\s-]premises?",
}

_STATED_PRE = (
    r"(?:(?:employment|job|position|work|role|contract|worker|hire|engagement)\s+"
    r"(?:type|status|model|arrangement|style|mode|location|schedule)|type|schedule|status|classification|"
    r"location|workplace|arrangement)\s*[:|\-\u2013\u2014]\s*[\w/&,'+() -]{0,30}?"
)
_STATED_LEAD = (
    r"(?:this\s+(?:is|will\s+be)|it\s+is|(?:the\s+|this\s+)?(?:role|position|job|opportunity|team)\s+(?:is|will\s+be)|"
    r"we\s+are\s+(?:hiring|seeking|looking\s+for)|we're\s+(?:hiring|seeking|looking\s+for)|seeking|hiring)"
    r"\s+(?:an?\s+)?(?:(?:paid|unpaid|permanent|regular|exempt|non-exempt|salaried|hourly|new|open|fully|"
    r"100%|primarily|entirely)\s+){0,2}"
)
_STATED_TRAIL = (
    r"\s+(?:position|role|job|opportunity|basis|assignment|engagement|employment|hire|schedule|arrangement)\b"
)


def _stated(term: str) -> re.Pattern[str]:
    """A phrase that states the arrangement (not a passing mention such as 'full-time employees')."""
    return re.compile(
        "|".join((
            r"(?:\b" + _STATED_PRE + r"(?:" + term + r")\b)",
            r"(?:\b" + _STATED_LEAD + r"(?:" + term + r")\b)",
            r"(?:\b(?:" + term + r")" + _STATED_TRAIL + r")",
        )), _I)


def _alone(term: str) -> re.Pattern[str]:
    """A short line that consists of nothing but the term (metadata lines such as 'Full-time')."""
    return re.compile(r"^\W*(?:" + term + r")\W*$", _I)


TYPE_STATED = {k: _stated(v) for k, v in TYPE_TERMS.items()}
TYPE_ALONE = {k: _alone(v) for k, v in TYPE_TERMS.items()}
WORKPLACE_STATED = {k: _stated(v) for k, v in WORKPLACE_TERMS.items()}
WORKPLACE_ALONE = {k: _alone(v) for k, v in WORKPLACE_TERMS.items()}
TYPE_WHOLE = {k: re.compile(r"^(?:" + v + r")$", _I) for k, v in TYPE_TERMS.items()}

# Title forms: "(Contract)", "- Part-Time", "Intern, Software Engineer", "(Remote)".
TITLE_TYPE_DELIMITED = re.compile(
    r"(?:[(\[|,/\u2013\u2014-]\s*)(?P<t>full[\s-]?time|part[\s-]?time|contract(?:or)?|temporary|temp|"
    r"intern(?:ship)?|co-?op|c2h|contract[\s-]to[\s-]hire|fixed[\s-]term)"
    r"(?=\s*(?:[)\]|,/\u2013\u2014]|$)|\s+-\s)", _I)
TITLE_INTERN = re.compile(r"\bintern(?:ship)?\b|\bco-?op\b", _I)
TITLE_WORKPLACE = re.compile(
    r"(?:^|[(\[|,/\u2013\u2014-]\s*)(?P<w>remote(?!\s+(?:sensing|patient|monitoring|access|desktop|support|control|diagnostics?|care|health|sensors?))"
    r"|hybrid(?!\s+(?:cloud|multi|infrastructure|environments?|app|search|retrieval|models?|vehicles?|deployments?|"
    r"networks?|identity|ai|quantum|integration|ci|systems?|architectures?|data|storage|clusters?))|on[\s-]?site)\b", _I)

# "in-office 3 days a week" / "3 days per week in the office"
OFFICE_DAYS_FWD = re.compile(
    r"\b(?:in[\s-]?office|on[\s-]?site|onsite|in[\s-]person|(?:in|at)\s+(?:the|our)\s+office)\b[^.;]{0,30}?"
    r"\b(?P<n>\d|one|two|three|four|five)\s+days?\b", _I)
OFFICE_DAYS_REV = re.compile(
    r"\b(?P<n>\d|one|two|three|four|five)\s+days?\s+(?:a|per|each|every)\s+week\s+(?:in|at|from)\s+"
    r"(?:the\s+|our\s+)?(?:office|on[\s-]?site)", _I)

# Alias tables for structured ATS hints (keys have every non-letter stripped).
EMPLOYMENT_HINT_KEYS: dict[str, str] = {
    **{t.replace("_", ""): t for t in EMPLOYMENT_TYPES if t != "other"},
    "intern": "internship", "temp": "temporary", "contractor": "contract", "c2h": "contract_to_hire",
    "seasonal": "temporary",
}
WORKPLACE_HINT_KEYS: dict[str, str] = {
    **{w.replace("_", ""): w for w in WORKPLACES},
    "inoffice": "onsite", "office": "onsite",
}

# --------------------------------------------------------------------------------------
# Excerpt triggers (which sentences matter for which unsure field)
# --------------------------------------------------------------------------------------

_YEARS_TRIGGER = re.compile(r"\b(?:years?|yrs?|yoe)\b", _I)
_SPONSOR_EXCERPT = re.compile(r"sponsor|authori[sz]ed\s+to\s+work|work\s+authori[sz]ation|" + _VISA_TRIGGER, _I)
_JOB_TYPE_TRIGGER = re.compile(
    r"\b(?:full|part)[\s-]?time\b|\bcontract\w*|\btemp(?:orary)?\b|\bintern(?:ship)?\b|\bseasonal\b|\bc2h\b|"
    r"fixed[\s-]term", _I)
_WORKPLACE_TRIGGER = re.compile(
    r"\bremote\w*|\bhybrid\b|\bon[\s-]?site\b|\bin[\s-]?office\b|\bin[\s-]person\b|work\s+from\s+home|\bwfh\b", _I)

FIELD_TRIGGERS: dict[str, re.Pattern[str]] = {
    "min_years": _YEARS_TRIGGER,
    "max_years": _YEARS_TRIGGER,
    "sponsorship": _SPONSOR_EXCERPT,
    "citizen_only": CITIZEN_ANY,
    "us_person_only": CITIZEN_ANY,
    "clearance": CLEARANCE_TRIGGER,
    "job_type": _JOB_TYPE_TRIGGER,
    "workplace": _WORKPLACE_TRIGGER,
}
