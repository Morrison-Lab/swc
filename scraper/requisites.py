"""Prerequisites and corequisites for the explorer, from data/raw/requisites.json.

scrape.py stores Banner's rows as it shows them, with subjects by name
("Computer Science"); build.py calls add_requisites() to turn them into
course IDs ("CSCI 145") wherever the subject and course are known, and to
record, for each course, the courses whose prerequisites name it, under any
of the codes the course is cross-listed as.
"""

from __future__ import annotations

from collections import defaultdict


def add_requisites(courses: dict[str, dict], reqs: dict[str, dict]) -> None:
    """Set pre, preTerm, co and requiredBy on every course record, and
    preChecked, the day Banner gave them, where scrape.py recorded it.

    Run crosslist.link_courses() first: merge_twins() reads its groups.

    pre is a list of terms in Banner's order, each
    {"op": "and" | "or" | "", "open": n, "close": n, "id" or "text", "grade"},
    where open and close count the parentheses around it; a term with
    neither id nor text only carries Banner's grouping. co is a list of
    {"id"} or {"text"}. A course Banner names that the explorer has no record
    of keeps its name as text.
    """
    names = defaultdict(set)  # subject name -> codes
    for c in courses.values():
        if c["subjDesc"]:
            names[c["subjDesc"].casefold()].add(c["subj"])
    # A name two subjects share can't be resolved; such references stay text.
    codes = {n: next(iter(s)) for n, s in names.items() if len(s) == 1}

    def ref(subject: str, num: str) -> dict:
        code = codes.get(subject.casefold())
        key = f"{code} {num}" if code else ""
        if key in courses:
            return {"id": key}
        return {"text": f"{code or subject} {num}".strip()}

    required_by = defaultdict(set)
    for key, c in courses.items():
        r = reqs.get(key) or {}
        c["preTerm"] = r.get("term", "")
        if r.get("fetched"):
            c["preChecked"] = r["fetched"]
        c["pre"], c["co"] = [], []
        for row in r.get("pre", []):
            if len(row) != 9:
                continue
            op, open_, test, score, subject, num, _level, grade, close = row
            if subject and num:
                item = ref(subject, num)
            elif test:
                # "Y" marks a pass/fail clearance rather than a score.
                item = {"text": f"{test}, score {score}" if score and score != "Y" else test}
            elif op or open_ or close:
                item = {}  # grouping only: Banner's and/or and parentheses
            else:
                continue
            item.update(op=op.lower(), open=open_.count("("), close=close.count(")"),
                        grade=grade)
            c["pre"].append(item)
            if "id" in item and item["id"] != key:
                required_by[item["id"]].add(key)
        for row in r.get("co", []):
            if len(row) >= 2 and row[0] and row[1]:
                c["co"].append(ref(row[0], row[1]))
    for key, c in courses.items():
        c["requiredBy"] = sorted(required_by.get(key, ()))
    merge_twins(courses)


def merge_twins(courses: dict[str, dict]) -> None:
    """Join the requisite links of the codes one course is cross-listed under.

    Banner often names only one code in a prerequisite, so without this a course that
    requires EECE 346 is missing from MATH 346, the same class. Codes that
    crosslist.py groups at one level are twins; a 400- and a 500-level code
    are not, since Banner does not take one for the other. Nor are codes
    where one requires another (none do today).

    A course with twins gets "twins" (every code, its own included, in the
    group's order), a requiredBy that covers all of them, and "requiredAs",
    which maps each course that does not name this code to the codes it does.
    """
    direct = {k: c["requiredBy"] for k, c in courses.items()}
    for key, c in courses.items():
        canon = c.get("canon", key)
        twins = [k for k in [canon, *courses[canon].get("same", [])]
                 if courses[k]["level"] == c["level"]]
        if len(twins) < 2 or any(t.get("id") in twins and t["id"] != k
                                 for k in twins for t in courses[k]["pre"]):
            continue
        c["twins"] = twins
        c["requiredBy"] = sorted({r for k in twins for r in direct[k]})
        c["requiredAs"] = {r: [k for k in twins if r in direct[k]]
                           for r in c["requiredBy"] if r not in direct[key]}
