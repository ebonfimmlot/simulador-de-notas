import os
import re
import unicodedata
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from threading import Lock
from time import monotonic
from uuid import uuid4

import keyring
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field, SecretStr
from sqlalchemy import select

load_dotenv()

from .ai import interpret, request as ai_request
from .demo import courses
from .engine import Inputs, Rules, Schema, impacts, reverse, summary, validate_inputs, walk
from .integrations import Canvas, IntegrationError, MAX_PDF, canvas_origin, digest, expiration, excerpts, extract_pdf
from .storage import Base, Course, Record, Session, engine, put, read

app = FastAPI(title="Simulador Acadêmico", docs_url=None, redoc_url=None)
origins = ["http://localhost:5173", "http://127.0.0.1:5173",
           "http://localhost:8000", "http://127.0.0.1:8000"]
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST", "PUT", "DELETE"],
                   allow_headers=["Content-Type"])
Base.metadata.create_all(engine)
sync_lock = Lock()
analysis_lock = Lock()
seed_lock = Lock()
last_ai_call = 0.0
SECRET_SERVICE = "Simulador Academico Local"


@app.middleware("http")
async def local_requests(request: Request, call_next):
    origin = request.headers.get("origin")
    length = request.headers.get("content-length", "0")
    if request.method not in ("GET", "HEAD", "OPTIONS") and origin and origin not in origins:
        return JSONResponse({"detail": "Origem não autorizada."}, 403)
    if length.isdigit() and int(length) > MAX_PDF + 65536:
        return JSONResponse({"detail": "Requisição excede o tamanho permitido."}, 413)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = "frame-ancestors 'none'; object-src 'none'; base-uri 'self'"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(IntegrationError)
async def integration_error(_, error):
    return JSONResponse({"detail": str(error)}, status_code=error.status)


@app.exception_handler(RequestValidationError)
async def validation_error(_, error):
    # Never echo rejected inputs, which can contain credentials.
    fields = [".".join(map(str, issue["loc"][1:])) for issue in error.errors()]
    return JSONResponse({"detail": "Confira os campos: " + ", ".join(fields[:8])}, 422)


def db_session():
    with Session() as db:
        yield db


DB = Depends(db_session)


def now():
    return datetime.now(timezone.utc).isoformat()


def seed(db):
    with seed_lock:
        for key, name, assignments, rule in courses():
            if db.get(Course, key) is None:
                db.add(Course(id=key, name=name, imported={"assignments": assignments},
                              versions=[dict(at=now(), rules=rule, source="Exemplo demonstrativo",
                                             status="confirmed")]))
        db.commit()


def get_course(db, key):
    course = db.get(Course, key)
    if course is None:
        raise HTTPException(404, "Disciplina não encontrada.")
    return course


def secret(db, name):
    flags = read(db, "secrets", {})
    if flags.get(name) == "removed":
        return ""
    if flags.get(name) != "stored":
        return os.getenv(name, "")
    try:
        return keyring.get_password(SECRET_SERVICE, name) or ""
    except keyring.errors.KeyringError:
        raise IntegrationError("O cofre de credenciais do sistema está indisponível.", 503) from None


def config(db):
    values = {"url": os.getenv("CANVAS_URL", ""), "expiry": os.getenv("CANVAS_EXPIRY", ""),
              "provider": os.getenv("AI_PROVIDER", "gemini"), "model": os.getenv("AI_MODEL", "")}
    values.update(read(db, "config", {}))
    return values


def canvas(db):
    cfg = config(db)
    if expiration(cfg["expiry"]) == "expired":
        raise IntegrationError("O token está expirado. Substitua-o nas configurações.", 401)
    return Canvas(cfg["url"], secret(db, "CANVAS_TOKEN"))


def ai_config(db):
    cfg = config(db)
    return cfg["provider"], secret(db, "AI_KEY"), cfg["model"]


class Settings(Schema):
    url: str = Field(max_length=250)
    expiry: date | None = None
    provider: str = Field(pattern="^(gemini|openai)$")
    model: str = Field(max_length=100, pattern=r"^[\w.-]*$")
    token: SecretStr | None = None
    key: SecretStr | None = None


@app.get("/api/settings")
def settings(db=DB):
    cfg = config(db)
    return {**cfg, "name": os.getenv("APP_NAME", "Simulador Acadêmico"),
            "canvas_configured": bool(secret(db, "CANVAS_TOKEN")), "ai_configured": bool(secret(db, "AI_KEY")),
            "expiration": expiration(cfg["expiry"]), "connections": read(db, "connections", {})}


