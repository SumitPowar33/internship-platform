from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routers import (
    achievements, adaptive, admin, ai, auth, certificates, concepts, fairness, forum, learning, live_classes, mentor,
    mentor_progress, my_data, notifications, portfolio, project_map, push, quizzes, ratings, resources, squads, tracks,
    viva,
)

settings = get_settings()

app = FastAPI(title=f"{settings.app_name} API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

# The API only returns JSON, so it may load nothing and may not be framed.
# /docs and /redoc (Swagger UI) need scripts, so they keep the default policy.
API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
DOC_PATHS = ("/docs", "/redoc", "/openapi.json")


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if not request.url.path.startswith(DOC_PATHS):
        response.headers["Content-Security-Policy"] = API_CSP
    if settings.env in ("staging", "production"):
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


app.include_router(auth.router)
app.include_router(tracks.router)
app.include_router(learning.router)
app.include_router(mentor.router)
app.include_router(ai.router)
app.include_router(certificates.router)
app.include_router(quizzes.router)
app.include_router(admin.router)
app.include_router(resources.router)
app.include_router(notifications.router)
app.include_router(concepts.router)
app.include_router(viva.router)
app.include_router(achievements.router)
app.include_router(portfolio.router)
app.include_router(mentor_progress.router)
app.include_router(ratings.router)
app.include_router(forum.router)
app.include_router(live_classes.router)
app.include_router(push.router)
app.include_router(squads.router)
app.include_router(fairness.router)
app.include_router(project_map.router)
app.include_router(adaptive.router)
app.include_router(my_data.router)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "app": settings.app_name}
