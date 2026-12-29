"""DOC: shopping_list#aisle-rules"""
from collections import defaultdict
from functools import lru_cache
import re
import unicodedata

from . import grocery_rules_v1 as v1
from .grocery_rules_v1 import AISLES, OTHER, legacy_category


# Product nouns work across brands, quantities, preparation styles, and flavours.
EXTRA_WORDS = {
    'Produce': (
        'fruit vegetables berries herbs lemon grass lemongrass watercress arugula fennel rhubarb '
        'squash chayote kohlrabi escarole endive tomatillo daikon rutabaga kumquat lychee persimmon '
        'clementine mandarin tangerine pomelo passionfruit papaya dragonfruit currants cranberries '
        'blackcurrants gooseberries guava boysenberries watermelon honeydew yam cassava taro beetroot '
        'chilli poblano serrano habanero capsicum aubergine courgette rocket silverbeet broccolini '
        'enoki shiitake cremini portobello maitake oysterling microgreens romaine iceberg radicchio '
        'dandelion leaves tarragon marjoram chervil chives napa frisee coconut'
    ),
    'Bakery': (
        'cornbread flatbread focaccia lavash roti chapati paratha pumpernickel baguettes '
        'babka panettone scone crumpet danish profiterole eclair cake cupcake cheesecake '
        'brownie bun roll breadsticks'
    ),
    'Meat & Seafood': (
        'meat poultry seafood pork belly chuck sirloin tenderloin ribeye striploin oxtail shank '
        'drumstick pancetta andouille bratwurst bresaola cutlet venison bison duck quail '
        'bulgogi pollock pollack halibut bass flounder grouper swordfish snapper catfish '
        'herring mackerel monkfish bonito squid calamari octopus crawfish crayfish langoustine oysters'
    ),
    'Dairy & Eggs': (
        'mascarpone neufchatel havarti gruyere monterey provolone manchego pecorino fontina asiago '
        'gorgonzola burrata camembert emmental stilton labneh quark ghee eggnog'
    ),
    'Deli & Refrigerated': (
        'pepperoni soppressata mortadella pastrami charcuterie dip tapenade tabbouleh '
        'banchan sauerkraut falafel tortelloni'
    ),
    'Pantry': (
        'seasoning spice herb extract essence zest marinade rub chutney preserve marmalade pesto '
        'sriracha harissa sambal tamari ponzu passata gochugaru furikake chili chilli dashi '
        'bulgur millet buckwheat amaranth freekeh orzo fusilli farfalle fettuccine vermicelli '
        'tagliatelle bucatini cannelloni roux arrowroot tapioca pectin gelatin semolina polenta '
        'cornmeal shortening treacle agave sprinkles lentil legume sultana seeds seed '
        'nutmeg allspice sumac saffron fenugreek sage paprika peppercorn cloves caraway '
        'mace zaatar berbere anise cajun bouillon gherkins capers giardiniera croutons stuffing '
        'worcestershire rouille noodles pappardelle topping gnocchi gravy'
    ),
    'Snacks & Candy': (
        'licorice liquorice caramel toffee nougat taffy lollipop bonbon shortbread biscotti '
        'pistachio hazelnut macadamia peanut cashew pecan walnut cracker chip crisp cookie '
        'gummy gum praline snack'
    ),
    'Beverages': (
        'sake soju rum gin mezcal tequila whiskey whisky bourbon vodka prosecco vermouth champagne '
        'merlot chardonnay pilsner stout sangria matcha tisane oolong rooibos cappuccino latte '
        'soda tonic cordial chai limoncello'
    ),
    'Frozen': 'dumpling gyoza potsticker pierogi popsicle sorbet sherbet granita',
    'Household': (
        'cleanser degreaser softener dishcloth scourer dustpan mop broom duster disinfectant '
        'lightbulb scrubber dishwashing dishwasher dishsoap cutlery firelighter tealight spoon spatula'
    ),
    'Personal Care': (
        'moisturizer moisturiser antiperspirant sunscreen toothpaste mouthwash loofah tweezers '
        'hairspray mascara eyeliner lipgloss lozenge gauze bandage tampon'
    ),
    'Baby & Pets': 'diaper nappy teether pacifier kibble birdseed catnip rawhide chewstick litter',
}

