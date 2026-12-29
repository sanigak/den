"""Den TV station running order. DOC: den_tv#running-order"""
import json
from datetime import timedelta
from pathlib import Path
import re


def card(kind, label, title, detail="", **extra):
    return dict(kind=kind, label=label, title=title, detail=detail, **extra)


def short_date(day):
    return f"{day:%b} {day.day}"


MEAL_PHOTOS = json.loads(Path(__file__).with_name("tv_meal_photos.json").read_text(encoding="utf-8"))
# DOC: den_tv#dinner-photos
DISH_NAMES = [
    (r"\bpulled\b.*\bchick(?:en)?\b", "pulled-chicken"),
    (r"\bpulled\b.*\bpork\b", "pulled-pork"),
    (r"\bbarba(?:coa)?\b", "barbacoa"),
    (r"\bchipotle\b.*\bchick(?:en)?\b|\bchicken burrito bowls?\b", "chicken-bowl"),
    (r"\bbeef stew\b", "stew"),
    (r"\bbulgogi\b", "bulgogi"),
    (r"\bchicken parm(?:esan|igiana)?\b", "chicken-parm"),
    (r"\bchill?i(?: con carne)?$|\bchili con carne\b", "chili"),
    (r"\bsteak(?: dinner)?$", "steak"),
    (r"\bfish ?cakes? soup\b|\beomuk ?guk\b", "fish-soup"),
    (r"\bribs\b", "ribs"),
    (r"\bshrimp\b.*\bpasta\b", "shrimp-pasta"),
    (r"\btofu salad\b", "tofu"),
    (r"\bspicy chicken\b", "spicy-chicken"),
    (r"\bspicy pork\b", "spicy-pork"),
    (r"\btacos?\b", "taco"),
]


def dish_photos(name):
    words = re.sub(r"[^a-z0-9]+", " ", name.casefold()).strip()
    for pattern, key in DISH_NAMES:
        if re.search(pattern, words):
            return MEAL_PHOTOS.get(key, [])
    return []


def meal_board(today, data, rules):
    plan = {m["date"]: m for m in data.get("meals", [])}
    rows = []
    for offset in range(3):
        day = today + timedelta(days=offset)
        meal = plan.get(day.isoformat())
        name = "Plan unavailable"
        if meal is not None:
            name = "Night off" if meal["skip"] else meal["name"] or "Open dinner"
        prep = []
        for rule in rules:
            target = day + timedelta(days=rule["days_before"])
            future = plan.get(target.isoformat())
            if future and not future["skip"] and future["recipe"] == str(rule["recipe_id"]):
                prep.append(f"{rule['message'].strip()} · {future['name']} ({short_date(target)})")
        assigned = meal and not meal["skip"] and meal["recipe"]
        row = dict(date=day.isoformat(), name=name, prep=prep,
                   ingredients=meal["ingredients"] if assigned else [],
                   photos=dish_photos(name) if assigned else [])
        if row["photos"]:
            row["photo"] = row["photos"][0]
        rows.append(row)
    return card("meals", "Meal planner", "Three-day meal outlook", rows=rows, groceries=data.get("groceries"))


# DOC: den_tv#next-projects
def agenda(today, data):
    today = today.isoformat()
    dated, backlog = [], []
    for task in data["projects"]["tasks"]:
        due, start = task["due"], task["start"]
        future = [(day, label) for day, label in ((due, "Due"), (start, "Starts")) if day >= today]
        if future:
            day, label = min(future)
            dated.append(dict(task, date=day, status=label))
        elif due:
            backlog.append(dict(task, date=due, status="Overdue"))
        elif start:
            backlog.append(dict(task, date=start, status="Past start"))
        else:
            backlog.append(dict(task, date="", status="Unscheduled"))
    dated.sort(key=lambda t: (t["date"], -t["urgency"], t["name"].casefold()))
    backlog.sort(key=lambda t: (t["status"] != "Overdue", -t["urgency"]))
    rows = (dated + backlog)[:3]
    return card("project", "Household projects", "Next up" if dated else "Open projects",
                rows=rows, count=len(dated) + len(backlog), upcoming=len(dated),
                empty="No open projects.", offset=0)


def make_program(today, data, rules):
    return [meal_board(today, data, rules), agenda(today, data),
            card("cat", "Station break", "Chelsea"), card("cactus", "Station identification", "Cactus monitor")]
