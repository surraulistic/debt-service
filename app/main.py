from fastapi import FastAPI

app = FastAPI(title="Ladno")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
