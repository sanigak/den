"""DOC: shopping_list#aisle-rules"""
import re
import unicodedata


# Order also sets the walking order of the printed checklist.
AISLE_WORDS = {
    'Produce': (
        'apple apples banana bananas orange oranges lemon lemons lime limes pear pears peach peaches '
        'plum plums grapes berries blueberries strawberries raspberries blackberries pineapple mango '
        'mangoes melon watermelon kiwi avocado avocados tomato tomatoes potato potatoes carrot carrots '
        'broccoli cauliflower cabbage lettuce spinach kale arugula chard celery cucumber cucumbers '
        'zucchini squash pumpkin eggplant asparagus artichoke beets radish radishes onion onions '
        'scallions leeks shallot shallots garlic ginger mushroom mushrooms peppers cilantro parsley '
        'basil mint dill chives jalapeno jalapenos sprouts plantain plantains corn peas cherries cherry '
        'nectarine nectarines apricot apricots cantaloupe grapefruit pomegranate fig figs leek turnip '
        'turnips radicchio parsnip parsnips okra collards edamame jicama'
    ),
    'Bakery': (
        'bread loaf baguette sourdough brioche bagel bagels buns rolls croissant croissants muffin '
        'muffins pita naan ciabatta challah focaccia doughnut doughnuts donut donuts'
    ),
    'Meat & Seafood': (
        'beef steak steaks brisket chicken turkey pork lamb veal bacon prosciutto ham salami chorizo '
        'sausage sausages meatballs ribs kielbasa pancetta salmon tuna cod tilapia haddock trout '
        'shrimp prawns scallops clams mussels crab lobster fish anchovies sardines'
    ),
    'Dairy & Eggs': (
        'milk eggs egg cheese cheddar mozzarella parmesan feta brie ricotta gouda paneer halloumi '
        'yogurt yoghurt kefir skyr cream butter buttermilk creamer margarine'
    ),
    'Deli & Refrigerated': 'tofu tempeh seitan hummus kimchi coleslaw tzatziki guacamole ravioli tortellini',
    'Pantry': (
        'rice quinoa barley couscous farro oats oatmeal flour sugar yeast salt spice spices pepper '
        'paprika cumin coriander oregano thyme rosemary turmeric cinnamon nutmeg cardamom cayenne '
        'pasta spaghetti penne macaroni rigatoni linguine noodles ramen soba udon beans lentils '
        'chickpeas broth bouillon stock soup sauce salsa ketchup mustard mayonnaise mayo relish '
        'dressing vinegar oil honey syrup molasses jam jelly marmalade pickles olives tahini miso '
        'gochujang breadcrumbs cornstarch cereal granola cocoa tortilla tortillas nori polenta grits'
    ),
    'Snacks & Candy': (
        'chips crisps pretzels crackers popcorn nuts almonds peanuts cashews pecans pistachios '
        'walnuts raisins candy chocolate cookies gummies marshmallows jerky'
    ),
    'Beverages': (
        'water juice soda cola seltzer kombucha coffee tea lemonade smoothie smoothies '
        'beer wine cider lager ale espresso'
    ),
    'Frozen': 'frozen popsicle popsicles gelato sorbet',
    'Household': (
        'detergent soap bleach sponges sponge cleaner disinfectant foil batteries napkins '
        'tissues lightbulbs dishwashing dishwasher toothpicks'
    ),
    'Personal Care': (
        'shampoo conditioner deodorant toothpaste toothbrush toothbrushes floss razors tampons '
        'pads bodywash mouthwash lotion sunscreen bandages ibuprofen acetaminophen'
    ),
    'Baby & Pets': 'diapers nappies formula kibble litter catnip',
}
OTHER = 'Other'
AISLES = (*AISLE_WORDS, OTHER)

