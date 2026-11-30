This is a distribution of

       UniBPM Engine Run for Spring Boot 4 v${project.version}

visit
       http://docs.camunda.org/

UniBPM Engine is based on Camunda Platform 7 Community Edition.
License information is in LICENSE. See NOTICE and the accompanying
license book for attribution and third-party license information.

The packaged Apache Tomcat server is licensed under
the Apache License v2.0 license.

==================

Contents:

  /
        The root directory contains two start scripts. One for Windows (.bat)
        and one for Linux/Mac (.sh). After executing it, you can access the
        following web applications:

        webapps: http://localhost:8080/camunda/
        rest: http://localhost:8080/engine-rest/

  internal/
        This directory contains the Java application and optional components
        that UniBPM Engine Run consists of.

  configuration/
        This directory contains all resources to configure the distro.
        Find a detailed guide on how to use this directory on the following
        documentation pages:
        https://docs.camunda.org/manual/latest/installation/camunda-bpm-run/
        https://docs.camunda.org/manual/latest/user-guide/camunda-bpm-run/

==================

UniBPM Engine version: ${project.version}

=================

Local quick start (JDK 17 through 27; source builds require JDK 17):
  Linux/macOS: ./start.sh --webapps --rest
  Windows:    start.bat --webapps --rest
  Login:      demo / demo

Default configuration binds to 127.0.0.1 and persists data in a local H2 file.
REST is unauthenticated by default. Configure credentials, database and network
access before making the application available to others.
For source build instructions and configuration, read BUILDING.md.
