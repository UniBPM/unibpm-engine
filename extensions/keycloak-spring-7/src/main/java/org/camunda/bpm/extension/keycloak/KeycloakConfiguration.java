// Adapted by UniBPM from Keycloak extension 7.24.0: Spring 7 APIs and source formatting.

package org.camunda.bpm.extension.keycloak;

import java.nio.charset.StandardCharsets;

/** Java Bean holding Keycloak configuration. */
public class KeycloakConfiguration {

  /**
   * Keycloak issuer URL including realm name, e.g. {@code
   * https://<mykeyclaokserver>/auth/realms/master}.
   */
  protected String keycloakIssuerUrl;

  /**
   * Keycloak admin REST api base URL including realm name, e.g. {@code
   * https://<mykeyclaokserver>/auth/admin/realms/master}.
   */
  protected String keycloakAdminUrl;

  // Client must have access type confidential, service accounts enabled,
  // service account roles must include realm roles for query-users, query-groups, view-users

  /** The client ID. */
  protected String clientId;

  /** The client secret. */
  protected String clientSecret;

  /** Whether to use the email attribute as Camunda user ID. Activate this when not using SSO. */
  protected boolean useEmailAsCamundaUserId = false;

  /**
   * Whether to use the username attribute as Camunda user ID. Set
   * keycloak.principal-attribute=preferred_username*
   */
  protected boolean useUsernameAsCamundaUserId = false;

  /**
   * Whether to use the group's path as Camunda group ID. Makes sense in case you want to have human
   * readable group IDs and e.g. use them in Camunda's authorization configuration.
   */
  protected boolean useGroupPathAsCamundaGroupId = false;

  /**
   * Starting with Keycloak version 23.x the group query without any other search parameters does
   * not automatically return subgroups within the result. Generally this has positive effects on
   * performance and in case you do not have subgroups you must not take care. On the other hand, if
   * you do use subgroups you'll miss information and get inconsistent results.
   *
   * <p>Set this flag to 'true' in case you use subgroups together with Keycloak 23 or higher.
   */
  protected boolean enforceSubgroupsInGroupQuery = false;

  /**
   * The name of the administrator group.
   *
   * <p>If this name is set to a non-null and non-empty value, the plugin will create group-level
   * Administrator authorizations on all built-in resources.
   */
  protected String administratorGroupName;

  /**
   * The ID of the administrator user.
   *
   * <p>If this ID is set to a non-null and non-empty value, the plugin will create user-level
   * Administrator authorizations on all built-in resources.
   */
  protected String administratorUserId;

  /** Whether to enable Camunda authorization checks for groups and users. */
  protected boolean authorizationCheckEnabled = true;

  /** Disables SSL certificate validation. Useful for testing. */
  protected boolean disableSSLCertificateValidation = false;

  /** The file path to a truststore file. */
  protected String truststore;

  /** The password for the truststore. */
  protected String truststorePassword;

  /** Maximum number of HTTP connections of the Keycloak specific connection pool. */
  protected int maxHttpConnections = 50;

  /**
   * Charset to use for REST communication with Keycloak. Leave at UTF-8 for standard installation.
   */
  protected String charset = StandardCharsets.UTF_8.name();

  /** Maximum result size for Keycloak user queries. */
  protected Integer maxResultSize = 250;

  /** The optional proxy URI. */
  protected String proxyUri = null;

  /** The optional proxy user. */
  protected String proxyUser = null;

  /** The optional proxy password. */
  protected String proxyPassword = null;

  /** Determines if queries to Keycloak are cached. default: false */
  private boolean cacheEnabled;

  /**
   * Maximum size of the cache. Least used entries are evicted when this limit is reached. Default:
   * 500. For more details on this eviction behavior, please check the documentation of the
   * QueryCache implementation. The default QueryCache implementation is CaffeineCache.
   */
  private int maxCacheSize = 500;

  /** Time after which a cached entry is evicted. default: 15 minutes */
  private int cacheExpirationTimeoutMin = 15;

  /**
   * Determines if login password checks to Keycloak are cached. default: false. Not applicable in
   * case of SSO logins, but useful e.g. in case of massive External Tasks clients using HTTP Basic
   * Auth only.
   */
  private boolean loginCacheEnabled = false;