# Match compound products before their ingredients, then use individual words.
AISLE_PHRASES = {
    'Baby & Pets': 'baby food|baby formula|baby wipes|dog food|cat food|dog treats|cat treats|cat litter|puppy pads',
    'Household': (
        'paper towels|paper towel|toilet paper|trash bags|garbage bags|sandwich bags|dish soap|dish liquid|'
        'laundry pods|dryer sheets|plastic wrap|parchment paper|aluminum foil|coffee filters|paper plates|'
        'rubber gloves|food storage bags|baking paper|ice cube trays'
    ),
    'Personal Care': 'body wash|hand cream|shaving cream|lip balm|cotton swabs|cotton pads|bar soap',
    'Frozen': 'ice cream|ice cream bars|ice cream sandwiches|french fries|ice pops|ice cubes|tater tots|frozen yogurt',
    'Bakery': (
        'garlic bread|banana bread|potato bread|milk bread|hamburger buns|hot dog buns|dinner rolls|'
        'english muffins|english muffin|pita bread|baguette rolls'
    ),
    'Pantry': (
        'peanut butter|almond butter|cashew butter|apple butter|coconut milk|coconut cream|cream of tartar|'
        'baking soda|baking powder|powdered sugar|brown sugar|chocolate chips|vanilla extract|sesame oil|'
        'olive oil|soy sauce|fish sauce|oyster sauce|hot sauce|pasta sauce|tomato paste|curry paste|'
        'tomato sauce|chicken broth|beef broth|bone broth|chicken stock|vegetable stock|fish stock|'
        'chili powder|onion powder|garlic powder|black pepper|red pepper flakes|peppercorns|'
        'sun dried tomatoes|evaporated milk|condensed milk|dried basil|dried parsley|dried dill|'
        'ground ginger|ground cumin|ground cinnamon|dried oregano|dried rosemary|dried thyme|'
        'bread flour|rice flour|bread crumbs|panko|egg noodles|rice noodles|maple syrup|kidney beans'
    ),
    'Dairy & Eggs': (
        'sour cream|heavy cream|whipping cream|cream cheese|cottage cheese|half and half|'
        'almond milk|oat milk|soy milk|egg whites|egg substitute'
    ),
    'Deli & Refrigerated': 'potato salad|pasta salad|chicken salad|egg salad|lunch meat|deli meat|rotisserie chicken',
    'Meat & Seafood': 'ground beef|ground turkey|pork chops|chicken breast|chicken thighs|hot dogs|italian sausage',
    'Produce': (
        'bell pepper|bell peppers|green pepper|red pepper|sweet potato|sweet potatoes|green beans|'
        'snap peas|snow peas|green onions|bok choy|brussels sprouts|fresh thyme|fresh rosemary|'
        'fresh oregano|fresh corn|corn on the cob|butternut squash|spaghetti squash|cherry tomatoes'
    ),
    'Snacks & Candy': (
        'potato chips|tortilla chips|corn chips|pita chips|rice cakes|granola bars|protein bars|'
        'trail mix|fruit snacks|peanut butter cups|chocolate bar|beef jerky'
    ),
    'Beverages': 'orange juice|apple juice|tomato juice|coconut water|sparkling water|iced tea|root beer|hot chocolate',
}


def _tokens(text):
    folded = unicodedata.normalize('NFKD', text.casefold())
    return re.findall(r'[^\W\d_]+', ''.join(c for c in folded if not unicodedata.combining(c)))


WORDS = {word: aisle for aisle, words in AISLE_WORDS.items() for word in words.split()}
PHRASES = {tuple(phrase.split()): aisle for aisle, phrases in AISLE_PHRASES.items()
           for phrase in phrases.split('|')}
PHRASE_LENGTHS = sorted({len(phrase) for phrase in PHRASES}, reverse=True)
CANNED_FOODS = {'tomato', 'tomatoes', 'corn', 'beans', 'peas', 'chickpeas', 'peaches', 'pumpkin',
                'pineapple', 'fruit', 'tuna', 'salmon', 'sardines', 'soup', 'clams', 'mushrooms'}


def rule_category(text):
    words = _tokens(text)
    if 'frozen' in words:
        return 'Frozen'
    if {'canned', 'tinned', 'can', 'cans', 'tin', 'tins'}.intersection(words) and CANNED_FOODS.intersection(words):
        if {'cat', 'dog'}.intersection(words) and 'food' in words:
            return 'Baby & Pets'
        return 'Pantry'
    for length in PHRASE_LENGTHS:
        for end in range(len(words), length - 1, -1):
            category = PHRASES.get(tuple(words[end - length:end]))
            if category:
                return category
    return next((WORDS[word] for word in reversed(words) if word in WORDS), None)


def legacy_category(content):
    # Historical planner rows appended the recipe title in parentheses.
    ingredient, marker, note = content.partition(' (')
    if not marker or not note.endswith(')'):
        return rule_category(content) or OTHER
    if note[:-1].strip().casefold() in ('frozen', 'canned', 'tinned', 'fresh', 'dried'):
        return rule_category(note[:-1] + ' ' + ingredient) or OTHER
    return rule_category(ingredient) or OTHER