@app.put("/api/settings")
def save_settings(body: Settings, db=DB):
    uri = canvas_origin(body.url) if body.url else ""
    old = config(db)
    if uri != old["url"] and secret(db, "CANVAS_TOKEN") and not body.token:
        raise HTTPException(400, "Remova o token cadastrado ou informe o token do novo endereço.")
    if body.provider != old["provider"] and secret(db, "AI_KEY") and not body.key:
        raise HTTPException(400, "Remova a chave cadastrada ou informe a chave do novo provedor.")
    flags = read(db, "secrets", {}).copy()
    creds = [("CANVAS_TOKEN", body.token), ("AI_KEY", body.key)]
    for name, value in creds:
        if value and not re.fullmatch(r"[!-~]{1,2048}", value.get_secret_value()):
            raise HTTPException(400, "Credencial com formato inválido.")
    try:
        for name, value in creds:
            if value:
                keyring.set_password(SECRET_SERVICE, name, value.get_secret_value())
                flags[name] = "stored"
    except keyring.errors.KeyringError:
        raise IntegrationError("Cofre do sistema indisponível. Use variáveis de ambiente.", 503) from None
    put(db, "secrets", flags)
    put(db, "config", dict(url=uri, expiry=body.expiry.isoformat() if body.expiry else "",
                           provider=body.provider, model=body.model))
    put(db, "connections", {})
    db.commit()
    return settings(db)


@app.delete("/api/settings/credentials/{kind}")
def remove_secret(kind: str, db=DB):
    name = {"canvas": "CANVAS_TOKEN", "ai": "AI_KEY"}.get(kind)
    if name is None:
        raise HTTPException(404)
    flags = read(db, "secrets", {}).copy()
    if flags.get(name) == "stored":
        try:
            keyring.delete_password(SECRET_SERVICE, name)
        except keyring.errors.PasswordDeleteError:
            if secret(db, name):
                raise IntegrationError("Não foi possível remover a credencial do cofre.", 503) from None
        except keyring.errors.KeyringError:
            raise IntegrationError("O cofre está indisponível.", 503) from None
    flags[name] = "removed"
    put(db, "secrets", flags)
    connections = read(db, "connections", {}).copy()
    connections.pop(kind, None)
    put(db, "connections", connections)
    db.commit()
    return settings(db)


def rate_limit():
    global last_ai_call
    timestamp = monotonic()
    if last_ai_call and timestamp - last_ai_call < 4:
        raise IntegrationError("Aguarde alguns segundos antes de consultar a IA novamente.", 429)
    last_ai_call = timestamp


@app.post("/api/settings/test/{kind}")
def test_connection(kind: str, db=DB):
    connections = read(db, "connections", {}).copy()
    try:
        if kind == "canvas":
            with canvas(db) as client:
                client.profile()
        elif kind == "ai":
            with analysis_lock:
                rate_limit()
                ai_request(*ai_config(db), "Responda apenas JSON.", 'Retorne {"ok":true}.')
        else:
            raise HTTPException(404)
    except IntegrationError:
        connections[kind] = "Falha na conexão"
        put(db, "connections", connections)
        db.commit()
        raise
    connections[kind] = "Conexão verificada"
    put(db, "connections", connections)
    db.commit()
    return {"status": connections[kind]}


@app.post("/api/sync")
def synchronize(db=DB):
    if not sync_lock.acquire(blocking=False):
        raise HTTPException(409, "Sincronização em andamento.")
    try:
        with canvas(db) as client:
            origin = client.origin
            rows = list(client.collect())
        for cid, name, imported in rows:
            key = "canvas:" + digest({"origin": origin, "account": imported["account"]})[:16] + ":" + str(cid)
            course = db.get(Course, key)
            previous = course.imported if course else {}
            if imported["assignments"] is None:
                imported["assignments"] = previous.get("assignments", [])
            elif "Notas" in imported["issues"]:
                old = {a["id"]: a["grade"] for a in previous.get("assignments", [])}
                for assignment in imported["assignments"]:
                    if assignment["grade"] is None and not assignment["omitted"]:
                        assignment["grade"] = old.get(assignment["id"])
            imported["origin"] = origin
            if course is None:
                db.add(Course(id=key, name=name, imported=imported))
            else:
                course.name, course.imported = name, imported
        result = {"at": now(), "count": len(rows), "status": "ok",
                  "warnings": sum(len(row[2]["issues"]) for row in rows)}
        put(db, "last_sync", result)
        put(db, "sync:" + uuid4().hex, result)
        db.commit()
        return result
    except IntegrationError as error:
        put(db, "sync:" + uuid4().hex, {"at": now(), "status": "error", "message": str(error)})
        db.commit()
        raise
    finally:
        sync_lock.release()


