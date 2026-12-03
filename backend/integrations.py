import hashlib
import ipaddress
import json
import re
import socket
import time
from datetime import date, timedelta
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit

import httpx
import pymupdf

MAX_PDF = 10 * 1024 * 1024


class IntegrationError(ValueError):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def public_url(url):
    try:
        parts = urlsplit(url)
        if (parts.scheme != "https" or not parts.hostname or parts.username or
                parts.password or parts.port not in (443, None) or parts.fragment):
            raise ValueError
        addresses = socket.getaddrinfo(parts.hostname, 443, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise ValueError
    except (ValueError, OSError):
        raise IntegrationError("Informe uma URL HTTPS pública válida.", 400) from None
    return parts


def canvas_origin(url):
    parts = public_url(url)
    if parts.path not in ("", "/") or parts.query:
        raise IntegrationError("Informe somente o endereço base do Canvas.", 400)
    return "https://" + parts.hostname.lower()


def expiration(value, today=None):
    if not value:
        return "unknown"
    try:
        days = (date.fromisoformat(value) - (today or date.today())).days
    except ValueError:
        return "unknown"
    return "expired" if days < 0 else "soon" if days <= 7 else "valid"


class Canvas:
    # Token injection is isolated here so a future OAuth provider can supply it.
    def __init__(self, url, token, client=None):
        if not url or not token:
            raise IntegrationError("Configure o endereço e o token do Canvas.", 400)
        self.origin = canvas_origin(url)
        self.headers = {"Authorization": "Bearer " + token}
        self.client = client or httpx.Client(timeout=15, trust_env=False)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.client.close()

    def request(self, path, params=None):
        url = urljoin(self.origin + "/api/v1/", path)
        if not url.startswith(self.origin + "/api/v1/"):
            raise IntegrationError("O Canvas retornou uma URL de API fora da instituição.")
        try:
            response = self.client.get(url, params=params, headers=self.headers,
                                       follow_redirects=False)
            for attempt in range(2):
                if response.status_code not in (429, 503):
                    break
                retry = response.headers.get("Retry-After", "")
                time.sleep(min(3, int(retry)) if retry.isdigit() else attempt + 1)
                response = self.client.get(url, params=params, headers=self.headers,
                                           follow_redirects=False)
        except httpx.HTTPError:
            raise IntegrationError("Falha de rede ao acessar o Canvas.") from None
        code = response.status_code
        if code == 401:
            raise IntegrationError("O Canvas recusou o token. Verifique a validade ou substitua-o.", 401)
        if code in (403, 404):
            raise IntegrationError("Recurso indisponível para esta conta.", code)
        if code == 429:
            raise IntegrationError("Limite de requisições do Canvas atingido.", 429)
        if response.is_redirect:
            raise IntegrationError("A URL redirecionou para outra página. Use o endereço final exibido depois de entrar no Canvas.", 400)
        if not response.is_success:
            raise IntegrationError(f"O Canvas retornou HTTP {code}.")
        try:
            return response.json(), response.links.get("next", {}).get("url")
        except ValueError:
            raise IntegrationError("O Canvas retornou dados inesperados.") from None

    def pages(self, path, **params):
        results = []
        visited = set()
        params["per_page"] = 100
        while path:
            if path in visited or len(visited) >= 100:
                raise IntegrationError("A paginação do Canvas excedeu o limite local.")
            visited.add(path)
            data, path = self.request(path, params)
            if not isinstance(data, list):
                raise IntegrationError("O Canvas retornou uma lista inválida.")
            results.extend(data)
            params = None
        return results

    def profile(self):
        profile = self.request("users/self/profile")[0]
        if not isinstance(profile, dict) or not profile.get("id"):
            raise IntegrationError("O Canvas não retornou a identificação da conta. Confira o endereço institucional.")
        return profile

    def collect(self):
        profile = self.profile()
        courses = self.pages("courses", enrollment_type="student", enrollment_state="active")
        for course in courses:
            if not course.get("name") or course.get("access_restricted_by_date"):
                continue
            cid = int(course["id"])
            base = f"courses/{cid}"
            issues = {}

            def optional(label, get, default=None):
                try:
                    return get()
                except IntegrationError as error:
                    if error.status in (401, 429):
                        raise
                    issues[label] = str(error)
                    return default

            rows = optional("Avaliações", lambda: self.pages(base + "/assignments", **{"include[]": "submission"}))
            submissions = optional("Notas", lambda: self.pages(base + "/students/submissions"))
            scores = {str(row["assignment_id"]): row for row in submissions or []}
            assignments = None if rows is None else []
            for row in rows or []:
                entry = row.get("submission") or scores.get(str(row["id"]))
                assignments.append(dict(
                    id=str(row["id"]), name=row["name"], maximum=row.get("points_possible"),
                    grade=entry.get("score") if entry and not entry.get("excused") else None,
                    due=row.get("due_at"), group=row.get("assignment_group_id"),
                    omitted=bool(row.get("omit_from_final_grade") or (entry and entry.get("excused"))),
                ))

            groups = optional("Grupos", lambda: self.pages(base + "/assignment_groups"), [])
            outcome_groups = optional("Grupos de resultados de aprendizagem",
                                      lambda: self.pages(base + "/outcome_groups"), [])
            outcomes = {}
            for group in outcome_groups:
                gid = int(group["id"])
                links = optional("Resultados de aprendizagem",
                                 lambda: self.pages(f"{base}/outcome_groups/{gid}/outcomes"), [])
                for link in links:
                    outcome = link.get("outcome") or {}
                    if outcome.get("id") and outcome.get("title"):
                        outcomes[outcome["id"]] = outcome["title"]
            files = optional("Arquivos", lambda: self.pages(base + "/files"), [])
            pages = optional("Páginas", lambda: self.pages(base + "/pages"), [])
            modules = optional("Módulos", lambda: self.pages(base + "/modules", **{"include[]": "items"}), [])
            details = optional("Plano da disciplina", lambda: self.request(base, {"include[]": "syllabus_body"})[0], {})
            today = date.today()
            announcements = optional("Comunicados", lambda: self.pages(
                "announcements", **{"context_codes[]": f"course_{cid}"},
                start_date=(today - timedelta(days=180)).isoformat(),
                end_date=(today + timedelta(days=1)).isoformat()), [])
            docs = {}
            if details.get("syllabus_body"):
                docs["syllabus"] = dict(name="Plano da disciplina", kind="text", body=plain(details["syllabus_body"]))
            for file in files:
                name = file.get("display_name") or file.get("filename", "")
                if name.lower().endswith(".pdf") and candidate(name):
                    docs[f'file:{file["id"]}'] = dict(name=name, kind="file", ref=int(file["id"]))
            for page in pages:
                if candidate(page.get("title", "")) and page.get("url"):
                    docs[f'page:{page["url"]}'] = dict(name=page["title"], kind="page", ref=page["url"])
            for module in modules:
                items = module.get("items")
                if items is None and module.get("id") and module.get("items_count"):
                    items = optional("Itens de módulos", lambda: self.pages(base + f'/modules/{int(module["id"])}/items'), [])
                for item in items or []:
                    title = item.get("title", "")
                    if not (candidate(title) or candidate(module.get("name", ""))):
                        continue
                    if item.get("type") == "File" and item.get("content_id"):
                        docs.setdefault(f'file:{item["content_id"]}', dict(name=title, kind="file", ref=int(item["content_id"])))
                    if item.get("type") == "Page" and item.get("page_url"):
                        docs.setdefault(f'page:{item["page_url"]}', dict(name=title, kind="page", ref=item["page_url"]))
            for post in announcements:
                docs[f'post:{post["id"]}'] = dict(name=post.get("title", "Comunicado"),
                                                 kind="announcement", body=plain(post.get("message", "")),
                                                 date=post.get("posted_at"))
            yield cid, course["name"], dict(
                assignments=assignments, documents=docs, issues=issues,
                groups=[dict(id=g["id"], name=g["name"], weight=g.get("group_weight"),
                             rules=g.get("rules")) for g in groups],
                outcomes=list(outcomes.values()),
                modules=[m.get("name") for m in modules],
                weighted=details.get("apply_assignment_group_weights", course.get("apply_assignment_group_weights")),
                account=str(profile.get("id", "")),
            )

    def document(self, cid, doc):
        if "body" in doc:
            return {"Texto": doc["body"]}
        if doc["kind"] == "page":
            row, _ = self.request(f"courses/{cid}/pages/" + quote(doc["ref"], safe=""))
            return {"Página Canvas": plain(row.get("body", ""))}
        row, _ = self.request(f"courses/{cid}/files/{int(doc['ref'])}")
        url = row.get("url") or ""
        try:
            for _ in range(4):
                parts = public_url(url)
                headers = self.headers if parts.netloc == urlsplit(self.origin).netloc else {}
                with self.client.stream("GET", url, headers=headers, follow_redirects=False) as response:
                    if response.is_redirect:
                        url = urljoin(url, response.headers.get("Location", ""))
                        continue
                    if not response.is_success:
                        break
                    data = bytearray()
                    for chunk in response.iter_bytes():
                        data.extend(chunk)
                        if len(data) > MAX_PDF:
                            raise IntegrationError("O PDF excede 10 MB.", 413)
                    return extract_pdf(bytes(data))
        except httpx.HTTPError:
            pass
        raise IntegrationError("Não foi possível baixar o PDF do Canvas.")


class TextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []
        self.ignored = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.ignored += 1
        if tag in ("p", "br", "li", "tr", "h1", "h2", "div"):
            self.text.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.ignored = max(0, self.ignored - 1)
        if tag in ("p", "li", "tr", "div"):
            self.text.append("\n")

    def handle_data(self, data):
        if not self.ignored:
            self.text.append(data)


def plain(html):
    parser = TextParser()
    parser.feed((html or "")[:150000])
    return "".join(parser.text).strip()


def candidate(title):
    return bool(re.search(r"plano|syllabus|ementa|avalia|grading", title, re.I))


def extract_pdf(data):
    if len(data) > MAX_PDF or not data.startswith(b"%PDF-"):
        raise IntegrationError("Envie um PDF válido de até 10 MB.", 400)
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass or len(doc) > 150:
                raise IntegrationError("PDF protegido ou com mais de 150 páginas.", 400)
            pages = {f"Página {i + 1}": page.get_text()[:30000] for i, page in enumerate(doc)}
    except (RuntimeError, ValueError) as error:
        if isinstance(error, IntegrationError):
            raise
        raise IntegrationError("Não foi possível ler o PDF.", 400) from None
    if not any(t.strip() for t in pages.values()):
        raise IntegrationError("O PDF não possui texto selecionável. OCR não está disponível.", 400)
    return pages


def excerpts(pages):
    pattern = re.compile(r"avalia|peso|m[eé]dia|aprova|recuper|b[oô]nus|nota|prova|aprendizagem|\bRA\s*\d", re.I)
    result = {}
    remaining = 18000
    for location, content in pages.items():
        lines = content.splitlines() or [content]
        indexes = {j for i, line in enumerate(lines) if pattern.search(line)
                   for j in range(max(0, i - 3), min(len(lines), i + 4))}
        joined = "\n".join(lines[i] for i in sorted(indexes))
        joined = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "[email omitido]", joined)
        if joined.strip():
            result[location] = joined[:remaining]
            remaining -= len(result[location])
        if remaining <= 0:
            break
    return result


def digest(pages):
    return hashlib.sha256(json.dumps(pages, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
