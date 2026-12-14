"""What Gemini is asked when it reads a recipe: schema, naming rules, meal categories."""

from .config import TAG_LANGUAGE
from .tags import MAX_CATEGORIES, category_list, known_tags, smart_tags, valid_categories

INGREDIENT_TAG_SCHEMA = {
    "type": "OBJECT",
    "properties": {"ingredient_tags": {"type": "ARRAY", "items": {"type": "STRING"}}},
    "required": ["ingredient_tags"],
}

NAMING_RULE = f"""a simple shopping name in {TAG_LANGUAGE}, starting with a capital letter, no amounts, units,
  brands or preparation words (raw, cubed, diced, boneless, skinless, fresh, grated, chopped, melted...), but keep the
  cut or kind of meat and fish and the kind of product, because it is what you buy
  (e.g. "2 st ägg, vispade" -> "Eggs", "300 g kycklingfilé" -> "Chicken breast", "2 lb boneless, skinless
  chicken breast, cubed" -> "Chicken breast", "boneless skinless chicken thighs" -> "Chicken thighs",
  "500 g nötfärs" -> "Ground beef", "1 dl vispgrädde" -> "Cream", "1 tsp smoked paprika" -> "Smoked paprika").
  Use "Chicken" alone only when the recipe doesn't say which part (e.g. "1 whole chicken", "cooked chicken").
  Use the plural for things you count (Eggs, Onions, Tomatoes, Chicken thighs) and the singular otherwise
  (Chicken breast, Rice, Flour, Milk)"""


def ingredient_rules(con):
    existing = known_tags(con, "ingredient")[:400]
    reuse = (
        (
            f"\n  Tags already in use. Reuse one of these ONLY when it is exactly the same food, written differently "
            f"(spelling, singular/plural or language: 'Egg' = 'Eggs', 'Grädde' = 'Cream'). A different kind or "
            f"variety always gets its own new tag: 'Pepper jack cheese' is NOT 'Cheddar cheese', 'American "
            f"cheese' is NOT 'Cheddar cheese', 'Brown sugar' is NOT 'Sugar', 'Chicken breast' is NOT 'Chicken' or "
            f"'Chicken thighs'.\n"
            f"  {', '.join(existing)}"
        )
        if existing
        else ""
    )
    return f"""- ingredient_tags: one tag for EVERY real ingredient line (never merge two different ingredients into one
  tag), as {NAMING_RULE}. Skip water, salt and black pepper. No duplicates.
  Ingredient tags are separate from meal categories: ALWAYS include the main ingredients (e.g. "Chicken breast",
  "Rice", "Ground beef", "Spaghetti") even when a similar word is also picked as a meal category. Before answering, check
  that every ingredient line except water, salt and black pepper has its tag.{reuse}"""


def category_fields(cats):
    """Schema fields and rules that make Gemini pick meal categories from your list."""
    item = {"type": "STRING", "enum": cats} if cats else {"type": "STRING"}
    fields = {
        "categories": {"type": "ARRAY", "items": item, "maxItems": MAX_CATEGORIES},
        "suggested_category": {"type": "STRING"},
    }
    rules = f"""- categories: pick 1-{MAX_CATEGORIES} meal categories from this list, written exactly as listed:
  {", ".join(cats) or "(the list is empty)"}
  Pick the main protein and/or the type of dish, e.g. a chicken pasta gets a pasta category and a
  chicken category. Use only one if one clearly covers it.
- suggested_category: empty string if the list fits. If NO category on the list fits well, suggest
  ONE short new category name in the same style as the list (e.g. "Lasagne", "Meatballs").
  Never suggest something that is already on the list or only reworded."""
    return fields, rules


def recipe_schema(cats):
    fields, _ = category_fields(cats)
    return {
        "type": "OBJECT",
        "properties": {
            "found": {"type": "BOOLEAN", "description": "True if the text contains a recipe"},
            "title": {"type": "STRING"},
            "portions": {"type": "INTEGER"},
            "ingredients": {"type": "ARRAY", "items": {"type": "STRING"}},
            "instructions": {"type": "ARRAY", "items": {"type": "STRING"}},
            "ingredient_tags": {"type": "ARRAY", "items": {"type": "STRING"}},
            **fields,
        },
        "required": [
            "found",
            "title",
            "portions",
            "ingredients",
            "instructions",
            "ingredient_tags",
            "categories",
            "suggested_category",
        ],
    }


def recipe_prompt(cats, text, ing_rules, video=False):
    source = (
        "You get a cooking video. Watch AND listen to it: ingredients and amounts are often only\n"
        "said out loud or shown as text on screen. Text from the video's page is below too, including\n"
        "the description and comments. A PINNED COMMENT or a comment BY THE UPLOADER often holds the\n"
        "full written recipe: trust it for amounts. Ignore viewers' suggestions and questions.\n"
        "Combine everything and pull out the recipe. Rules:"
        if video
        else "You read text taken from a recipe web page or a Facebook/YouTube video page\n"
        "(the description and, if present, a pinned comment or comments by the uploader, which\n"
        "often hold the full recipe; ignore viewers' suggestions and questions)\n"
        "and pull out the recipe. Rules:"
    )
    return f"""{source}
- ingredients: one item per entry, with amount and unit first when given (e.g. "200 g kycklingfilé").
  Keep the language the recipe is written or spoken in. Do not invent ingredients that are not there.
- instructions: the cooking steps in order, one step per entry, without step numbers.
- portions: number of servings; use 4 if the text does not say.
- title: a short recipe name.
{category_fields(cats)[1]}
{ing_rules}
- Ignore ads, comments, cookie notices, links and hashtags.
- If there is no recipe in the text, set found to false and leave the lists empty.

TEXT:
{text or "(no page text)"}"""


def tidy_result(con, result):
    """Keeps only categories that are on your list and drops suggestions that already exist."""
    result["categories"] = valid_categories(con, result.get("categories") or [], MAX_CATEGORIES)
    suggestion = (result.get("suggested_category") or "").strip()
    if suggestion.lower() in {c.lower() for c in category_list(con)}:
        suggestion = ""
    result["suggested_category"] = suggestion
    result["ingredient_tags"] = smart_tags(con, result.get("ingredient_tags") or [])
    return result


RETAG_SCHEMA_FIELDS = {"ingredient_tags": {"type": "ARRAY", "items": {"type": "STRING"}}}
