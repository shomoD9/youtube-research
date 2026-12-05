"""Classify titles for the search and channel reports in analysis.py.

ytr.py loads an optional taxonomy file before dispatching either analysis.
The defaults reproduce Storytell's character-essay research categories.
"""

import json
import re

MEDIA = {
    "anime": (
        r"naruto|sasuke|itachi|one piece|luffy|zoro|jujutsu|jjk|gojo|sukuna|geto|yuji|"
        r"berserk|guts|griffith|evangelion|shinji|attack on titan|\baot\b|eren|levi|"
        r"death note|light yagami|\bmonster\b|johan|vinland|thorfinn|fullmetal|\bfma\b|"
        r"edward elric|chainsaw|denji|makima|hunter x hunter|hxh|gon\b|killua|dragon ball|"
        r"goku|vegeta|bleach|aizen|demon slayer|frieren|mob psycho|gurren|cowboy bebop|"
        r"spike spiegel|steins|code geass|lelouch|haikyu|blue lock|isagi|one punch|saitama|"
        r"my hero|\bmha\b|deku|bakugo|dabi|tokyo ghoul|kaneki|neon genesis|spy x|dandadan|"
        r"solo leveling|kaiju|anime|manga|shonen|shounen|madoka|nana\b|oshi no ko|pluto|"
        r"parasyte|ghost in the shell|akira\b|ergo proxy|serial experiments|lain|"
        r"psycho-pass|samurai champloo|kenshin|inuyasha|sailor|jojo|dio\b|kira yoshikage|"
        r"gintama|toradora|clannad|re:zero|subaru|konosuba|overlord|sao\b|sword art|"
        r"mushishi|monogatari|baki|kengan|hajime|ippo|slam dunk|kuroko|haikyuu|"
        r"tokyo revengers|chainsaw man|mob|reigen|avatar|aang|zuko|azula|iroh|korra|"
        r"zaheer|arcane|jinx|invincible|omni-man"
    ),
    "film": (
        r"joker|dark knight|batman begins|godfather|taxi driver|travis bickle|fight club|"
        r"tyler durden|american psycho|patrick bateman|nightcrawler|there will be blood|"
        r"no country|chigurh|oppenheimer|interstellar|\bdune\b|star wars|anakin|vader|darth|"
        r"lord of the rings|tolkien|gandalf|frodo|aragorn|gollum|sauron|harry potter|snape|"
        r"voldemort|marvel|thanos|loki|john wick|matrix|blade runner|shrek|pixar|disney|"
        r"hans landa|inglourious|tarantino|nolan|kubrick|scorsese|fincher|villeneuve|"
        r"parasite|whiplash|drive\b|ryan gosling|literally me|hannibal lecter|"
        r"silence of the lambs|the shining|jack torrance|the departed|goodfellas|scarface|"
        r"rocky|the batman|joaquin|heath ledger|pulp fiction|kill bill|the prestige|"
        r"memento|inception|alien\b|terminator|forrest gump|shawshank|gladiator|maximus|"
        r"titanic|barbie|pirates of the caribbean|jack sparrow|film|movie|cinema"
    ),
    "tv": (
        r"breaking bad|walter white|heisenberg|jesse pinkman|gus fring|better call saul|"
        r"saul goodman|jimmy mcgill|kim wexler|sopranos|tony soprano|mad men|don draper|"
        r"succession|logan roy|kendall|game of thrones|house of the dragon|tyrion|cersei|"
        r"jon snow|daenerys|littlefinger|the boys|homelander|butcher|soldier boy|severance|"
        r"the office|michael scott|dwight|bojack|rick and morty|rick sanchez|true detective|"
        r"rust cohle|peaky blinders|tommy shelby|dexter|mr\.? robot|the wire|westworld|"
        r"fleabag|stranger things|vecna|house of cards|frank underwood|house\b|"
        r"gregory house|sherlock|the bear|shogun|lost\b|twin peaks|seinfeld|always sunny|"
        r"dennis reynolds|friends\b|how i met|ted mosby|the walking dead|negan|rick grimes|"
        r"euphoria|yellowstone|ozark|black mirror|squid game|wednesday|tv show|series|sitcom|hbo"
    ),
    "literature": (
        r"dostoevsky|raskolnikov|crime and punishment|notes from underground|karamazov|"
        r"kafka|camus|meursault|the stranger|gatsby|hamlet|macbeth|shakespeare|othello|"
        r"iago|king lear|moby dick|ahab|frankenstein|dorian gray|1984|orwell|tolstoy|"
        r"anna karenina|nabokov|lolita|east of eden|steinbeck|of mice and men|"
        r"catcher in the rye|holden|jane eyre|pride and prejudice|darcy|wuthering heights|"
        r"heathcliff|great expectations|dickens|faust|dante|inferno|odyssey|odysseus|"
        r"iliad|achilles|beowulf|don quixote|blood meridian|judge holden|mccarthy|"
        r"stoner\b|the road\b|novel|book|literature|poem|greek myth|mythology"
    ),
    "games": (
        r"red dead|arthur morgan|dutch van der linde|god of war|kratos|last of us|joel\b|"
        r"ellie|elden ring|dark souls|bloodborne|sekiro|persona|metal gear|snake\b|nier|"
        r"2b\b|disco elysium|undertale|sans\b|zelda|link\b|witcher|geralt|cyberpunk|"
        r"johnny silverhand|bioshock|andrew ryan|hollow knight|mass effect|final fantasy|"
        r"sephiroth|cloud strife|kingdom hearts|half-life|portal|glados|devil may cry|"
        r"vergil|dante\b|resident evil|silent hill|spec ops|halo|master chief|skyrim|"
        r"fallout|baldur|astarion|hades|celeste|outer wilds|minecraft|fortnite|gta|trevor|"
        r"kreia|kotor|video game|gaming|game\b"
    ),
    "superhero": (
        r"batman|superman|spider-?man|peter parker|joker|harley|wonder woman|x-men|"
        r"magneto|professor x|wolverine|deadpool|iron man|tony stark|captain america|"
        r"avengers|dc\b|marvel|owlman|batman who laughs|watchmen|rorschach|ozymandias|"
        r"dr\.? manhattan|comic"
    ),
}
ORDER = ["anime", "games", "literature", "tv", "superhero", "film"]
FRAMING = [
    ("philosophy", r"philosoph|nietzsche|existential|absurd|stoic|camus|kierkegaard|metaphys|"
                   r"nihilis|jung|meaning of"),
    ("psychology", r"psycholog|mind of|mental|trauma|narciss|psychopath|sociopath|manipulat|"
                   r"personality|therapist|therapy"),
    ("villain/evil", r"analyzing evil|villain|evil|monster|darkest|most terrifying|chilling|antagonist"),
    ("tragedy/fall", r"tragedy|tragic|downfall|fall of|becomes evil|corrupt"),
    ("craft/writing", r"how to write|writing|written|character design|character arc|arc\b|introduction"),
    ("self/identity", r"lesson|mindset|teach|self|discipline|life|you\b|your\b|men love|literally me|masculin"),
    ("superlative/ranking", r"greatest|best|perfect|goat|most|worst|overrated|underrated|ranking|ranked"),
    ("why/how analysis", r"why|how|what|genius|secret|truth|explained|analysis|understand"),
]


