# SkillAI — MVP
Стартовый каркас проекта оценки навыков работы с ИИ.

## Требования
Python 3.11+, Node.js 20+, Docker Desktop.

## Backend (PowerShell)
cd backend
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload

API: http://localhost:8000/api/health
Swagger: http://localhost:8000/docs

## Frontend (новый терминал)
cd frontend
npm install
npm run dev

Интерфейс: http://localhost:5173

## PostgreSQL
Из корня проекта: docker compose up -d db

Пока это стартовый каркас: следующим этапом добавим модели данных, миграции и API для оценочных сессий.
