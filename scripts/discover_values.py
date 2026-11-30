import json
import glob
import collections
D = "/innings[]/overs[]/deliveries[]"
WANT = {
    "/info/season", "/info/event/stage", "/info/gender", "/info/match_type",
    "/info/team_type", "/info/toss/decision", "/info/outcome/result",
    "/info/outcome/method", "/info/overs", "/info/balls_per_over",
    D+"/wickets[]/kind",
    D+"/replacements/match[]/reason",
    D+"/replacements/role[]/reason", D+"/replacements/role[]/role",
    D+"/review/decision", D+"/review/type",
    "/innings[]/powerplays[]/type", "/innings[]/super_over",
}
vals = collections.defaultdict(collections.Counter)


def walk(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            p = f"{path}/{k}"
            if p in WANT and not isinstance(v, (dict, list)):
                vals[p][str(v)] += 1
            walk(v, p)
    elif isinstance(o, list):
        for v in o:
            walk(v, path + "[]")


for f in glob.glob("data/ipl_json/*.json"):
    walk(json.load(open(f, encoding="utf-8")))
with open("values.txt", "w", encoding="utf-8") as out:
    for p in sorted(vals):
        out.write(p + "\n")
        for v, n in vals[p].most_common():
            out.write(f"   {n}  {v}\n")
