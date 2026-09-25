/*
 * Copyright Camunda Services GmbH and/or licensed to Camunda Services GmbH
 * under one or more contributor license agreements. See the NOTICE file
 * distributed with this work for additional information regarding copyright
 * ownership. Camunda licenses this file to you under the Apache License,
 * Version 2.0; you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

package org.camunda.bpm.spring.boot.starter.security.oauth2;

import static org.assertj.core.api.Assertions.assertThat;
import static org.camunda.bpm.spring.boot.starter.security.oauth2.CamundaSpringSecurityOAuth2AutoConfiguration.CAMUNDA_OAUTH2_ORDER;

import jakarta.servlet.http.HttpServletResponse;
import org.camunda.bpm.spring.boot.starter.property.CamundaBpmProperties;
import org.junit.Test;
import org.springframework.boot.autoconfigure.AutoConfigurations;
import org.springframework.boot.security.autoconfigure.SecurityAutoConfiguration;
import org.springframework.boot.security.autoconfigure.web.servlet.ServletWebSecurityAutoConfiguration;
import org.springframework.boot.security.oauth2.client.autoconfigure.OAuth2ClientAutoConfiguration;
import org.springframework.boot.security.oauth2.client.autoconfigure.servlet.OAuth2ClientWebSecurityAutoConfiguration;
import org.springframework.boot.test.context.FilteredClassLoader;
import org.springframework.boot.test.context.runner.WebApplicationContextRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.annotation.Order;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.oauth2.client.registration.ClientRegistration;
import org.springframework.security.oauth2.client.registration.ClientRegistrationRepository;
import org.springframework.security.oauth2.client.registration.InMemoryClientRegistrationRepository;
import org.springframework.security.oauth2.core.AuthorizationGrantType;
import org.springframework.security.web.FilterChainProxy;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.UnreachableFilterChainException;

/** Exercises the real Spring Security chain assembly alongside a project's own chain. */
public class CamundaOauth2FilterChainsTest {

  private final WebApplicationContextRunner camundaRunner = new WebApplicationContextRunner()
      .withUserConfiguration(CamundaPropertiesConfiguration.class)
      .withConfiguration(AutoConfigurations.of(CamundaSpringSecurityOAuth2AutoConfiguration.class))
      .withPropertyValues(
          "spring.security.oauth2.client.registration.test.client-id=test-client",
          "spring.security.oauth2.client.registration.test.client-secret=test-secret",
          "spring.security.oauth2.client.registration.test.authorization-grant-type="
              + "authorization_code",
          "spring.security.oauth2.client.registration.test.redirect-uri="
              + "{baseUrl}/login/oauth2/code/{registrationId}",
          "spring.security.oauth2.client.provider.test.authorization-uri=https://example.invalid/authorize",
          "spring.security.oauth2.client.provider.test.token-uri=https://example.invalid/token",
          "spring.security.oauth2.client.provider.test.jwk-set-uri=https://example.invalid/jwks");

  private final WebApplicationContextRunner securityRunner = camundaRunner.withConfiguration(
      AutoConfigurations.of(SecurityAutoConfiguration.class,
          ServletWebSecurityAutoConfiguration.class, OAuth2ClientAutoConfiguration.class,
          OAuth2ClientWebSecurityAutoConfiguration.class,
          CamundaBpmSpringSecurityDisableAutoConfiguration.class));

  @Test
  public void programmaticRegistrationProtectsWebappsWithoutRegistrationProperties() {
    withoutRegistrationProperties()
        .withUserConfiguration(ProgrammaticRegistration.class)
        .run(context -> {
          assertThat(context).hasNotFailed();
          assertThat(context).hasSingleBean(CamundaSpringSecurityOAuth2AutoConfiguration.class);
          assertThat(context).doesNotHaveBean("filterChainPermitAll");
          assertThat(context).hasBean("webappAuthenticationFilter");
          FilterChainProxy proxy = context.getBean(FilterChainProxy.class);
          assertThat(proxy.getFilterChains())
              .containsExactly(context.getBean("filterChain", SecurityFilterChain.class));
          MockHttpServletResponse webapp = request(proxy, "/camunda/app/cockpit/default/");
          assertThat(webapp.getStatus()).isEqualTo(302);
          assertThat(webapp.getRedirectedUrl()).endsWith("/oauth2/authorization/programmatic");
          assertThat(request(proxy, "/camunda/api/engine/engine/default/user").getStatus())
              .isEqualTo(302);
        });
  }

  @Test
  public void noRegistrationKeepsRunsOwnAuthentication() {
    withoutRegistrationProperties().run(context -> {
      assertThat(context).hasNotFailed();
      assertThat(context).doesNotHaveBean(CamundaSpringSecurityOAuth2AutoConfiguration.class);
      FilterChainProxy proxy = context.getBean(FilterChainProxy.class);
      assertThat(proxy.getFilterChains())
          .containsExactly(context.getBean("filterChainPermitAll", SecurityFilterChain.class));
      assertThat(request(proxy, "/engine-rest/engine").getStatus()).isEqualTo(204);
    });
  }

