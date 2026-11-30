import json, glob, collections
keys = collections.Counter()
def walk(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            keys[f"{path}/{k}"] += 1
            walk(v, f"{path}/{k}")
    elif isinstance(o, list):
        for v in o:
            walk(v, path + "[]")

files = glob.glob("data/ipl_json/*.json")
print("files found:", len(files))
for f in files:
    walk(json.load(open(f, encoding="utf-8")))

with open("keys.txt", "w", encoding="utf-8") as out:
    for k, n in sorted(keys.items()):
        out.write(f"{n} {k}\n")