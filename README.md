# UniBPM Engine

UniBPM Engine — движок автоматизации процессов с открытым исходным кодом от
REUNICO. Он исполняет процессы BPMN и решения DMN, предоставляет Java API, REST
API и External Task API. Движок можно встроить в Java-приложение, подключить к
Spring Boot или запустить как отдельный сервис UniBPM Engine Run.

## Быстрый запуск

Распакуйте UniBPM Engine Run и запустите `./start.sh` на Linux/macOS или
`start.bat` на Windows. Для сборки из клонированного репозитория используйте
Linux, macOS или WSL. Выберите JDK 17, установите Python 3 и выполните
`./start.sh` из корня проекта.

Откройте [локальный веб-интерфейс](http://localhost:8080/camunda/). В
демонстрационном режиме используйте учётную запись `demo` / `demo`.
Требования к Java, остановка сервиса и настройка PostgreSQL описаны в
[руководстве по установке и запуску](docs/BUILDING.md).

## Документация

- [Встраивание в Java и интеграция со Spring Boot](docs/INTEGRATION.md).
- [Миграция с Camunda 7](docs/MIGRATION.md).
- [Матрица технологий и политика сопровождения](docs/SUPPORT.md).
- [Политика версионирования](docs/VERSIONING.md) и [примечания к выпуску 7.25.2](docs/releases/7.25.2/RELEASE-NOTES.ru.md).
- [Участие в проекте](CONTRIBUTING.md) и [сообщения об уязвимостях](SECURITY.md).

## Происхождение и лицензия

UniBPM Engine основан на [Camunda Platform 7.24.0 Community Edition](https://github.com/camunda/camunda-bpm-platform/tree/7.24.0).
Исходный код распространяется по [Apache License 2.0](LICENSE). Сведения об
авторах и сторонних компонентах приведены в [NOTICE](NOTICE).
