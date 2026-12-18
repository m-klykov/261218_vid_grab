# Vidgrab — запись области экрана (Windows)

Учебное приложение: выбираете область мышью и записываете её в MP4 (H.264).
Старт/пауза/стоп, таймер, запись курсора, глобальные горячие клавиши, настройки в JSON.

## Запуск

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m vidgrab
```

ffmpeg отдельно ставить не нужно: используется бинарник из `imageio-ffmpeg`.
Горячие клавиши по умолчанию: **F9** — старт/стоп, **F10** — пауза/продолжить.
Настройки хранятся в `%APPDATA%\vidgrab\settings.json`.

## Архитектура

Паттерн **MVP (Passive View)**, зависимости направлены внутрь:

```
presentation ──► application ──► domain ◄── infrastructure
 (Qt views,        (RecorderService)  (модели, порты)  (mss, ffmpeg, JSON,
  presenters)                                           pynput, Win32)
                         app.py — composition root (ручной DI)
```

| Слой | Что внутри | Знает про Qt/IO |
|---|---|---|
| `domain` | `Region`, `RecordingSettings` (валидация), `RecorderState`, порты (`Protocol`) | нет |
| `application` | `RecorderService` — конечный автомат и цикл захвата в отдельном потоке | нет |
| `infrastructure` | реализации портов: `mss`, `imageio-ffmpeg`, JSON, `pynput`, `GetCursorInfo` | IO |
| `presentation/presenters` | вся логика UI; зависят только от `Protocol`-интерфейсов View | нет |
| `presentation/views` | пассивные виджеты PySide6, пробрасывают события презентеру | Qt |

Ключевые решения:

- **Passive View**: View не принимает решений; презентеры тестируются с fake-View без Qt (`tests/presentation/test_presenters.py`).
- **Потоки**: захват идёт в отдельном потоке, хоткеи — в потоке `pynput`. В GUI-поток вызовы переносит `UiDispatcher` (`QtDispatcher` — сигнал с queued-соединением).
- **Тайминг**: кадры считаются от `perf_counter`, а не `sleep(1/fps)`; если захват опоздал, предыдущий кадр дублируется, поэтому длительность видео = реальному времени записи. Пауза в видео не попадает.
- **Координаты**: везде физические пиксели (Qt 6 делает процесс per-monitor DPI aware), чтобы Qt, курсор и `mss` совпадали.

## Разработка

```powershell
.venv\Scripts\python -m pytest          # юнит, интеграционные и GUI-тесты (offscreen)
.venv\Scripts\python -m ruff check src tests
.venv\Scripts\python -m mypy            # strict
```

## Ограничения v1

- Область выбирается в пределах одного монитора.
- Синтаксис горячих клавиш (`pynput`, например `<ctrl>+<alt>+r`) проверяется при регистрации, а не в диалоге настроек.
- Звук не записывается.
