import pathlib
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

import backend.database as db_module
from backend.routers import dictionary, vocab, quiz, radicals

FRONTEND_DIR = pathlib.Path(__file__).parent.parent / "frontend"


def create_app(db_path=None):
    if db_path is not None:
        db_module.DB_PATH = pathlib.Path(db_path)

    app = FastAPI(title="Vokabeltrainer")

    app.include_router(dictionary.router, prefix="/api/dictionary", tags=["dictionary"])
    app.include_router(vocab.router, prefix="/api/vocab", tags=["vocab"])
    app.include_router(quiz.router, prefix="/api/quiz", tags=["quiz"])
    app.include_router(radicals.router, prefix="/api/radicals", tags=["radicals"])

    # Serve frontend static files
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_frontend(full_path: str = ""):
        index = FRONTEND_DIR / "index.html"
        return FileResponse(str(index))

    return app
