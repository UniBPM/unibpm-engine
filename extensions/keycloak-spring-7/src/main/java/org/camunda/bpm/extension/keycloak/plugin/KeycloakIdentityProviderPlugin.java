// Adapted by UniBPM from Keycloak extension 7.24.0: Spring 7 APIs and source formatting.

package org.camunda.bpm.extension.keycloak.plugin;

import static org.camunda.bpm.engine.authorization.Authorization.ANY;
import static org.camunda.bpm.engine.authorization.Authorization.AUTH_TYPE_GRANT;
import static org.camunda.bpm.engine.authorization.Permissions.ALL;

import java.nio.charset.Charset;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import org.camunda.bpm.engine.AuthorizationService;
import org.camunda.bpm.engine.ProcessEngine;
import org.camunda.bpm.engine.authorization.Resource;
import org.camunda.bpm.engine.authorization.Resources;
import org.camunda.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl;
import org.camunda.bpm.engine.impl.cfg.ProcessEnginePlugin;
import org.camunda.bpm.engine.impl.persistence.entity.AuthorizationEntity;
import org.camunda.bpm.extension.keycloak.KeycloakConfiguration;
import org.camunda.bpm.extension.keycloak.KeycloakIdentityProviderFactory;
import org.camunda.bpm.extension.keycloak.KeycloakIdentityProviderSession;
import org.camunda.bpm.extension.keycloak.util.KeycloakPluginLogger;
import org.springframework.http.client.ClientHttpRequestInterceptor;
import org.springframework.util.StringUtils;

/**
 * {@link ProcessEnginePlugin} providing Keycloak Identity Provider support.
 *
 * <p>This class extends {@link KeycloakConfiguration} such that the configuration properties can be
 * set directly on this class via the <code>&lt;properties .../&gt;</code> element in
 * bpm-platform.xml / processes.xml
 */
