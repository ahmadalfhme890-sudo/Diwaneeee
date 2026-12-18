"""إضافة قصائد دفعة واحدة إلى data/library.json من ملف نصي.
الصيغة: كل قصيدة تبدأ بالأسطر @poet و@title و@cat و@source ثم الأبيات (سطر للصدر وسطر للعجز، وسطر فارغ بين البيتين)،
وتُفصل القصائد بسطر ====
مثال:  python tools/add_poems.py poems.txt
"""
import json, sys, os
path = os.path.join(os.path.dirname(__file__), "..", "data", "library.json")
lib = json.load(open(path, encoding="utf-8"))
ids = {p["id"] for p in lib["poets"]}
nxt = max(p["id"] for p in lib["poems"]) + 1
for block in open(sys.argv[1], encoding="utf-8").read().split("\n====")[0:]:
    block = block.strip()
    if not block:
        continue
    meta, lines = {}, block.split("\n")
    while lines and lines[0].startswith("@"):
        k, v = lines.pop(0)[1:].split(":", 1)
        meta[k.strip()] = v.strip()
    assert meta.get("poet") in ids, f"شاعر غير معروف: {meta.get('poet')}"
    cat = meta.get("cat", "الوجدانيات")
    if cat not in lib["categories"]:
        lib["categories"].append(cat)
    lib["poems"].append({"id": nxt, "poet": meta["poet"], "title": meta["title"], "cat": cat,
                         "mansub": meta.get("mansub") == "1", "verses": "\n".join(lines).strip(),
                         "source": meta.get("source", "")})
    nxt += 1
json.dump(lib, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("الإجمالي:", len(lib["poems"]), "قصيدة")