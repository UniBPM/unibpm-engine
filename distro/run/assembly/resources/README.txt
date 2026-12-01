UniBPM Engine Run for Spring Boot 3
==================================

See BUILDING.md for source builds, configuration and local startup.
Use scripts/build-camunda-run.sh --boot 3 to build this distribution.
Use --boot 4 for the separate Spring Boot 4 distribution.
Source builds require JDK 17. The packaged distribution runs on JDK 17 or JDK 21.

Extract the archive, then run ./start.sh --webapps --rest
(Windows: start.bat --webapps --rest).
Open http://localhost:8080/camunda/ and log in with demo / demo.
The default configuration binds to 127.0.0.1 and uses a local file H2 database.
Configure credentials, REST authentication and a project database before deployment.

Stop a foreground process with Ctrl+C. For a detached process, use shutdown.sh
(Windows: shutdown.bat).