  /**
   * Maximum size of the login cache. Least used entries are evicted when this limit is reached.
   * Default: 50.
   */
  private int loginCacheSize = 50;

  /** Time after which a cached login entry is evicted. default: 15 minutes */
  private int loginCacheExpirationTimeoutMin = 15;

  // -------------------------------------------------------------------------
  // Getters / Setters
  // -------------------------------------------------------------------------

  /**
   * Returns the keycloakIssuerUrl.
   *
   * @return the keycloakIssuerUrl
   */
  public String getKeycloakIssuerUrl() {
    return keycloakIssuerUrl;
  }

  /**
   * Sets the keycloakIssuerUrl to set.
   *
   * @param keycloakIssuerUrl the keycloakIssuerUrl to set
   */
  public void setKeycloakIssuerUrl(String keycloakIssuerUrl) {
    this.keycloakIssuerUrl = unifyUrl(keycloakIssuerUrl);
  }

  /**
   * Returns the keycloakAdminUrl.
   *
   * @return the keycloakAdminUrl
   */
  public String getKeycloakAdminUrl() {
    return keycloakAdminUrl;
  }

  /**
   * Sets the keycloakAdminUrl to set.
   *
   * @param keycloakAdminUrl the keycloakAdminUrl to set
   */
  public void setKeycloakAdminUrl(String keycloakAdminUrl) {
    this.keycloakAdminUrl = unifyUrl(keycloakAdminUrl);
  }

  /**
   * Returns the clientId.
   *
   * @return the clientId
   */
  public String getClientId() {
    return clientId;
  }

  /**
   * Sets the clientId to set.
   *
   * @param clientId the clientId to set
   */
  public void setClientId(String clientId) {
    this.clientId = clientId;
  }

  /**
   * Returns the clientSecret.
   *
   * @return the clientSecret
   */
  public String getClientSecret() {
    return clientSecret;
  }

  /**
   * Sets the clientSecret to set.
   *
   * @param clientSecret the clientSecret to set
   */
  public void setClientSecret(String clientSecret) {
    this.clientSecret = clientSecret;
  }

  /**
   * Returns the useEmailAsCamundaUserId.
   *
   * @return the useEmailAsCamundaUserId
   */
  public boolean isUseEmailAsCamundaUserId() {
    return useEmailAsCamundaUserId;
  }

  /**
   * Sets the useEmailAsCamundaUserId to set.
   *
   * @param useEmailAsCamundaUserId the useEmailAsCamundaUserId to set
   */
  public void setUseEmailAsCamundaUserId(boolean useEmailAsCamundaUserId) {
    this.useEmailAsCamundaUserId = useEmailAsCamundaUserId;
  }

  /**
   * Returns the useUsernameAsCamundaUserId.
   *
   * @return the useUsernameAsCamundaUserId
   */
  public boolean isUseUsernameAsCamundaUserId() {
    return useUsernameAsCamundaUserId;
  }

  /**
   * Sets the useUsernameAsCamundaUserId to set.
   *
   * @param useUsernameAsCamundaUserId the useUsernameAsCamundaUserId to set
   */
  public void setUseUsernameAsCamundaUserId(boolean useUsernameAsCamundaUserId) {
    this.useUsernameAsCamundaUserId = useUsernameAsCamundaUserId;
  }

  /**
   * Returns the useGroupPathAsCamundaGroupId.
   *
   * @return the useGroupPathAsCamundaGroupId
   */
  public boolean isUseGroupPathAsCamundaGroupId() {
    return useGroupPathAsCamundaGroupId;
  }

  /**
   * Sets the useGroupPathAsCamundaGroupId to set.
   *
   * @param useGroupPathAsCamundaGroupId the useGroupPathAsCamundaGroupId to set
   */
  public void setUseGroupPathAsCamundaGroupId(boolean useGroupPathAsCamundaGroupId) {
    this.useGroupPathAsCamundaGroupId = useGroupPathAsCamundaGroupId;
  }

