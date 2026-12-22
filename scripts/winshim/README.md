# scripts/winshim

Заглушки, без которых тесты интеграций не запускаются на Windows. Home Assistant
требует POSIX: `homeassistant/runner.py` импортирует `fcntl`, а
`homeassistant/util/resource.py` — `resource`; тестовый харнесс к тому же ставит
сокет-плагин, который пропускает только unix-сокеты, тогда как на Windows asyncio
строит цикл поверх loopback-сокета. Unit-тесты до сети не доходят — ломается не тест,
а загрузка харнесса.

Три файла — минимальные заменители, все без побочных эффектов:

| Файл | Что заменяет |
|---|---|
| `fcntl.py` | блокировки файла, которые берёт только CLI Home Assistant |
| `resource.py` | поднятие лимита дескрипторов при старте |
| `ha_socket_off.py` | плагин pytest, который выключает сокет-запрет |

`fcntl` и `resource` подхватываются через `PYTHONPATH`, плагин — через `-p`:

```powershell
$env:PYTHONPATH = "$PWD\scripts\winshim"
python -m pytest -q -p ha_socket_off
```

На Linux и в CI ничего из этого не нужно: там настоящие модули и настоящий запрет
сокетов. Шим нужен только рабочей станции с Windows, и правило об этом —
`conventions/test-platform-matrix`.

Папка лежит в репозитории интеграции, чтобы тесты можно было запустить на Windows без
рабочей области разработки.
