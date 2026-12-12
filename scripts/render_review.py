"""Render queue.json into a readable Markdown file for review."""
import json, sys, datetime as dt
TITLES = {"pain": "Больная тема", "useful": "Польза", "promo": "Самореклама", "talk": "Общение", "spotlight": "Аромат", "meme": "Мем", "satire": "Сатира", "poll": "Опрос", "set": "Сет 10 мл", "hottake": "Мнение"}
DAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
q = json.load(open(sys.argv[1], encoding="utf-8"))
out = [f"# {sys.argv[3]}\n\nНомер поста нужен, чтобы сказать «поменяй 12» или «убери 20». Время польское.\n"]
day = None
for n, p in enumerate(q, 1):
    d = dt.datetime.fromisoformat(p["publish_at"])
    if d.date() != day:
        day = d.date(); out.append(f"\n## {DAYS[d.weekday()]} {d.day}.{d.month:02d}\n")
    imgs = p.get("images") or ([p["image"]] if p.get("image") else [])
    img = (" · фото: " + ", ".join(f"`{i.split('/')[-1]}`" for i in imgs)) if imgs else ""
    out.append(f"\n**{n}. {d:%H:%M} · {TITLES[p['rubric']]}**{img} ({len(p['text'])} симв.)\n\n")
    out.append("\n".join("> " + l if l else ">" for l in p["text"].split("\n")) + "\n")
open(sys.argv[2], "w", encoding="utf-8").write("".join(out))