public class KeycloakIdentityProviderPlugin extends KeycloakConfiguration
    implements ProcessEnginePlugin {

  private static final KeycloakPluginLogger LOG = KeycloakPluginLogger.INSTANCE;

  private boolean authorizationEnabled;

  private KeycloakIdentityProviderFactory keycloakIdentityProviderFactory = null;

  /** custom interceptors to modify behaviour of default KeycloakRestTemplate. */
  private List<ClientHttpRequestInterceptor> customHttpRequestInterceptors =
      Collections.emptyList();

  /** {@inheritDoc} */
  @Override
  public void preInit(ProcessEngineConfigurationImpl processEngineConfiguration) {
    checkMandatoryConfigurationParameters(processEngineConfiguration);

    authorizationEnabled = processEngineConfiguration.isAuthorizationEnabled();

    if (StringUtils.hasLength(administratorGroupName)) {
      if (processEngineConfiguration.getAdminGroups() == null) {
        processEngineConfiguration.setAdminGroups(new ArrayList<String>());
      }
      // add the configured administrator group to the engine configuration later: needs translation
      // to group ID
    }
    if (StringUtils.hasLength(administratorUserId)) {
      if (processEngineConfiguration.getAdminUsers() == null) {
        processEngineConfiguration.setAdminUsers(new ArrayList<String>());
      }
      // add the configured administrator to the engine configuration later: potentially needs
      // translation to user ID
    }

    keycloakIdentityProviderFactory =
        new KeycloakIdentityProviderFactory(this, customHttpRequestInterceptors);
    processEngineConfiguration.setIdentityProviderSessionFactory(keycloakIdentityProviderFactory);

    LOG.pluginActivated(
        getClass().getSimpleName(), processEngineConfiguration.getProcessEngineName());
  }

  /** {@inheritDoc} */
  @Override
  public void postInit(ProcessEngineConfigurationImpl processEngineConfiguration) {
    // nothing to do
  }

  /** {@inheritDoc} */
  @Override
  public void postProcessEngineBuild(ProcessEngine processEngine) {
    // always add the configured administrator group to the engine configuration
    String administratorGroupId = null;
    if (StringUtils.hasLength(administratorGroupName)) {
      // query the real group ID
      administratorGroupId =
          ((KeycloakIdentityProviderSession) keycloakIdentityProviderFactory.openSession())
              .getKeycloakAdminGroupId(administratorGroupName);
      ((ProcessEngineConfigurationImpl) processEngine.getProcessEngineConfiguration())
          .getAdminGroups()
          .add(administratorGroupId);
    }

    // always add the configured administrator user to the engine configuration
    if (StringUtils.hasLength(administratorUserId)) {
      // query the real user ID
      administratorUserId =
          ((KeycloakIdentityProviderSession) keycloakIdentityProviderFactory.openSession())
              .getKeycloakAdminUserId(administratorUserId);
      ((ProcessEngineConfigurationImpl) processEngine.getProcessEngineConfiguration())
          .getAdminUsers()
          .add(administratorUserId);
    }

    // need to prepare administrator authorizations only in case authorization has been enabled in
    // the configuration
    if (!authorizationEnabled) {
      return;
    }

    final AuthorizationService authorizationService = processEngine.getAuthorizationService();

    if (StringUtils.hasLength(administratorGroupName)) {
      // create ADMIN authorizations on all built-in resources for configured admin group
      for (Resource resource : Resources.values()) {
        if (authorizationService
                .createAuthorizationQuery()
                .groupIdIn(administratorGroupId)
                .resourceType(resource)
                .resourceId(ANY)
                .count()
            == 0) {
          AuthorizationEntity adminGroupAuth = new AuthorizationEntity(AUTH_TYPE_GRANT);
          adminGroupAuth.setGroupId(administratorGroupId);
          adminGroupAuth.setResource(resource);
          adminGroupAuth.setResourceId(ANY);
          adminGroupAuth.addPermission(ALL);
          authorizationService.saveAuthorization(adminGroupAuth);
          LOG.grantGroupPermissions(
              administratorGroupName, administratorGroupId, resource.resourceName());
        }
      }
    }

    if (StringUtils.hasLength(administratorUserId)) {
      // create ADMIN authorizations on all built-in resources for configured admin user
      for (Resource resource : Resources.values()) {
        if (authorizationService
                .createAuthorizationQuery()
                .userIdIn(administratorUserId)
                .resourceType(resource)
                .resourceId(ANY)
                .count()
            == 0) {
          AuthorizationEntity adminUserAuth = new AuthorizationEntity(AUTH_TYPE_GRANT);
          adminUserAuth.setUserId(administratorUserId);
          adminUserAuth.setResource(resource);
          adminUserAuth.setResourceId(ANY);
          adminUserAuth.addPermission(ALL);
          authorizationService.saveAuthorization(adminUserAuth);
          LOG.grantUserPermissions(administratorUserId, resource.resourceName());
        }
      }
    }
  }

  /**
   * Checks mandatory configuration parameters.
   *
   * @param processEngineConfiguration the process engine configuration
   */
  private void checkMandatoryConfigurationParameters(
      ProcessEngineConfigurationImpl processEngineConfiguration) {
    List<String> missing = new ArrayList<>();
    if (!StringUtils.hasLength(keycloakIssuerUrl)) {
      LOG.missingConfigurationParameter("keycloakIssuerUrl");
      missing.add("keycloakIssuerUrl");
    }
    if (!StringUtils.hasLength(keycloakAdminUrl)) {
      LOG.missingConfigurationParameter("keycloakAdminUrl");
      missing.add("keycloakAdminUrl");
    }
    if (!StringUtils.hasLength(clientId)) {
      LOG.missingConfigurationParameter("clientId");
      missing.add("clientId");
    }
    if (!StringUtils.hasLength(clientSecret)) {
      LOG.missingConfigurationParameter("clientSecret");
      missing.add("clientSecret");
    }
    if (!StringUtils.hasLength(charset)) {
      LOG.missingConfigurationParameter("charset");
      missing.add("charset");
    }
    if (missing.size() > 0) {
      LOG.activationError(
          getClass().getSimpleName(),
          processEngineConfiguration.getProcessEngineName(),
          "missing mandatory configuration parameters " + missing.toString());
      throw new IllegalStateException(
          "Unable to initialize plugin "
              + getClass().getSimpleName()
              + ": - missing mandatory configuration parameters: "
              + missing.toString());
    }
    if (isUseEmailAsCamundaUserId() && isUseUsernameAsCamundaUserId()) {
      LOG.activationError(
          getClass().getSimpleName(),
          processEngineConfiguration.getProcessEngineName(),
          "cannot use configuration parameters 'useUsernameAsCamundaUserId' AND"
              + " 'useEmailAsCamundaUserId' at the same time");
      throw new IllegalStateException(
          "Unable to initialize plugin "
              + getClass().getSimpleName()
              + ": - cannot use configuration parameters 'useUsernameAsCamundaUserId' AND"
              + " 'useEmailAsCamundaUserId' at the same time");
    }
    if (!Charset.isSupported(charset)) {
      throw new IllegalStateException(
          "Unable to initialize plugin "
              + getClass().getSimpleName()
              + ": charset '"
              + charset
              + "' not supported in your JVM");
    }
  }

  /** immediately clear entries from cache. */
  public void clearCache() {
    this.keycloakIdentityProviderFactory.clearCache();
  }

  /**
   * Sets the custom http request interceptors.
   *
   * @param customHttpRequestInterceptors the custom http request interceptors
   */
  public void setCustomHttpRequestInterceptors(
      List<ClientHttpRequestInterceptor> customHttpRequestInterceptors) {
    this.customHttpRequestInterceptors = customHttpRequestInterceptors;
  }
}