EXTRA_PHRASES = {
    'Produce': 'coleslaw mix|slaw mix|salad mix|salad greens|salad kit|stir fry veg|baby greens|snap bean|fresh herbs',
    'Bakery': 'sandwich thin|baguette roll|hot dog roll|cinnamon roll|bread roll|tea cake|coffee cake|french loaf',
    'Meat & Seafood': 'fish cake|crab cake|steak tartare|rock fish|dover sole|sea bass|ground chuck|ground round|rack of lamb|corned beef',
    'Dairy & Eggs': 'creme fraiche|clotted cream|curd cheese|half half|double cream|single cream|string cheese',
    'Deli & Refrigerated': (
        'pico de gallo|fresh salsa|deli counter|pimento cheese|french onion dip|spinach dip|'
        'baba ganoush|bean curd|summer sausage|fresh ravioli|fresh gnocchi|fresh pasta|cold cuts|lunch meat|'
        'sliced chicken breast|sliced turkey breast|deli turkey breast'
    ),
    'Pantry': (
        'taco packet|dried peas|split pea|water chestnut|bamboo shoot|corned beef hash|'
        'mashed potato flakes|marshmallow fluff|orange blossom water|rose water|flour tortilla|'
        'cranberry sauce|pepper flakes|chocolate morsels|baking chocolate|creamed corn|'
        'tomato puree|cooking wine|pearl barley|yeast flakes|instant potatoes|dried milk|'
        'crushed tomatoes|french fried onions|roasted garlic|stewed tomatoes|tomato concentrate|'
        'soy curls|tomato passata|cream of coconut|shredded coconut|desiccated coconut|coconut flakes|'
        'vanilla bean paste|hot cocoa powder|nutritional yeast|ice cream topping'
    ),
    'Snacks & Candy': (
        'nacho cheese|pork rind|jello cup|gelatin cup|fruit leather|snack mix|cheese puff|'
        'cheese straw|chocolate truffle|graham cracker|fruit roll up|cheese cracker'
    ),
    'Beverages': 'cold brew|ginger ale|club soda|tea bag|drink mix|protein shake|energy drink|sports drink',
    'Frozen': (
        'fish stick|fish finger|puff pastry|phyllo dough|filo pastry|phyllo pastry|filo dough|'
        'stuffed shells|hash browns|veggie burger|bean burger|ice pop|ice lolly|ice cream|ice cream cake|ice cube'
    ),
    'Household': (
        'kitchen gloves|cleaning gloves|washing up liquid|bin liner|cling film|bin bags|'
        'can opener|bottle opener|tea towel|oil diffuser|laundry liquid|laundry powder|'
        'washing soda|baking sheet|coffee grinder|coffee maker|food storage bag|freezer bag|'
        'air freshener|paper cup|paper filter|water filter|fabric softener|dishwasher tablet|dishwasher salt|'
        'light bulb|floor polish|shoe polish|ice pack|ice cream scoop|food container|storage container|soap flakes'
    ),
    'Personal Care': (
        'face wash|hand wash|face cream|body butter|bubble bath|shower gel|dry shampoo|'
        'contact solution|contact lens solution|hair gel|hair spray|baby aspirin|epsom salt|'
        'facial tissue|bath salt|bath bomb|hand soap|hand sanitizer|mineral sunscreen|cotton ball|ear plug'
    ),
    'Baby & Pets': (
        'pet food|litter tray|changing mat|swim diaper|nursing pad|baby shampoo|baby lotion|'
        'baby bath|baby cereal|training pants|teething ring|infant formula|baby oil|pet shampoo|dog shampoo'
    ),
}