  /**
   * Returns the enforceSubgroupsInGroupQuery.
   *
   * @return the enforceSubgroupsInGroupQuery
   */
  public boolean isEnforceSubgroupsInGroupQuery() {
    return enforceSubgroupsInGroupQuery;
  }

  /**
   * Sets the enforceSubgroupsInGroupQuery to set.
   *
   * @param enforceSubgroupsInGroupQuery the enforceSubgroupsInGroupQuery to set
   */
  public void setEnforceSubgroupsInGroupQuery(boolean enforceSubgroupsInGroupQuery) {
    this.enforceSubgroupsInGroupQuery = enforceSubgroupsInGroupQuery;
  }

  /**
   * Returns the administratorGroupName.
   *
   * @return the administratorGroupName
   */
  public String getAdministratorGroupName() {
    return administratorGroupName;
  }

  /**
   * Sets the administratorGroupName to set.
   *
   * @param administratorGroupName the administratorGroupName to set
   */
  public void setAdministratorGroupName(String administratorGroupName) {
    this.administratorGroupName = administratorGroupName;
  }

  /**
   * Returns the administratorUserId.
   *
   * @return the administratorUserId
   */
  public String getAdministratorUserId() {
    return administratorUserId;
  }

  /**
   * Sets the administratorUserId to set.
   *
   * @param administratorUserId the administratorUserId to set
   */
  public void setAdministratorUserId(String administratorUserId) {
    this.administratorUserId = administratorUserId;
  }

  /**
   * Returns the authorizationCheckEnabled.
   *
   * @return the authorizationCheckEnabled
   */
  public boolean isAuthorizationCheckEnabled() {
    return authorizationCheckEnabled;
  }

  /**
   * Sets the authorizationCheckEnabled to set.
   *
   * @param authorizationCheckEnabled the authorizationCheckEnabled to set
   */
  public void setAuthorizationCheckEnabled(boolean authorizationCheckEnabled) {
    this.authorizationCheckEnabled = authorizationCheckEnabled;
  }

  /**
   * Returns the disableSSLCertificateValidation.
   *
   * @return the disableSSLCertificateValidation
   */
  public boolean isDisableSSLCertificateValidation() {
    return disableSSLCertificateValidation;
  }

  /**
   * Sets the disableSSLCertificateValidation to set.
   *
   * @param disableSSLCertificateValidation the disableSSLCertificateValidation to set
   */
  public void setDisableSSLCertificateValidation(boolean disableSSLCertificateValidation) {
    this.disableSSLCertificateValidation = disableSSLCertificateValidation;
  }

  /**
   * Returns the truststore.
   *
   * @return the truststore
   */
  public String getTruststore() {
    return truststore;
  }

  /**
   * Sets the truststore to set.
   *
   * @param truststore the truststore to set
   */
  public void setTruststore(String truststore) {
    this.truststore = truststore;
  }

  /**
   * Returns the truststorePassword.
   *
   * @return the truststorePassword
   */
  public String getTruststorePassword() {
    return truststorePassword;
  }

  /**
   * Sets the truststorePassword to set.
   *
   * @param truststorePassword the truststorePassword to set
   */
  public void setTruststorePassword(String truststorePassword) {
    this.truststorePassword = truststorePassword;
  }

  /**
   * Returns the maxHttpConnections.
   *
   * @return the maxHttpConnections
   */
  public int getMaxHttpConnections() {
    return maxHttpConnections;
  }

  /**
   * Sets the maxHttpConnections to set.
   *
   * @param maxHttpConnections the maxHttpConnections to set
   */
  public void setMaxHttpConnections(int maxHttpConnections) {
    this.maxHttpConnections = maxHttpConnections;
  }

  /**
   * Returns the charset.
   *
   * @return the charset
   */
  public String getCharset() {
    return charset;
  }

  /**
   * Sets the charset to set.
   *
   * @param charset the charset to set
   */
  public void setCharset(String charset) {
    this.charset = charset;
  }

  /**
   * Returns the maxResultSize.
   *
   * @return the maxResultSize
   */
  public Integer getMaxResultSize() {
    return maxResultSize;
  }

