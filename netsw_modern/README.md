# NetSw modern — ядро и HTTP API (без GUI)

Современная реализация учебной ИС моделирования телекоммуникационных сетей NetSw
(все сборки netsw.exe объединены: режимы main / LR6 / LR8 / union).

## Запуск (headless API)

```bash
pip install -r requirements.txt
python -m api.app --headless --port 8000 --variant union
# Swagger UI: http://127.0.0.1:8000/docs
# Полное состояние: GET /state ; действия главного меню: POST /actions/calc_results {}
```

## Что умеет API
- Полное состояние сети (структура, матрицы, маршруты качества, параметры) в JSON — `/state`.
- Синтез: расстановка АП по варианту, размещение УК, синтез МЛ по связности, БС (`/variant/generate-ap`, `/uk/*`, `/ml/*`, `/bs/*`).
- Параметры: технологии АУ/линий/const по точечным путям (`/au`, `/line`, `/const`, `/params`).
- Расчёты ЛР-1..ЛР-8: качество маршрутов и стоимости (`/results`), свипы для графиков (`/sweeps`, `/graphs/series`),
  IP-план и МАТ с CIDR (`/ip/*`), STP/VLAN (`/stp/*`), подсеть управления и R(K) (`/control/*`),
  СПР: зоны/матрица соседей/раскраска/ШПС (`/radio/*`), РРЛ (`/rrl/*`).
- Экспорт: `netsw.rez`, сохранение вариантов `(NAME)` с .idn (`/variant/save`).

## Тесты
```bash
python -m pytest tests/ -q
```

## Структура
- `core/` — модель состояния, парсеры .idn, расчёты по лабораторным.
- `api/app.py` — FastAPI (тот же экземпляр состояния, что будет у GUI).
- `tools/parse_dfm.py` — извлечение DFM-форм/ресурсов из оригинального netsw.exe (UI_SPEC.md).
- `assets/ckm.bmp`, `assets/icons/mainicon.ico` — оригинальные ресурсы (карта, иконка окна).
- `data/default/` — исходные данные по умолчанию (копия из ЛР-1).

GUI (PyQt6 pixel-perfect) отложен — см. `../PLAN.md`.