# These describe product families, including combinations outside the validation list.
FAMILIES = (
    ('Pantry', 'peanut almond cashew pecan hazelnut pistachio sunflower pumpkin sesame soy', 'butter'),
    ('Pantry', 'cake pancake biscuit brownie muffin bread waffle stuffing cornbread', 'mix'),
    ('Pantry', 'corn bran oat wheat rye rice quinoa', 'flakes'),
    ('Pantry', 'beef chicken turkey fish vegetable seafood mushroom pork lamb', 'broth stock gravy'),
    ('Pantry', 'jarred', 'pepper peppers olives artichokes jalapenos mushrooms'),
    ('Pantry', 'lemon lime yuzu', 'juice'),
    ('Pantry', 'peach pear apricot pineapple', 'halves'),
    ('Pantry', 'powdered evaporated condensed dehydrated', 'milk'),
    ('Pantry', 'dried ground granulated powdered', 'basil oregano rosemary thyme onion garlic ginger sage turmeric'),
    ('Produce', 'fresh', 'basil sage oregano rosemary thyme coriander dill chervil parsley ginger turmeric'),
    ('Deli & Refrigerated', 'fresh refrigerated', 'gnocchi pasta ravioli tortellini'),
    ('Produce', 'bell sweet poblano jalapeno serrano habanero', 'pepper peppers'),
    ('Snacks & Candy', 'dried', 'cranberry blueberry strawberry raspberry blackberry cherry mango apricot pineapple fig apple banana peach'),
    ('Snacks & Candy', 'pepperoni salami beef turkey snack', 'stick'),
    ('Snacks & Candy', 'protein granola cereal energy snack', 'bar'),
    ('Deli & Refrigerated', 'deli shaved sliced', 'ham turkey chicken beef salami'),
    ('Beverages', 'apple pineapple orange cranberry grape grapefruit pomegranate', 'juice'),
    ('Frozen', 'chicken vegetable shrimp pork beef soup', 'dumpling'),
    ('Household', 'latex rubber kitchen cleaning nitrile', 'glove'),
    ('Baby & Pets', 'dog puppy cat kitten pet bird rabbit hamster', 'food treat biscuit litter pellet'),
)

# Normalize shopper vocabulary without changing the item that gets saved.
ALIASES = {
    'mushies': 'mushrooms', 'scallion': 'green onion', 'garbanzo': 'chickpea',
    'chilli': 'chili', 'yoghourt': 'yogurt', 'yoghurt': 'yogurt', 'choc': 'chocolate',
    'mozz': 'mozzarella', 'veggies': 'vegetables', 'veggie': 'vegetable',
    'bbq': 'barbecue', 'phyllo': 'filo', 'chix': 'chicken', 'aubergines': 'eggplants',
    'panko': 'breadcrumbs', 'leaves': 'leaf', 'loaves': 'loaf', 'knives': 'knife', 'pierogies': 'pierogi',
}
QUALIFIERS = frozenset('fresh frozen refrigerated dried dry canned tinned jarred ground powdered condensed sliced grated shredded'.split())
SHELF_STABLE = frozenset({'canned', 'jarred', 'tinned'})
# Ordinary shopping words are exact-only. A unit or instruction cannot supply an aisle.
NO_CORRECTION = frozenset(
    'a an and any as at bag bags bar big bit blk box buy by can cans case count cup dozen each '
    'extra family fine for free from gallon get gift glass gram green hot if in inch jar jug jumbo '
    'keep kg large lb lbs light little long loose many medium more need new no non of on one only '
    'optional order organic other ounce oz pack packet pair pc per pick plain please pound quart '
    'refill regular ripe roll round set sheet sheets size small some store supermarket tall taste '
    'the this tin tins to tray trays tub two unit unsalted up very week whole wide with without '
    'white yellow black red blue pink zip note test item unknown sample cards paper clips '
    'office glue paint desk printer mug box tape blank mixed plus brand bunch bottle fresh '
    'bring find local great value trader joes chopped diced minced crushed peeled unsweetened '
    'fillet fillets filet filets skinless boneless bone skin thick cut cuts chunks pieces slices '
    'halved quartered seasoned lightly packed family bunches packs jumbo multipack '
    'pitted washed medium lean wild farmed smoked sliced unsalted grated shelled fl oz'.split()
)
STRETCHED_LETTERS = re.compile(r'(.)\1{2,}')
WORD_RE = re.compile(r'[^\W\d_]+')
NOTES_RE = re.compile(r'\(([^()]*)\)|\[([^\[\]]*)\]')
USAGE_NOTE = re.compile(r'\b(?:with|without|free from|for|served alongside|(?:packed )?in (?:spring water|brine|olive oil))\b', re.I)
VARIETY = re.compile(r'\s+(?:peanut butter|cookies and cream|salt and vinegar|sour cream and onion|cucumber melon|'
                     r'[\w-]+)\s+(?:flavou?r(?:ed)?|scent(?:ed)?)\s*$', re.I)