  @Test
  public void projectChainWithoutRegistrationSuppressesFallback() {
    withoutRegistrationProperties().withUserConfiguration(EarlierProjectSecurity.class)
        .run(context -> {
          assertThat(context).hasNotFailed();
          assertThat(context).doesNotHaveBean("filterChainPermitAll");
          FilterChainProxy proxy = context.getBean(FilterChainProxy.class);
          assertThat(proxy.getFilterChains())
              .containsExactly(context.getBean("projectChain", SecurityFilterChain.class));
          assertThat(request(proxy, "/project/probe").getStatus()).isEqualTo(403);
        });
  }

  private WebApplicationContextRunner withoutRegistrationProperties() {
    return new WebApplicationContextRunner()
        .withUserConfiguration(CamundaPropertiesConfiguration.class)
        .withConfiguration(AutoConfigurations.of(SecurityAutoConfiguration.class,
            ServletWebSecurityAutoConfiguration.class, OAuth2ClientAutoConfiguration.class,
            OAuth2ClientWebSecurityAutoConfiguration.class,
            CamundaSpringSecurityOAuth2AutoConfiguration.class,
            CamundaBpmSpringSecurityDisableAutoConfiguration.class));
  }

  @Test
  public void customChainBeforeCamundaProtectsItsUrlsAndPreservesOauth2Login() {
    securityRunner.withUserConfiguration(EarlierProjectSecurity.class).run(context -> {
      assertThat(context).hasNotFailed();
      assertThat(context).doesNotHaveBean("filterChainPermitAll");
      FilterChainProxy proxy = context.getBean(FilterChainProxy.class);
      assertThat(proxy.getFilterChains()).containsExactly(
          context.getBean("projectChain", SecurityFilterChain.class),
          context.getBean("filterChain", SecurityFilterChain.class));

      assertThat(request(proxy, "/project/probe").getStatus()).isEqualTo(403);
      MockHttpServletResponse webapp = request(proxy, "/camunda/app/cockpit/default/");
      assertThat(webapp.getStatus()).isEqualTo(302);
      assertThat(webapp.getRedirectedUrl()).endsWith("/oauth2/authorization/test");
    });
  }

  @Test
  public void customChainAfterCamundaIsRejectedInsteadOfSilentlyTakingPrecedence() {
    securityRunner.withUserConfiguration(LaterProjectSecurity.class).run(context -> {
      // Camunda handles all remaining requests. Spring must reject a chain ordered
      // after it, rather than silently moving an unordered Camunda chain to the end.
      assertThat(context).hasFailed();
      assertThat(context.getStartupFailure())
          .hasRootCauseInstanceOf(UnreachableFilterChainException.class);
    });
  }

  @Test
  public void backsOffWhenOauth2ClientClassesAreAbsent() {
    camundaRunner.withClassLoader(new FilteredClassLoader(ClientRegistrationRepository.class))
        .run(context -> {
          assertThat(context).hasNotFailed();
          assertThat(context).doesNotHaveBean(CamundaSpringSecurityOAuth2AutoConfiguration.class);
          assertThat(context).doesNotHaveBean(SecurityFilterChain.class);
        });
  }

  private static MockHttpServletResponse request(FilterChainProxy proxy, String path)
      throws Exception {
    MockHttpServletRequest request = new MockHttpServletRequest("GET", path);
    request.setServletPath(path);
    MockHttpServletResponse response = new MockHttpServletResponse();
    proxy.doFilter(request, response, (req, res) -> ((HttpServletResponse) res).setStatus(204));
    return response;
  }

  @Configuration(proxyBeanMethods = false)
  static class CamundaPropertiesConfiguration {
    @Bean
    CamundaBpmProperties camundaBpmProperties() {
      return new CamundaBpmProperties();
    }
  }

  @Configuration(proxyBeanMethods = false)
  static class ProgrammaticRegistration {
    @Bean
    ClientRegistrationRepository clientRegistrationRepository() {
      return new InMemoryClientRegistrationRepository(ClientRegistration
          .withRegistrationId("programmatic")
          .clientId("programmatic-client")
          .clientSecret("test-secret")
          .authorizationGrantType(AuthorizationGrantType.AUTHORIZATION_CODE)
          .redirectUri("{baseUrl}/login/oauth2/code/{registrationId}")
          .authorizationUri("https://example.invalid/authorize")
          .tokenUri("https://example.invalid/token")
          .jwkSetUri("https://example.invalid/jwks")
          .build());
    }
  }

  @Configuration(proxyBeanMethods = false)
  static class EarlierProjectSecurity {
    @Bean
    @Order(CAMUNDA_OAUTH2_ORDER - 1)
    SecurityFilterChain projectChain(HttpSecurity http) throws Exception {
      return http.securityMatcher("/project/**")
          .authorizeHttpRequests(authorize -> authorize.anyRequest().denyAll()).build();
    }
  }

  @Configuration(proxyBeanMethods = false)
  static class LaterProjectSecurity {
    @Bean
    @Order(CAMUNDA_OAUTH2_ORDER + 1)
    SecurityFilterChain projectChain(HttpSecurity http) throws Exception {
      return http.securityMatcher("/project/**")
          .authorizeHttpRequests(authorize -> authorize.anyRequest().denyAll()).build();
    }
  }
}