  /**
   * Sets the maxResultSize to set.
   *
   * @param maxResultSize the maxResultSize to set
   */
  public void setMaxResultSize(Integer maxResultSize) {
    this.maxResultSize = maxResultSize;
  }

  public String getProxyUri() {
    return proxyUri;
  }

  public void setProxyUri(String proxyUri) {
    this.proxyUri = proxyUri;
  }

  public String getProxyUser() {
    return proxyUser;
  }

  public void setProxyUser(String proxyUser) {
    this.proxyUser = proxyUser;
  }

  public String getProxyPassword() {
    return proxyPassword;
  }

  public void setProxyPassword(String proxyPassword) {
    this.proxyPassword = proxyPassword;
  }

  /**
   * Returns boolean indicating if caching is enabled.
   *
   * @return boolean indicating if caching is enabled
   */
  public boolean isCacheEnabled() {
    return this.cacheEnabled;
  }

  /**
   * Returns the maximum size of the query cache.
   *
   * @return the maximum size of the query cache
   */
  public int getMaxCacheSize() {
    return this.maxCacheSize;
  }

  /**
   * Returns the expiry timeout in minutes for cached entries.
   *
   * @return the expiry timeout in minutes for cached entries
   */
  public int getCacheExpirationTimeoutMin() {
    return this.cacheExpirationTimeoutMin;
  }

  /**
   * Sets boolean indicating whether or not caching is enabled.
   *
   * @param cacheEnabled boolean indicating whether or not caching is enabled
   */
  public void setCacheEnabled(boolean cacheEnabled) {
    this.cacheEnabled = cacheEnabled;
  }

  /**
   * Sets the maximum size of the query cache.
   *
   * @param maxCacheSize the maximum size of the query cache
   */
  public void setMaxCacheSize(int maxCacheSize) {
    this.maxCacheSize = maxCacheSize;
  }

  /**
   * Sets the expiry timeout in minutes for cached entries.
   *
   * @param cacheExpirationTimeoutMin the expiry timeout in minutes for cached entries
   */
  public void setCacheExpirationTimeoutMin(int cacheExpirationTimeoutMin) {
    this.cacheExpirationTimeoutMin = cacheExpirationTimeoutMin;
  }

  /**
   * Returns the loginCacheEnabled.
   *
   * @return the loginCacheEnabled
   */
  public boolean isLoginCacheEnabled() {
    return loginCacheEnabled;
  }

  /**
   * Sets the loginCacheEnabled to set.
   *
   * @param loginCacheEnabled the loginCacheEnabled to set
   */
  public void setLoginCacheEnabled(boolean loginCacheEnabled) {
    this.loginCacheEnabled = loginCacheEnabled;
  }

  /**
   * Returns the loginCacheSize.
   *
   * @return the loginCacheSize
   */
  public int getLoginCacheSize() {
    return loginCacheSize;
  }

  /**
   * Sets the loginCacheSize to set.
   *
   * @param loginCacheSize the loginCacheSize to set
   */
  public void setLoginCacheSize(int loginCacheSize) {
    this.loginCacheSize = loginCacheSize;
  }

  /**
   * Returns the loginCacheExpirationTimeoutMin.
   *
   * @return the loginCacheExpirationTimeoutMin
   */
  public int getLoginCacheExpirationTimeoutMin() {
    return loginCacheExpirationTimeoutMin;
  }

  /**
   * Sets the loginCacheExpirationTimeoutMin to set.
   *
   * @param loginCacheExpirationTimeoutMin the loginCacheExpirationTimeoutMin to set
   */
  public void setLoginCacheExpirationTimeoutMin(int loginCacheExpirationTimeoutMin) {
    this.loginCacheExpirationTimeoutMin = loginCacheExpirationTimeoutMin;
  }

  // -------------------------------------------------------------------------
  // Helpers
  // -------------------------------------------------------------------------

  /**
   * Provides a unified format for setting URLs.
   *
   * @param url the URL as configured
   * @return unified format of this URL
   */
  private String unifyUrl(String url) {
    if (url.endsWith("/")) {
      return url.substring(0, url.length() - 1);
    }
    return url;
  }
}