PACKAGE = re.compile(r'^\s*(?:[\d./¼½¾⅓⅔\s-]+|one |two |three |a |an )?(?:rolls?|bags?|packs?|packages?|'
                     r'bottles?|box(?:es)?|bunch(?:es)?|cartons?|cases?|loaves|jugs?|trays?|tubs?)\s+of\s+', re.I)


def _singular(word):
    if word == 'peppers':
        return word
    if word.endswith('ies') and len(word) > 4:
        return word[:-3] + 'y'
    if word.endswith(('ches', 'shes', 'sses', 'xes', 'zzes', 'toes')):
        return word[:-2]
    if word.endswith('s') and not word.endswith(('ss', 'us', 'is')) and len(word) > 3:
        return word[:-1]
    return word


def _words(text):
    folded = unicodedata.normalize('NFKD', text.casefold())
    return WORD_RE.findall(''.join(c for c in folded if not unicodedata.combining(c)))


def _key(text):
    return tuple(_singular(alias) for word in _words(text) for alias in ALIASES.get(word, word).split())


def _build_vocabulary():
    products = {}
    spelling = set()
    def add(text, aisle):
        products[_key(text)] = aisle
        spelling.update(_words(text))

    for aisle, words in v1.AISLE_WORDS.items():
        for word in (words + ' ' + EXTRA_WORDS[aisle]).split():
            add(word, aisle)
    for phrases in (v1.AISLE_PHRASES, EXTRA_PHRASES):
        for aisle, names in phrases.items():
            for name in names.split('|'):
                add(name, aisle)
    for aisle, modifiers, nouns in FAMILIES:
        for modifier in modifiers.split():
            for noun in nouns.split():
                add(f'{modifier} {noun}', aisle)
    spelling.update(QUALIFIERS | ALIASES.keys())
    return products, spelling


PRODUCTS, VOCABULARY = _build_vocabulary()
FORMS = {(modifier, _singular(noun)): aisle for aisle, modifiers, nouns in FAMILIES
         for modifier in modifiers.split() if modifier in QUALIFIERS for noun in nouns.split()}
LENGTHS = sorted({len(key) for key in PRODUCTS}, reverse=True)
CAN_CONTENTS = {_singular(word) for word in v1.CANNED_FOODS}


def _plural(word):
    if word.endswith('y') and len(word) > 1 and word[-2] not in 'aeiou':
        return word[:-1] + 'ies'
    if word.endswith(('ss', 'ch', 'sh', 'x', 'z', 'ato')):
        return word + 'es'
    return word + 's'


SPELLINGS = VOCABULARY | {_plural(word) for word in VOCABULARY if not word.endswith('s')}


def _deletions(word):
    return {word[:i] + word[i + 1:] for i in range(len(word))}


# Index dropped letters once. Probe a bounded number of neighbors per input token.
def _skeleton(word):
    return re.sub(r'(.)\1+', r'\1', re.sub('[aeiouy]', '', word))


