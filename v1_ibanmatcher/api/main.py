from fastapi import FastAPI

from iban_matcher.api.routers.pdf import router as pdf_router
from iban_matcher.api.routers.predict import router as predict_router

app = FastAPI(
    title="IBAN Matcher API",
    description="Extracts and compares two IBANs from document images.",
)

app.include_router(predict_router)
app.include_router(pdf_router, prefix="/pdf")


@app.get("/health")
def health():
    return {"status": "ok"}