def confirmed(course):
    return Rules.model_validate(course.versions[-1]["rules"]) if course.versions else None


def inputs_for(course, rules, simulated=None, include_manual=True):
    assignments = {a["id"]: a for a in course.imported.get("assignments", [])}
    grades = {}
    leaves = {node.id: node for node in walk(rules.root) if not node.children}
    for node in leaves.values():
        assignment = assignments.get(node.canvas_id or node.id)
        if assignment and assignment["grade"] is not None and assignment["maximum"] and not assignment.get("omitted"):
            score = Decimal(str(assignment["grade"])) / Decimal(str(assignment["maximum"])) * node.maximum
            grades[node.id] = min(node.maximum, max(Decimal(0), score))
    if include_manual:
        grades.update({key: value for key, value in Inputs(grades=course.manual).grades.items()
                       if key in leaves and value <= leaves[key].maximum})
    if simulated:
        grades.update(simulated.grades)
    return Inputs(grades=grades, bonuses=simulated.bonuses if simulated else {},
                  recoveries=simulated.recoveries if simulated else {})


def present(course, detail=False):
    rules = confirmed(course)
    imported = course.imported
    assignments = imported.get("assignments", [])
    if rules:
        official = inputs_for(course, rules, include_manual=False)
        calc = summary(rules, inputs_for(course, rules))
    else:
        official, calc = Inputs(), None
    demo = course.id.startswith("demo:")
    projected = None
    if rules and course.scenarios:
        try:
            projected = summary(rules, inputs_for(course, rules, Inputs.model_validate(
                course.scenarios[-1]["inputs"])))["projected"]
        except ValueError:
            pass
    result = dict(id=course.id, name=course.name, demo=demo, calc=calc, projected=projected,
                  pending=sum(a["grade"] is None and not a.get("omitted") for a in assignments),
                  assignments=assignments, has_rules=bool(rules),
                  attention=not rules or bool(rules.pending) or bool(imported.get("issues")))
    if detail:
        result.update(official=official.grades, manual=course.manual, versions=course.versions,
                      scenarios=course.scenarios,
                      documents=[dict(id=key, **{k: v for k, v in doc.items() if k in ("name", "kind", "date")})
                                 for key, doc in imported.get("documents", {}).items()],
                      groups=imported.get("groups", []), outcomes=imported.get("outcomes", []),
                      modules=imported.get("modules", []), issues=imported.get("issues", {}),
                      weighted=imported.get("weighted"), candidate=canvas_rules(course))
    return result


@app.get("/api/courses")
def listing(db=DB):
    seed(db)
    return {"courses": [present(c) for c in db.scalars(select(Course).order_by(Course.name))],
            "last_sync": read(db, "last_sync")}


@app.get("/api/courses/{key}")
def detail(key: str, db=DB):
    seed(db)
    return present(get_course(db, key), True)