class Taxonomy:
    """Compile medium and framing rules in their first-match order."""

    def __init__(self, media, order, framing):
        """Apply whole-word boundaries to every medium alternative."""
        self.media_rules = [
            (name, re.compile(r"\b(?:" + media[name] + r")(?:'s|s|es)?\b", re.IGNORECASE))
            for name in order
        ]
        self.framing_rules = [(name, re.compile(pattern, re.IGNORECASE)) for name, pattern in framing]

    def medium(self, title):
        """Return the first matching medium, with other as the fallback."""
        return next((name for name, pattern in self.media_rules if pattern.search(title)), "other")

    def framing(self, title):
        """Return the first matching framing, with other as the fallback."""
        return next((name for name, pattern in self.framing_rules if pattern.search(title)), "other")


DEFAULT = Taxonomy(MEDIA, ORDER, FRAMING)
medium = DEFAULT.medium
framing = DEFAULT.framing


def load_taxonomy(path):
    """Load a replacement taxonomy or return the shared defaults."""
    if path is None:
        return DEFAULT
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        media, order, framing = data["media"], data["order"], data["framing"]
        if (
            not isinstance(media, dict)
            or not all(isinstance(pattern, str) for pattern in media.values())
            or not isinstance(order, list)
            or not all(isinstance(name, str) and name in media for name in order)
            or not isinstance(framing, list)
            or not all(isinstance(rule, list) and len(rule) == 2
                       and all(isinstance(item, str) for item in rule) for rule in framing)
        ):
            raise ValueError("expected media regexes, ordered medium names, and framing pairs")
        return Taxonomy(media, order, framing)
    except (ValueError, TypeError, KeyError, re.error) as error:
        raise ValueError(f"invalid taxonomy in {path} ({error})") from error
