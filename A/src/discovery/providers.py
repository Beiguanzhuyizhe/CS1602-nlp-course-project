"""Provider adapters. OpenAlex URLs are built by the real PyAlex library."""
import os
from urllib.parse import quote
from pyalex import Authors, Works
from .transport import DiscoveryError

FIELDS = "title,year,publicationDate,citationCount,externalIds,authors,openAccessPdf,url"

class S2:
    name = "s2"
    base = "https://api.semanticscholar.org/graph/v1"
    def __init__(self, transport):
        self.http = transport
        self.pages = []

    def author(self, provider_id):
        return self.http.fetch(self.base + "/author/" + quote(provider_id), source=self.name,
                               params={"fields": "name,affiliations,homepage,paperCount,citationCount,externalIds"})

    def search_authors(self, name):
        d, p = self.http.fetch(self.base + "/author/search", params={"query": name, "limit": 20,
                               "fields": "name,affiliations,homepage,externalIds"}, source=self.name)
        return [(x, p) for x in d.get("data", [])]

    def _pages(self, path, limit, fields, edge=False):
        result, offset, complete = [], 0, False
        while len(result) < limit:
            n = min(100, limit-len(result))
            d, p = self.http.fetch(self.base + path, source=self.name,
                                   params={"fields": fields, "offset": offset, "limit": n})
            rows = d.get("data", [])
            result += [((x.get("citingPaper") or {}) if edge else x, p, x) for x in rows]
            nxt = d.get("next")
            if nxt is None or not rows:
                complete = True
                break
            if int(nxt) <= offset:
                raise DiscoveryError("Non-advancing S2 page offset")
            offset = int(nxt)
        self.pages.append({"path": path, "retrieved_rows": len(result), "complete": complete,
                           "limit": limit, "provider_order": "unspecified"})
        return result

    def works(self, author_id, limit):
        return self._pages("/author/" + quote(author_id) + "/papers", limit, FIELDS)

    def citations(self, paper_id, limit):
        return self._pages("/paper/" + quote(paper_id) + "/citations", limit,
                           ",".join("citingPaper." + f for f in FIELDS.split(",")), True)

class OpenAlex:
    name = "openalex"
    def __init__(self, transport):
        self.http = transport
        self.pages = []

    def search_authors(self, name):
        d, p = self.http.fetch(Authors().search(name).url, params={"per-page": 20}, source=self.name)
        return [(x, p) for x in d.get("results", [])]

    def author(self, provider_id):
        return self.http.fetch("https://api.openalex.org/authors/" + provider_id, source=self.name)

    def _pages(self, query, limit):
        result, cursor, complete, total = [], "*", False, None
        page, pagination = 1, "cursor"
        page_size = min(200, limit)
        while len(result) < limit:
            params = {"per-page": page_size, "page": page} if pagination == "page" else {
                "per-page": min(200, limit-len(result)), "cursor": cursor}
            try:
                d, p = self.http.fetch(query.url, source=self.name, params=params)
            except DiscoveryError as exc:
                denied = str(exc).startswith("HTTP 401 ")
                replay_miss = getattr(self.http, "offline", False) and str(exc).startswith("Offline cache miss:")
                if (pagination == "cursor" and limit <= 10000
                        and (replay_miss or (denied and not os.getenv("OPENALEX_API_KEY")))):
                    pagination, page, result = "page", 1, []
                    continue
                raise
            rows = d.get("results", [])
            result += [(x, p, x) for x in rows[:limit-len(result)]]
            total = d.get("meta", {}).get("count")
            if pagination == "page":
                if len(rows) < page_size or (total is not None and len(result) >= total):
                    complete = True
                    break
                page += 1
                continue
            nxt = d.get("meta", {}).get("next_cursor")
            if not nxt or not rows or (total is not None and len(result) >= total):
                complete = True
                break
            if nxt == cursor:
                raise DiscoveryError("Non-advancing OpenAlex cursor")
            cursor = nxt
        self.pages.append({"url": query.url, "retrieved_rows": len(result), "reported_total": total,
                           "complete": complete, "limit": limit, "pagination": pagination,
                           "provider_order": "cited_by_count_desc"})
        return result

    def works(self, author_id, limit):
        return self._pages(Works().filter(authorships={"author": {"id": author_id}})
                           .sort(cited_by_count="desc"), limit)

    def citations(self, paper_id, limit):
        # cites selects works whose reference list contains paper_id. NOT referenced_works.
        return self._pages(Works().filter(cites=paper_id).sort(cited_by_count="desc"), limit)
