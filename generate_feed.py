import os, re, json
from urllib.parse import urljoin, urlsplit
from email.utils import format_datetime
from datetime import datetime, timezone
from pathlib import Path
import xml.etree.ElementTree as ET
from playwright.sync_api import sync_playwright

BASE = "https://eliteperformanceprotocol.com"
BLOG = BASE + "/elite-performance-blog"
PREFIX = "/elite-performance-blog/f/"
SEED = BLOG + "/f/tired-of-starting-over-rebuild-muscle-and-discipline"
def canonical(url):
    p = urlsplit(urljoin(BLOG, url))
    if p.hostname not in ("eliteperformanceprotocol.com", "www.eliteperformanceprotocol.com") or not p.path.startswith(PREFIX):
        return None
    return BASE + p.path.rstrip("/")
def discover(page):
    page.goto(BLOG, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(5000)
    found = set()
    for _ in range(20):
        found.update(filter(None, map(canonical, page.locator("a[href]").evaluate_all("(els) => els.map(e => e.href)"))))
        more = page.get_by_role("button", name=re.compile("load more|show more|more posts|next", re.I))
        if not more.count() or not more.first.is_visible(): break
        more.first.click(timeout=5000)
        page.wait_for_timeout(2000)
    if not found:
        raise RuntimeError("No article links discovered; refusing to publish an incomplete feed")
    return found | {SEED}
def metadata(page, url):
    response = page.goto(url, wait_until="domcontentloaded", timeout=60000)
    if not response or response.status >= 400: raise RuntimeError("Article unavailable: " + url)
    page.wait_for_timeout(1500)
    def meta(key):
        return page.locator('meta[property="'+key+'"],meta[name="'+key+'"]').first.get_attribute("content") if page.locator('meta[property="'+key+'"],meta[name="'+key+'"]').count() else None
    title = meta("og:title") or page.title()
    desc = meta("og:description") or meta("description") or ""
    date = meta("article:published_time")
    for raw in page.locator('script[type="application/ld+json"]').all_text_contents():
        try:
            obj=json.loads(raw)
            nodes=obj if isinstance(obj,list) else obj.get("@graph",[obj])
            for node in nodes:
                if isinstance(node,dict) and any(t in str(node.get("@type","")) for t in ("Article","BlogPosting")):
                    title=node.get("headline") or title
                    desc=node.get("description") or desc
                    date=node.get("datePublished") or date
        except (ValueError,TypeError): pass
    if not title or not desc: raise RuntimeError("Missing article metadata: "+url)
    item={"title":title,"link":url,"guid":url,"description":desc}
    if date:
        try:
            dt=datetime.fromisoformat(date.replace("Z","+00:00"))
            if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
            item["pubDate"]=format_datetime(dt)
        except ValueError: pass
    return item
def main():
    with sync_playwright() as p:
        browser=p.chromium.launch()
        page=browser.new_page()
        urls=discover(page)
        items=[metadata(page,url) for url in sorted(urls)]
        browser.close()
    root=ET.Element("rss",version="2.0")
    channel=ET.SubElement(root,"channel")
    for k,v in {"title":"Elite Performance Blog","link":BLOG,"description":"Training and nutrition insights from Elite Performance Protocol","language":"en-us"}.items(): ET.SubElement(channel,k).text=v
    for item in items:
        el=ET.SubElement(channel,"item")
        for k,v in item.items(): ET.SubElement(el,k).text=v
    out=Path("public/feed.xml")
    out.parent.mkdir(exist_ok=True)
    ET.ElementTree(root).write(out,encoding="utf-8",xml_declaration=True)
    ET.parse(out)
    print(f"Generated {len(items)} articles")
if __name__=="__main__": main()