def _spelling_index():
    index = defaultdict(set)
    consonants = defaultdict(set)
    for word in SPELLINGS:
        if len(word) >= 4:
            for fragment in _deletions(word):
                index[fragment].add(word)
        if len(word) >= 7:
            consonants[_skeleton(word)].add(word)
    return index, consonants


DELETIONS, CONSONANTS = _spelling_index()


@lru_cache(maxsize=2048)
def _candidates(word):
    if word in SPELLINGS or word in NO_CORRECTION or not 3 <= len(word) <= 24:
        return ()
    word = STRETCHED_LETTERS.sub(r'\1\1', word)
    if word in SPELLINGS:
        return (_key(word),)
    candidates = set(DELETIONS.get(word, ()))
    likely = {candidate for candidate in candidates if re.sub(r'(.)\1+', r'\1', candidate) == word}
    for i in range(len(word) - 1):
        swapped = word[:i] + word[i + 1] + word[i] + word[i + 2:]
        if swapped in SPELLINGS:
            likely.add(swapped)
    if likely:
        return tuple(sorted({_key(candidate) for candidate in likely}))
    if len(word) >= 5:
        for fragment in _deletions(word):
            if fragment in SPELLINGS:
                candidates.add(fragment)
            for candidate in DELETIONS.get(fragment, ()):
                if len(word) >= 6 and len(candidate) == len(word) and sum(a != b for a, b in zip(word, candidate)) == 1:
                    candidates.add(candidate)
    if not candidates and len(word) >= 7:
        backbone = _skeleton(word)
        if len(backbone) >= 3:
            candidates.update(w for w in CONSONANTS.get(backbone, ())
                              if w[:2] == word[:2] and w[-1] == word[-1] and abs(len(w) - len(word)) <= 1)
    return tuple(sorted({_key(candidate) for candidate in candidates}))


def _item_words(text):
    qualifiers = []
    def note(match):
        words = _words(match.group(1) or match.group(2) or '')
        if len(words) == 1 and words[0] in QUALIFIERS:
            qualifiers.extend(words)
        return ' '

    main = NOTES_RE.sub(note, text)
    name, _, details = USAGE_NOTE.split(main, maxsplit=1)[0].partition(',')
    if details.strip().casefold() in QUALIFIERS:
        qualifiers.append(details.strip().casefold())
    return qualifiers + _words(VARIETY.sub('', PACKAGE.sub('', name)))


def _product_keys(words):
    keys = [_key(word) for word in words]
    for i, word in enumerate(words):
        candidates = _candidates(word)
        if len(candidates) == 1 and len(word) >= 4:
            keys[i] = candidates[0]
        elif candidates:
            left = keys[i - 1] if i else ()
            right = keys[i + 1] if i + 1 < len(keys) else ()
            matches = {c for c in candidates if (left and left + c in PRODUCTS) or (right and c + right in PRODUCTS)}
            if len(matches) == 1:
                keys[i] = matches.pop()
            elif len(matches) > 1:
                return ()
    return tuple(token for key in keys for token in key)


def _product_category(keys):
    for end in range(len(keys), 0, -1):
        for length in LENGTHS:
            if length <= end:
                category = PRODUCTS.get(keys[end - length:end])
                if category:
                    for modifier in reversed(keys[:end - 1]):
                        prepared = FORMS.get((modifier, keys[end - 1]))
                        if prepared:
                            return prepared
                    return category
    return None


def rule_category(text):
    keys = _product_keys(_item_words(text))
    category = _product_category(keys)
    if category in {'Baby & Pets', 'Household', 'Personal Care'}:
        return category
    if 'frozen' in keys:
        return 'Frozen'
    if category and category != 'Beverages' and SHELF_STABLE.intersection(keys):
        return 'Pantry'
    if {'can', 'tin'}.intersection(keys) and CAN_CONTENTS.intersection(keys) and category != 'Beverages':
        return 'Pantry'
    return category
