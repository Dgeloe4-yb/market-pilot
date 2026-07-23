# -*- coding: utf-8 -*-
"""FastAPI 应用：CORS + 挂 auth/product 路由。跑：uvicorn api.app:app --port 8001"""
import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from api import db, auth, locale, personas, studies

db.init_db()
app = FastAPI(title="Market Pilot API")

_origins = os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=True,   # 必须 True 才能带 Cookie
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(locale.router)
app.include_router(studies.router)
app.include_router(personas.router)

from api import product
app.include_router(product.router)

@app.get("/api/health")
def health():
    return {"ok": True}
