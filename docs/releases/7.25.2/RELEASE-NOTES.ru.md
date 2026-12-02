# UniBPM Engine 7.25.2

## Что входит в выпуск

- Публичные Maven-артефакты используют группы `com.unibpm.engine`. В комплект
  входят встроенный движок, Connect HTTP и SOAP, Spin JSON и Jakarta XML,
  стартеры Spring Boot 4.1 и плагин Keycloak для Spring Framework 7.
  [Руководство по встраиванию](https://github.com/UniBPM/unibpm-engine/blob/7.25.2/docs/INTEGRATION.md).
- UniBPM Engine Run 4 включает REST API, Cockpit, Tasklist, Admin и пример
  Invoice. Готовые архивы запускаются на JDK 17–27.
  [Установка и запуск](https://github.com/UniBPM/unibpm-engine/blob/7.25.2/docs/BUILDING.md).
- PostgreSQL — основная СУБД. H2 используется для тестов и демонстрации.
  [Матрица технологий](https://github.com/UniBPM/unibpm-engine/blob/7.25.2/docs/SUPPORT.md).

## Переход с Camunda 7

База совместимости — Camunda Platform 7.24.0 Community Edition. Для
встроенного движка обновите Maven-координаты и проверьте дерево зависимостей.
Для существующей установки проверьте конфигурацию и миграцию на копии PostgreSQL.
[Руководство по миграции](https://github.com/UniBPM/unibpm-engine/blob/7.25.2/docs/MIGRATION.md).

## Архивы Run

Выберите `unibpm-engine-run-boot4-7.25.2.zip` или
`unibpm-engine-run-boot4-7.25.2.tar.gz` в разделе Assets этого релиза.
Сверьте SHA-256 архива с `SHA256SUMS` перед распаковкой.