def canvas_rules(course):
    data = course.imported
    assignments = [a for a in data.get("assignments", []) if a["maximum"] and not a.get("omitted")]
    if course.id.startswith("demo:") or not assignments:
        return None
    groups = {str(g["id"]): g for g in data.get("groups", [])}
    pending = ["Confirme a média mínima, as condições e os pesos com o plano de ensino."]
    if any(any((g.get("rules") or {}).values()) for g in groups.values()):
        pending.append("Há regras de descarte do Canvas que exigem revisão manual.")
    if data.get("weighted") is None:
        pending.append("O método de ponderação do Canvas está indisponível.")
    if any(not a["maximum"] and not a.get("omitted") for a in data.get("assignments", [])):
        pending.append("Avaliações sem pontuação positiva ficaram fora da sugestão.")

    def distribute(rows):
        total = sum(Decimal(str(weight)) for _, weight in rows)
        assigned = Decimal(0)
        for i, (node, weight) in enumerate(rows):
            fraction = 1 - assigned if i == len(rows) - 1 else Decimal(str(weight)) / total
            assigned += fraction
            yield {**node, "weight": str(fraction)}

    def leaves(rows):
        return list(distribute([(dict(id="a" + a["id"], name=a["name"], maximum=a["maximum"],
                                      canvas_id=a["id"]), a["maximum"]) for a in rows]))

    if data.get("weighted"):
        rows = []
        for gid, g in groups.items():
            matching = [a for a in assignments if str(a["group"]) == gid]
            if matching and (g["weight"] or 0) > 0:
                rows.append((dict(id="g" + gid, name=g["name"], children=leaves(matching)), g["weight"]))
        if not rows or sum(Decimal(str(w)) for _, w in rows) != 100:
            return None
        included = {child["canvas_id"] for node, _ in rows for child in node["children"]}
        if any(a["id"] not in included for a in assignments):
            pending.append("Há avaliações em grupos de peso zero ou desconhecido. Confira as exclusões.")
        children = list(distribute(rows))
    else:
        children = leaves(assignments)
    return Rules.model_validate(dict(root=dict(id="final", name="Média final", children=children),
                                     pending=pending)).model_dump(mode="json")


class Calculation(Schema):
    inputs: Inputs = Field(default_factory=Inputs)
    target: str | None = None
    goal: Decimal | None = Field(default=None, ge=0)


@app.post("/api/courses/{key}/calculate")
def calculate(key: str, body: Calculation, db=DB):
    course = get_course(db, key)
    rules = confirmed(course)
    if not rules:
        raise HTTPException(409, "Confirme as regras da disciplina para calcular.")
    try:
        inputs = inputs_for(course, rules, body.inputs)
        result = summary(rules, inputs)
        result["impacts"] = impacts(rules, inputs)
        if body.target and body.goal is not None:
            result["reverse"] = reverse(rules, inputs, body.target, body.goal)
        return result
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


def ensure_rules(course, inputs):
    rules = confirmed(course)
    try:
        if not rules:
            raise ValueError("Confirme as regras da disciplina primeiro.")
        validate_inputs(rules, inputs)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


@app.put("/api/courses/{key}/manual")
def manual(key: str, body: Inputs, db=DB):
    course = get_course(db, key)
    if body.grades:
        ensure_rules(course, Inputs(grades=body.grades))
    course.manual = body.model_dump(mode="json")["grades"]
    db.commit()
    return course.manual


class Scenario(Schema):
    name: str = Field(min_length=1, max_length=100)
    inputs: Inputs


@app.post("/api/courses/{key}/scenarios")
def save_scenario(key: str, body: Scenario, db=DB):
    course = get_course(db, key)
    ensure_rules(course, body.inputs)
    row = {**body.model_dump(mode="json"), "id": uuid4().hex, "at": now()}
    course.scenarios = [*course.scenarios, row]
    db.commit()
    return row


@app.delete("/api/courses/{key}/scenarios/{sid}")
def remove_scenario(key: str, sid: str, db=DB):
    course = get_course(db, key)
    course.scenarios = [s for s in course.scenarios if s["id"] != sid]
    db.commit()
    return {"ok": True}


class Confirmation(Schema):
    rules: Rules
    analysis_id: str | None = None


@app.post("/api/courses/{key}/rules")
def confirm(key: str, body: Confirmation, db=DB):
    course = get_course(db, key)
    data = read(db, "analysis:" + key + ":" + (body.analysis_id or ""), {})
    if body.analysis_id and not data.get("rules"):
        raise HTTPException(404, "Análise não encontrada.")
    source = data.get("source", "Edição manual")
    if data.get("rules") and data["rules"] != body.rules.model_dump(mode="json"):
        source += " · com edição manual"
    version = dict(at=now(), rules=body.rules.model_dump(mode="json"), source=source,
                   analyzed_at=data.get("at"), analyzed_hash=data.get("hash"), status="confirmed")
    # Keep corrections and scenarios on disk, even when older IDs no longer apply.
    course.versions = [*course.versions, version]
    db.commit()
    return version


