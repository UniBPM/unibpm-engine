#!/bin/bash

# set constants
BASEDIR=$(dirname "$0")
PARENTDIR=$(builtin cd "$BASEDIR/.."; pwd)
DEPLOYMENT_DIR=$PARENTDIR/configuration/resources
WEBAPPS_PATH=$BASEDIR/webapps/
OAUTH2_PATH=$BASEDIR/oauth2/
REST_PATH=$BASEDIR/rest/
EXAMPLE_PATH=$BASEDIR/example
PID_PATH=$BASEDIR/run.pid
OPTIONS_HELP="Options:
  --webapps    - Enables the UniBPM Engine Webapps
  --oauth2     - Enables the UniBPM Engine Spring Security OAuth2 integration
  --rest       - Enables the REST API
  --example    - Enables the example application
  --production - Applies the production.yaml configuration file
  --detached   - Starts UniBPM Engine Run as a detached process
"

# set environment parameters
optionalComponentChosen=false
restChosen=false
productionChosen=false
detachProcess=false
classPath=$PARENTDIR/configuration/userlib/,$PARENTDIR/configuration/keystore/
configuration=$PARENTDIR/configuration/default.yml

if [ "$1" = "start" ] ; then
  shift
  # setup the JVM
  if [ "x$JAVA" = "x" ]; then
    if [ "x$JAVA_HOME" != "x" ]; then
      echo Setting JAVA property to "$JAVA_HOME/bin/java"
      JAVA="$JAVA_HOME/bin/java"
    else
      echo JAVA_HOME is not set. Unexpected results may occur.
      echo Set JAVA_HOME to the directory of your local JDK to avoid this message.
      JAVA="java"
    fi
  fi

  if ! JAVA_PROPERTIES=$("$JAVA" -XshowSettings:properties -version 2>&1); then
    echo "ERROR: Cannot run Java executable: $JAVA. Set JAVA_HOME to JDK 17 or JDK 21." >&2
    exit 1
  fi
  JAVA_VERSION=$(awk -F= '/^[[:space:]]*java.specification.version[[:space:]]*=/{gsub(/[[:space:]]/, "", $2); print $2; exit}' <<< "$JAVA_PROPERTIES")
  case "$JAVA_VERSION" in
    17|21) ;;
    *)
      echo "ERROR: This UniBPM Engine Run distribution requires JDK 17 or JDK 21; selected Java ${JAVA_VERSION:-unknown}. Set JAVA_HOME to a supported JDK and check JAVA overrides. Bundled GraalJS/Truffle is incompatible with JDK 22 and later." >&2
      exit 1
      ;;
  esac
  echo "Using JDK $JAVA_VERSION: $JAVA"

  if [ "x$JAVA_OPTS" != "x" ]; then
    echo JAVA_OPTS: $JAVA_OPTS
  fi

  # inspect arguments
  while [ "$1" != "" ]; do
    case $1 in
      --webapps )    optionalComponentChosen=true
                     classPath=$WEBAPPS_PATH,$classPath
                     echo WebApps enabled
                     ;;
      --oauth2 )     optionalComponentChosen=true
                     classPath=$OAUTH2_PATH,$classPath
                     echo Spring Security OAuth2 enabled
                     ;;
      --rest )       optionalComponentChosen=true
                     restChosen=true
                     classPath=$REST_PATH,$classPath
                     echo REST API enabled
                     ;;
      --example )    optionalComponentChosen=true
                     classPath=$EXAMPLE_PATH,$classPath
                     echo Invoice Example included - needs to be enabled in application configuration as well
                     ;;
      --production ) configuration=$PARENTDIR/configuration/production.yml
                     productionChosen=true
                     ;;
      # the background flag shouldn't influence the optional component flags
      --detached )   detachProcess=true
                     echo UniBPM Engine Run will start in the background. Use the shutdown.sh script to stop it
                     ;;
      --help )       printf "%s" "$OPTIONS_HELP"
                     exit 0
                     ;;
      * )            printf "Unexpected argument '%s'!" "$1"
                     printf "%s" "$OPTIONS_HELP"
                     exit 1
                     ;;
    esac
    shift
  done

  # If no optional component is chosen, enable REST and Webapps.
  # If production mode is not chosen, also enable the example application.
  if [ "$optionalComponentChosen" = "false" ]; then
    restChosen=true
    echo REST API enabled
    echo WebApps enabled
    if [ "$productionChosen" = "false" ]; then
      echo Invoice Example included - needs to be enabled in application configuration as well
      classPath=$EXAMPLE_PATH,$classPath
    fi
    classPath=$WEBAPPS_PATH,$REST_PATH,$classPath
  fi

  echo classpath: $classPath

  # start the application
  if [ "$detachProcess" = "true" ]; then

    # check if a UniBPM Engine Run instance is already in operation
    if [ -s "$PID_PATH" ]; then
      echo "
A UniBPM Engine Run instance is already in operation (process id $(cat "$PID_PATH")).

Please stop it or remove the file $PID_PATH."
      exit 1
    fi

    # start UniBPM Engine Run detached
    "$JAVA" -Dloader.path="$classPath" -Dcamunda.deploymentDir="$DEPLOYMENT_DIR" $JAVA_OPTS -jar "$BASEDIR/camunda-bpm-run-core.jar" --spring.config.location=file:"$configuration" &
    # store the process id
    echo $! > "$PID_PATH"

  else
    exec "$JAVA" -Dloader.path="$classPath" -Dcamunda.deploymentDir="$DEPLOYMENT_DIR" $JAVA_OPTS -jar "$BASEDIR/camunda-bpm-run-core.jar" --spring.config.location=file:"$configuration"
  fi

elif [ "$1" = "stop" ] ; then

  if [ -s "$PID_PATH" ]; then
    # stop UniBPM Engine Run if the process is still running
    kill $(cat "$PID_PATH")

    # remove process ID file
    rm "$PID_PATH"

    echo "UniBPM Engine Run is shutting down."
  else
    echo "There is no instance of UniBPM Engine Run to shut down."
    exit 1
  fi

elif [ "$1" = "" ] || [ "$1" = "help" ] ; then

  printf "Usage: run.sh [start|stop] (options...) \n%s" "$OPTIONS_HELP"
fi