def analyze(db, course, source, pages, force, announcement=False):
    selected = excerpts(pages)
    if not selected:
        raise HTTPException(422, "Nenhum trecho de avaliação foi localizado no documento.")
    previous = course.versions[-1]["rules"] if announcement and course.versions else None
    if announcement and previous is None:
        raise HTTPException(409, "Confirme a regra anterior antes de analisar alterações.")
    provider, key, model = ai_config(db)
    content_hash = digest(pages)
    identifier = digest(dict(document=content_hash, source=source, provider=provider,
                             model=model, previous=previous, schema=1))
    record = "analysis:" + course.id + ":" + identifier
    with analysis_lock:
        existing = read(db, record)
        if existing is not None and not force:
            return existing
        rate_limit()
        result = interpret(provider, key, model, selected, previous)
        if result["rules"] is not None and not course.id.startswith("demo:"):
            rules = Rules.model_validate(result["rules"])
            link_canvas_assignments(rules, course)
            result["rules"] = rules.model_dump(mode="json")
            result["pending"] = rules.pending
        result.update(id=identifier, hash=content_hash, source=source, at=now(), previous=previous)
        put(db, record, result)
        db.commit()
        return result


def link_canvas_assignments(rules, course):
    def normalized(name):
        text = unicodedata.normalize("NFKD", name.casefold())
        return "".join(char for char in text if char.isalnum())

    assignments = {a["id"]: a for a in course.imported.get("assignments", []) if not a.get("omitted")}
    linked = set()
    for node in walk(rules.root):
        if node.children:
            continue
        if node.canvas_id in assignments:
            linked.add(node.canvas_id)
            continue
        matches = [a["id"] for a in assignments.values() if a["id"] not in linked
                   and normalized(a["name"]) == normalized(node.name)]
        node.canvas_id = matches[0] if len(matches) == 1 else None
        if node.canvas_id:
            linked.add(node.canvas_id)
        else:
            note = f"Verifique o vínculo com o Canvas para {node.name}."
            if note not in rules.pending:
                rules.pending.append(note)


@app.post("/api/courses/{key}/analyze/pdf")
def analyze_pdf(key: str, file: UploadFile = File(), force: bool = False, db=DB):
    course = get_course(db, key)
    return analyze(db, course, (file.filename or "PDF")[:200],
                   extract_pdf(file.file.read(MAX_PDF + 1)), force)


class DocumentRequest(Schema):
    id: str
    force: bool = False


def canvas_document(db, course, document_id):
    doc = course.imported.get("documents", {}).get(document_id)
    if not doc:
        raise HTTPException(404, "Documento não encontrado.")
    if "body" in doc:
        return doc, {"Texto": doc["body"]}
    if course.imported.get("origin") != config(db)["url"]:
        raise HTTPException(409, "Configure a instituição de origem da disciplina.")
    with canvas(db) as client:
        identity = str(client.profile().get("id", ""))
        if not identity or identity != course.imported.get("account"):
            raise HTTPException(403, "A conta configurada difere da conta que importou a disciplina.")
        pages = client.document(course.id.rsplit(":", 1)[1], doc)
    return doc, pages


@app.get("/api/courses/{key}/documents")
def preview_document(key: str, id: str, db=DB):
    doc, pages = canvas_document(db, get_course(db, key), id)
    remaining = 140000
    preview = {}
    for location, text in pages.items():
        if remaining <= 0:
            break
        preview[location] = text[:remaining]
        remaining -= len(preview[location])
    return {"name": doc["name"], "pages": preview}


@app.post("/api/courses/{key}/analyze/canvas")
def analyze_document(key: str, body: DocumentRequest, db=DB):
    course = get_course(db, key)
    doc, pages = canvas_document(db, course, body.id)
    return analyze(db, course, doc["name"], pages, body.force, doc["kind"] == "announcement")


@app.get("/api/local")
def local_overview(db=DB):
    return {"courses": len(list(db.scalars(select(Course.id)))),
            "sync_history": [r.value for r in db.scalars(select(Record).where(Record.id.like("sync:%")))]}


@app.post("/api/local/reset-demo")
def reset_demo(db=DB):
    for course in db.scalars(select(Course).where(Course.id.like("demo:%"))):
        db.delete(course)
    for record in db.scalars(select(Record).where(Record.id.like("analysis:demo:%"))):
        db.delete(record)
    db.commit()
    seed(db)
    return {"ok": True}


dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if (dist / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")


@app.get("/", include_in_schema=False)
def index():
    if (dist / "index.html").is_file():
        return FileResponse(dist / "index.html")
    return {"message": "Frontend disponível pelo Vite na porta 5173 durante o desenvolvimento."}
